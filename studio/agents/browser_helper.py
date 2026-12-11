#!/usr/bin/env python3
"""
Playwright + CDP browser helper tailored to isolated per-channel Chrome profiles.

- Attaches to a channel's live Chrome instance on 127.0.0.1:<cdp_port>.
- Auto-launches Chrome cleanly using the channel's persistent --user-data-dir if not running.
- Never attempts to bypass CAPTCHAs, 2FA, or login gates: detects them and raises HumanGateRequired
  so the orchestrator pauses the channel and alerts the user cleanly.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

CHROME_EXE = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")

GATE_URL_SIGNALS = (
    "accounts.google.com/v3/signin",
    "accounts.google.com/signin",
    "tiktok.com/login",
    "instagram.com/accounts/login",
    "facebook.com/login",
    "checkpoint/",
    "challenge/",
)

GATE_TEXT_SIGNALS = (
    "verify you are human",
    "verify it's you",
    "unusual traffic",
    "complete the captcha",
    "drag the slider",
    "enter the code we sent",
    "2-step verification",
    "confirm your identity",
)


class HumanGateRequired(RuntimeError):
    """Raised when a platform displays a login, 2FA, or CAPTCHA gate requiring user action."""

    def __init__(self, platform: str, reason: str, url: str):
        super().__init__(f"[{platform}] Human verification required ({reason}) at {url}")
        self.platform = platform
        self.reason = reason
        self.url = url


def cdp_is_up(port: int, timeout: float = 1.5) -> dict[str, Any] | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None


def ensure_channel_chrome(channel_cfg: dict[str, Any], headless: bool = False) -> dict[str, Any]:
    port = int(channel_cfg["cdp_port"])
    profile_dir = Path(channel_cfg["chrome_profile_dir"])
    info = cdp_is_up(port)
    if info:
        return {
            "already_running": True,
            "pid": None,
            "port": port,
            "profile_dir": str(profile_dir),
            "browser": info.get("Browser"),
        }

    profile_dir.mkdir(parents=True, exist_ok=True)
    if not CHROME_EXE.exists():
        raise FileNotFoundError(f"Chrome executable not found at {CHROME_EXE}")

    cmd = [
        str(CHROME_EXE),
        f"--remote-debugging-port={port}",
        "--remote-debugging-address=127.0.0.1",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-networking",
        "--disable-background-mode",
        "--no-service-autorun",
        "--start-maximized",
    ]
    if headless:
        cmd.append("--headless=new")
    cmd.append("about:blank")

    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
        close_fds=True,
    )

    deadline = time.time() + 15.0
    while time.time() < deadline:
        info = cdp_is_up(port, timeout=1.0)
        if info:
            return {
                "already_running": False,
                "pid": proc.pid,
                "port": port,
                "profile_dir": str(profile_dir),
                "browser": info.get("Browser"),
            }
        time.sleep(0.25)

    raise RuntimeError(f"Chrome launched (PID {proc.pid}) but CDP 127.0.0.1:{port} did not respond in 15s.")


_KEEP_OPEN_PORTS: set[int] = set()


def keep_channel_browser_open(channel_cfg_or_port: dict[str, Any] | int) -> None:
    """Keep an auto-launched channel Chrome open (e.g. when a login/CAPTCHA needs the user)."""
    port = int(channel_cfg_or_port["cdp_port"]) if isinstance(channel_cfg_or_port, dict) else int(channel_cfg_or_port)
    _KEEP_OPEN_PORTS.add(port)


def close_channel_chrome(
    port: int,
    *,
    pid: int | None = None,
    profile_dir: str | Path | None = None,
    wait_sec: float = 4.0,
) -> bool:
    """
    Wait for a graceful Chrome shutdown (flushing cookies/sessions to disk) and clean up
    ONLY that isolated channel Chrome instance if it is still listening on `port`.
    NEVER touches the user's personal Chrome browser!
    """
    deadline = time.time() + max(0.5, wait_sec)
    while time.time() < deadline:
        if not cdp_is_up(port, timeout=0.6):
            return True
        time.sleep(0.25)

    if not cdp_is_up(port, timeout=0.6):
        return True

    if sys.platform == "win32":
        if pid:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(int(pid)), "/T"],
                    capture_output=True,
                    timeout=6,
                )
            except Exception:
                pass
            time.sleep(1.5)
            if not cdp_is_up(port, timeout=0.6):
                return True
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
                    capture_output=True,
                    timeout=6,
                )
            except Exception:
                pass
            time.sleep(0.8)
            if not cdp_is_up(port, timeout=0.6):
                return True

        # Fallback scoped strictly to this exact channel's --remote-debugging-port & --user-data-dir
        if profile_dir:
            norm_prof = str(Path(profile_dir)).replace("'", "''")
            ps_cmd = (
                "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
                f"Where-Object {{ $_.CommandLine -like '*--remote-debugging-port={int(port)}*' -and $_.CommandLine -like '*{norm_prof}*' }} | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
            )
            try:
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    capture_output=True,
                    timeout=8,
                )
            except Exception:
                pass
            time.sleep(0.8)
    elif pid:
        try:
            import os
            import signal

            os.kill(int(pid), signal.SIGTERM)
            time.sleep(1.2)
        except Exception:
            pass

    return not bool(cdp_is_up(port, timeout=0.6))


def check_human_gate(page: Any, platform: str) -> None:
    url = (page.url or "").lower()
    for sig in GATE_URL_SIGNALS:
        if sig in url:
            raise HumanGateRequired(platform, f"login/challenge URL matched '{sig}'", page.url)

    try:
        snippet = page.evaluate("() => (document.body ? document.body.innerText.slice(0, 2500) : '')").lower()
    except Exception:
        snippet = ""

    for sig in GATE_TEXT_SIGNALS:
        if sig in snippet:
            raise HumanGateRequired(platform, f"verification prompt matched '{sig}'", page.url)


@contextmanager
def connect_channel_browser(
    channel_cfg: dict[str, Any],
    headless: bool = False,
    auto_close: bool = True,
) -> Iterator[Any]:
    """
    Attach Playwright over CDP to the channel's persistent Chrome instance.
    - Auto-opens Chrome on demand if not running.
    - Auto-closes Chrome gracefully when finished (flushing saved logins to disk -> 0 MB idle RAM!)
      ONLY if this call launched it AND no HumanGateRequired / `keep_channel_browser_open` occurred.
    - Leaves manually opened Chrome windows untouched.
    """
    from playwright.sync_api import sync_playwright

    launch = ensure_channel_chrome(channel_cfg, headless=headless)
    port = int(channel_cfg["cdp_port"])
    launched_by_us = not bool(launch.get("already_running"))
    _KEEP_OPEN_PORTS.discard(port)

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        keep_open = False
        try:
            yield browser
        except HumanGateRequired:
            keep_open = True
            raise
        finally:
            should_close = auto_close and launched_by_us and (not keep_open) and (port not in _KEEP_OPEN_PORTS)
            if should_close:
                try:
                    cdp = browser.new_browser_cdp_session()
                    cdp.send("Browser.close")
                except Exception:
                    pass
            try:
                browser.close()
            except Exception:
                pass
            if should_close:
                close_channel_chrome(
                    port,
                    pid=launch.get("pid"),
                    profile_dir=launch.get("profile_dir"),
                    wait_sec=4.0,
                )


def find_or_open_tab(browser: Any, url_contains: str, open_url: str) -> Any:
    """Reuse an existing tab matching `url_contains` or open a new tab cleanly."""
    ctx = browser.contexts[0] if browser.contexts else browser.new_context()
    for pg in ctx.pages:
        if url_contains.lower() in (pg.url or "").lower():
            pg.bring_to_front()
            return pg
    pg = ctx.new_page()
    pg.goto(open_url, wait_until="domcontentloaded", timeout=35000)
    return pg
