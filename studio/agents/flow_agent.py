#!/usr/bin/env python3
"""
Shared External AI Studio Agent (`flow_agent.py`) — OUTSIDE All Channel Offices.

Identity:
  - agent_id:   `shared-flow-agent`
  - channel_id: `shared_ai`  (serves ALL channels as an external generative studio!)
  - station:    `flow_studio`

Strict Single-Responsibility:
  ONLY inspects settings and generates AI images (`Nano Banana 3`) and AI videos
  (`Omni 1.2 Flash` / `Veo 3.1`) requested via a Handoff Ticket or via our local MCP server
  (`studio/mcp/flow_mcp_server.py`).
  NEVER scrapes social platforms, NEVER edits in Remotion, NEVER publishes.

Full Flow UI Settings Control (with HARD Pre-Generation Verification Gate):
  - Mode:            `video` | `image`
  - Sub-mode:        `Ingredients` | `Frames` (video)
  - Orientation:     `9:16` (`vertical`/`portrait`) | `16:9` (`horizontal`/`landscape`) | `1:1` (image)
  - Duration (sec):  `3`..`15` via `Length` slider (`input[type="range"][aria-label="Length"]`)
  - Versions/Count:  `x1` | `x2` | `x3` | `x4` (also accepts `1`..`4`)
  - Resolution:      `720p` | `360p` (video)
  - Thinking level:  `Low` | `Medium` | `High` (image)
  - Model family:    e.g. `Omni 1.2 Flash`, `Veo 3.1 - Lite`, `Nano Banana 3`
  - Reads back BOTH the Settings popover AND the closed Settings trigger badge BEFORE clicking
    `Start generation`. Refuses to spend credits if any requested setting does not match!

Asset Download:
  - Uses Playwright's authenticated `page.request.get(url)` (immune to browser CORS `TypeError: Failed to fetch`
    on `flow.google.com/asb/...` media redirects) and probes downloaded videos via `ffprobe`.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from browser_helper import HumanGateRequired, check_human_gate, connect_channel_browser, find_or_open_tab
from bus import EXIT_QUOTA_PAUSED, QuotaLimitReached, StudioBus, detect_quota_error, get_channel_config, load_studio_config

AGENT_ID = "shared-flow-agent"
SHARED_CHANNEL_ID = "shared_ai"
ROLE = "flow_creator"
STATION = "flow_studio"


# ---------------------------------------------------------------------------
# Setting Value Normalizers
# ---------------------------------------------------------------------------

def normalize_aspect(aspect: str | None, mode: str = "video") -> str:
    raw = (aspect or "9:16").strip().lower().replace("/", ":").replace(" ", "")
    if raw in ("9:16", "vertical", "portrait", "shorts", "reels", "tiktok", "tall"):
        return "9:16"
    if raw in ("16:9", "horizontal", "landscape", "widescreen", "wide", "youtube"):
        return "16:9"
    if raw in ("1:1", "square"):
        if mode == "video":
            raise ValueError("Google Flow Video mode only supports '9:16' (vertical) or '16:9' (horizontal).")
        return "1:1"
    if mode == "image" and re.fullmatch(r"\d+:\d+", raw):
        return raw
    raise ValueError(f"Unsupported aspect/orientation '{aspect}'. Use '9:16'/'vertical' or '16:9'/'horizontal'.")


def normalize_count(count: str | int | None) -> str:
    if count is None:
        return "x1"
    raw = str(count).strip().lower()
    if raw in ("1", "x1"):
        return "x1"
    if raw in ("2", "x2"):
        return "x2"
    if raw in ("3", "x3"):
        return "x3"
    if raw in ("4", "x4"):
        return "x4"
    raise ValueError(f"Unsupported versions/count '{count}'. Use 1..4 or 'x1'..'x4'.")


def normalize_resolution(resolution: str | None) -> str:
    raw = (resolution or "720p").strip().lower()
    if raw in ("360", "360p"):
        return "360p"
    if raw in ("720", "720p"):
        return "720p"
    raise ValueError(f"Unsupported resolution '{resolution}'. Use '720p' or '360p'.")


def normalize_submode(submode: str | None) -> str:
    raw = (submode or "Ingredients").strip().lower()
    if "frame" in raw:
        return "Frames"
    if "ingredient" in raw:
        return "Ingredients"
    raise ValueError(f"Unsupported video submode '{submode}'. Use 'Ingredients' or 'Frames'.")


def normalize_thinking_level(level: str | None) -> str | None:
    if level is None:
        return None
    raw = str(level).strip().lower()
    mapping = {"low": "Low", "medium": "Medium", "med": "Medium", "high": "High"}
    if raw in mapping:
        return mapping[raw]
    raise ValueError(f"Unsupported thinking_level '{level}'. Use 'Low', 'Medium', or 'High'.")


# ---------------------------------------------------------------------------
# Popover & Settings Inspection / Control
# ---------------------------------------------------------------------------

def _check_flow_quota(page: Any) -> None:
    try:
        snippet = page.evaluate("() => (document.body ? document.body.innerText.slice(0, 2500) : '')")
    except Exception:
        return
    if detect_quota_error(snippet):
        raise QuotaLimitReached("google-flow", "Google Flow usage/credit limit banner detected")


def _ensure_flow_project(page: Any, project_url: str | None = None) -> str:
    if project_url:
        if project_url not in (page.url or ""):
            page.goto(project_url, wait_until="domcontentloaded", timeout=35000)
    elif "/project/" not in (page.url or ""):
        page.goto("https://flow.google.com/", wait_until="domcontentloaded", timeout=35000)
        page.wait_for_timeout(2500)
        check_human_gate(page, "google-flow")
        _check_flow_quota(page)
        new_btn = page.locator("button:has-text('New project'), a:has-text('New project')").first
        if new_btn.count() > 0:
            new_btn.click()
            page.wait_for_timeout(3000)

    page.wait_for_selector("div[role='textbox'][aria-label='What do you want to create?']", timeout=20000)
    return page.url


def _is_settings_popover_open(page: Any) -> bool:
    try:
        return bool(
            page.evaluate(
                """() => {
                    const sc = document.querySelector('.settings-content');
                    if (sc && sc.offsetParent !== null) return true;
                    const r = Array.from(document.querySelectorAll('button[role="radio"]')).find(el => el.offsetParent !== null);
                    return Boolean(r);
                }"""
            )
        )
    except Exception:
        return False


def _open_settings_popover(page: Any) -> None:
    if _is_settings_popover_open(page):
        return
    trigger = page.locator("button[aria-label='Settings trigger']").first
    trigger.click()
    for _ in range(20):
        if _is_settings_popover_open(page):
            page.wait_for_timeout(180)
            return
        page.wait_for_timeout(150)
    raise RuntimeError("Could not open Google Flow Settings popover.")


def _close_settings_popover(page: Any) -> None:
    if not _is_settings_popover_open(page):
        return
    page.keyboard.press("Escape")
    for _ in range(10):
        if not _is_settings_popover_open(page):
            page.wait_for_timeout(150)
            return
        page.wait_for_timeout(100)
    if _is_settings_popover_open(page):
        page.locator("button[aria-label='Settings trigger']").first.click()
        page.wait_for_timeout(250)


def _read_trigger_summary(page: Any) -> dict[str, Any]:
    raw = page.locator("button[aria-label='Settings trigger']").first.inner_text().strip()
    compact = " | ".join(line.strip() for line in raw.splitlines() if line.strip())

    aspect = None
    if "crop_9_16" in raw or "9:16" in raw:
        aspect = "9:16"
    elif "crop_16_9" in raw or "16:9" in raw:
        aspect = "16:9"
    elif "crop_square" in raw or "1:1" in raw:
        aspect = "1:1"

    m_cnt = re.search(r"\b(x[1-4])\b", raw)
    m_dur = re.search(r"\b(\d+)\s*s\b", raw)
    m_res = re.search(r"\b(360p|720p|1080p)\b", raw)

    return {
        "raw_trigger": compact,
        "trigger_aspect": aspect,
        "trigger_count": m_cnt.group(1) if m_cnt else None,
        "trigger_duration_sec": int(m_dur.group(1)) if m_dur else None,
        "trigger_resolution": m_res.group(1) if m_res else None,
    }


def _read_open_popover_state(page: Any) -> dict[str, Any]:
    data = page.evaluate(
        """() => {
            const root = document.querySelector('.settings-content') || document;
            const radios = Array.from(root.querySelectorAll('button[role="radio"]'))
              .filter(el => el.offsetParent !== null)
              .map(el => ({
                text: (el.innerText || '').replace(/\\s+/g, ' ').trim(),
                checked: el.getAttribute('aria-checked') === 'true',
                disabled: Boolean(el.disabled || el.getAttribute('aria-disabled') === 'true')
              }));
            const slider = root.querySelector('input[type="range"][aria-label="Length"]');
            let sliderInfo = null;
            if (slider && slider.offsetParent !== null) {
                sliderInfo = {
                    min: parseInt(slider.min || '0', 10),
                    max: parseInt(slider.max || '12', 10),
                    value: parseInt(slider.value || '0', 10)
                };
            }
            const modelBtn = root.querySelector('button[aria-label="Select model family"]');
            const aspectBtn = root.querySelector('button[aria-label^="Aspect ratio:"]');
            const fullText = (root.innerText || '').replace(/\\s+/g, ' ').trim();
            return {
                radios,
                slider: sliderInfo,
                modelText: modelBtn ? (modelBtn.innerText || '').replace(/arrow_drop_down/g, '').replace(/\\s+/g, ' ').trim() : null,
                imageAspectLabel: aspectBtn ? aspectBtn.getAttribute('aria-label') : null,
                fullText
            };
        }"""
    )

    checked_texts = [r["text"] for r in data.get("radios", []) if r.get("checked")]
    full_text = data.get("fullText", "")

    mode = "image" if any("image" in t.lower() for t in checked_texts) else ("video" if any("video" in t.lower() for t in checked_texts) else None)

    submode = None
    for t in checked_texts:
        tl = t.lower()
        if "ingredients" in tl:
            submode = "Ingredients"
        elif "frames" in tl:
            submode = "Frames"

    aspect = None
    for t in checked_texts:
        if "9:16" in t or "crop_9_16" in t:
            aspect = "9:16"
        elif "16:9" in t or "crop_16_9" in t:
            aspect = "16:9"
    if aspect is None and data.get("imageAspectLabel"):
        m_ar = re.search(r"Aspect ratio:\s*([0-9]+:[0-9]+)", data["imageAspectLabel"])
        if m_ar:
            aspect = m_ar.group(1)

    resolution = None
    for t in checked_texts:
        if "720p" in t:
            resolution = "720p"
        elif "360p" in t:
            resolution = "360p"

    thinking_level = None
    for t in checked_texts:
        if t in ("Low", "Medium", "High"):
            thinking_level = t

    count = None
    for t in checked_texts:
        if re.fullmatch(r"x[1-4]", t.strip()):
            count = t.strip()

    duration_sec = None
    duration_range_sec = None
    m_len = re.search(r"Length\s+(\d+)\s*sec", full_text, re.IGNORECASE)
    if m_len:
        duration_sec = int(m_len.group(1))
        sl = data.get("slider")
        if sl is not None:
            min_sec = duration_sec - (sl["value"] - sl["min"])
            max_sec = duration_sec + (sl["max"] - sl["value"])
            duration_range_sec = [min_sec, max_sec]

    credits_estimate = None
    m_cred = re.search(r"Generating will use\s+(\d+)\s+credits?", full_text, re.IGNORECASE)
    if m_cred:
        credits_estimate = int(m_cred.group(1))

    orientation = "vertical" if aspect == "9:16" else ("horizontal" if aspect == "16:9" else aspect)
    return {
        "mode": mode,
        "submode": submode,
        "aspect": aspect,
        "orientation": orientation,
        "resolution": resolution,
        "duration_sec": duration_sec,
        "duration_range_sec": duration_range_sec,
        "count": count,
        "count_num": int(count[1:]) if count and len(count) == 2 else None,
        "thinking_level": thinking_level,
        "model": data.get("modelText"),
        "credits_estimate": credits_estimate,
        "slider_raw": data.get("slider"),
    }


def read_flow_settings(page: Any, *, open_popover: bool = True) -> dict[str, Any]:
    """Read EVERY current Google Flow setting directly from the live DOM."""
    was_open = _is_settings_popover_open(page)
    if open_popover and not was_open:
        _open_settings_popover(page)

    pop_state = _read_open_popover_state(page) if _is_settings_popover_open(page) else {}

    if open_popover and not was_open:
        _close_settings_popover(page)

    trig_state = _read_trigger_summary(page)
    merged = {**pop_state, **trig_state}
    # Fill fallback values from trigger if popover was skipped
    if not merged.get("aspect") and trig_state.get("trigger_aspect"):
        merged["aspect"] = trig_state["trigger_aspect"]
        merged["orientation"] = "vertical" if merged["aspect"] == "9:16" else ("horizontal" if merged["aspect"] == "16:9" else merged["aspect"])
    if not merged.get("count") and trig_state.get("trigger_count"):
        merged["count"] = trig_state["trigger_count"]
        merged["count_num"] = int(merged["count"][1:])
    if merged.get("duration_sec") is None and trig_state.get("trigger_duration_sec") is not None:
        merged["duration_sec"] = trig_state["trigger_duration_sec"]
    if not merged.get("resolution") and trig_state.get("trigger_resolution"):
        merged["resolution"] = trig_state["trigger_resolution"]
    return merged


def _select_popover_radio(page: Any, token: str, *, exact: bool = False) -> bool:
    """Click a radio button STRICTLY inside `.settings-content` and verify aria-checked='true'."""
    root = page.locator(".settings-content").first
    radios = root.locator("button[role='radio']")
    total = radios.count()
    target_idx = -1
    token_low = token.strip().lower()

    for i in range(total):
        el = radios.nth(i)
        try:
            if not el.is_visible():
                continue
            txt = " ".join((el.inner_text() or "").split()).strip()
            txt_low = txt.lower()
            if exact:
                if txt_low == token_low:
                    target_idx = i
                    break
            else:
                if token_low in txt_low.split() or token_low in txt_low:
                    target_idx = i
                    break
        except Exception:
            continue

    if target_idx == -1:
        return False

    chosen = radios.nth(target_idx)
    if chosen.get_attribute("aria-checked") == "true":
        return True
    chosen.click()
    page.wait_for_timeout(300)
    return chosen.get_attribute("aria-checked") == "true"


def _select_image_aspect(page: Any, aspect: str) -> bool:
    """Select aspect ratio from the Image-mode dropdown inside `.settings-content`."""
    root = page.locator(".settings-content").first
    btn = root.locator("button[aria-label^='Aspect ratio:']").first
    if btn.count() == 0 or not btn.is_visible():
        return False
    cur_label = btn.get_attribute("aria-label") or ""
    if aspect in cur_label:
        return True

    btn.click()
    page.wait_for_timeout(350)
    opts = page.locator("[role='menuitem'], [role='option'], [role='menuitemradio']")
    clicked = False
    for i in range(opts.count()):
        o = opts.nth(i)
        try:
            if o.is_visible() and aspect in (o.inner_text() or ""):
                o.click()
                page.wait_for_timeout(300)
                clicked = True
                break
        except Exception:
            continue
    if not clicked:
        page.keyboard.press("Escape")
        return False
    return aspect in (btn.get_attribute("aria-label") or "")


def _normalize_model_text(text: str | None) -> str:
    """Normalize Flow model button/option text for reliable matching."""
    cleaned = (text or "").replace("arrow_drop_down", " ")
    return " ".join(cleaned.split()).strip().lower()


def _model_matches(expected: str, actual: str | None) -> bool:
    """Check whether a Flow model label matches the requested model family."""
    exp = _normalize_model_text(expected)
    act = _normalize_model_text(actual)
    if not exp or not act:
        return False
    if exp in act:
        return True
    if exp.endswith(".0") and exp[:-2] in act:
        return True
    return False


def _select_model_family(page: Any, model_query: str) -> bool:
    """Select a Flow model family from `button[aria-label='Select model family']`."""
    root = page.locator(".settings-content").first
    btn = root.locator("button[aria-label='Select model family']").first
    if btn.count() == 0 or not btn.is_visible():
        return False
    if _model_matches(model_query, btn.inner_text()):
        return True

    btn.click()
    page.wait_for_timeout(400)
    opts = page.locator("[role='menuitem'], [role='option'], [role='menuitemradio']")
    query_norm = _normalize_model_text(model_query)
    best_idx = -1
    best_rank = 99
    for i in range(opts.count()):
        o = opts.nth(i)
        try:
            if not o.is_visible():
                continue
            opt_norm = _normalize_model_text(o.inner_text())
            if not _model_matches(model_query, opt_norm):
                continue
            if opt_norm == query_norm:
                best_idx = i
                best_rank = 0
                break
            if opt_norm.startswith(query_norm + " ") and best_rank > 1:
                best_idx = i
                best_rank = 1
            elif best_rank > 2:
                best_idx = i
                best_rank = 2
        except Exception:
            continue

    if best_idx == -1:
        page.keyboard.press("Escape")
        return False
    opts.nth(best_idx).click()
    page.wait_for_timeout(400)
    return _model_matches(model_query, btn.inner_text())


def _set_length_slider(page: Any, target_sec: int) -> int:
    """Move Flow's `Length` slider step-by-step and verify the rendered `Length X sec` text."""
    root = page.locator(".settings-content").first
    slider = root.locator("input[type='range'][aria-label='Length']").first
    if slider.count() == 0 or not slider.is_visible():
        raise RuntimeError("Flow Length slider is not visible for the currently selected model/mode.")

    state = _read_open_popover_state(page)
    cur_sec = state.get("duration_sec")
    rng = state.get("duration_range_sec")
    if cur_sec is None:
        raise RuntimeError("Could not read current 'Length X sec' value from Flow Settings popover.")
    if rng and (target_sec < rng[0] or target_sec > rng[1]):
        raise ValueError(f"Requested duration_sec={target_sec}s is outside Flow's supported range {rng[0]}s..{rng[1]}s.")

    if cur_sec == target_sec:
        return cur_sec

    slider.focus()
    page.wait_for_timeout(120)
    for _ in range(20):
        state = _read_open_popover_state(page)
        cur_sec = state.get("duration_sec")
        if cur_sec == target_sec:
            return cur_sec
        if cur_sec is None:
            break
        key = "ArrowRight" if cur_sec < target_sec else "ArrowLeft"
        page.keyboard.press(key)
        page.wait_for_timeout(120)

    final_sec = _read_open_popover_state(page).get("duration_sec")
    if final_sec != target_sec:
        raise RuntimeError(f"Failed to set Flow Length slider to {target_sec}s (stuck at {final_sec}s).")
    return final_sec


def configure_and_verify_flow_settings(
    page: Any,
    *,
    mode: str = "video",
    aspect: str = "9:16",
    duration_sec: int | None = None,
    count: str | int = "x1",
    resolution: str | None = "720p",
    submode: str | None = "Ingredients",
    model: str | None = None,
    thinking_level: str | None = None,
) -> dict[str, Any]:
    """
    Configure EVERY requested Google Flow setting strictly inside `.settings-content`
    and run a HARD VERIFICATION GATE reading back both popover radios AND the closed
    Settings trigger badge. Retries once; raises RuntimeError on mismatch so ZERO
    credits are ever wasted on wrong orientation, duration, or version count!
    """
    norm_mode = mode.strip().lower()
    if norm_mode not in ("video", "image"):
        raise ValueError(f"mode must be 'video' or 'image', got '{mode}'")
    norm_aspect = normalize_aspect(aspect, mode=norm_mode)
    norm_count = normalize_count(count)
    norm_res = normalize_resolution(resolution) if (norm_mode == "video" and resolution) else None
    norm_submode = normalize_submode(submode) if (norm_mode == "video" and submode) else None
    norm_thinking = normalize_thinking_level(thinking_level) if (norm_mode == "image" and thinking_level) else None
    target_dur = int(duration_sec) if (norm_mode == "video" and duration_sec is not None) else None

    last_mismatches: list[str] = []
    verified_state: dict[str, Any] = {}

    for attempt in range(2):
        _open_settings_popover(page)

        # 1. Mode first (Video vs Image changes which controls are rendered)
        if not _select_popover_radio(page, "Video" if norm_mode == "video" else "Image"):
            raise RuntimeError(f"Could not select Flow mode '{norm_mode}'.")
        page.wait_for_timeout(250)

        # 2. Model family early (switching model can reset resolution / slider availability)
        if model:
            if not _select_model_family(page, model):
                raise RuntimeError(f"Could not select Flow model '{model}'.")
            page.wait_for_timeout(250)

        if norm_mode == "video":
            if norm_submode:
                _select_popover_radio(page, norm_submode)
            if not _select_popover_radio(page, norm_aspect):
                raise RuntimeError(f"Could not select Video aspect ratio '{norm_aspect}'.")
            if norm_res:
                _select_popover_radio(page, norm_res)
            if target_dur is not None:
                _set_length_slider(page, target_dur)
        else:
            if not _select_image_aspect(page, norm_aspect):
                raise RuntimeError(f"Could not select Image aspect ratio '{norm_aspect}'.")
            if norm_thinking:
                _select_popover_radio(page, norm_thinking, exact=True)

        # 3. Versions / count (x1..x4)
        if not _select_popover_radio(page, norm_count, exact=True):
            raise RuntimeError(f"Could not select output count '{norm_count}'.")

        _close_settings_popover(page)
        page.wait_for_timeout(250)

        # HARD VERIFICATION GATE: read back BOTH popover state AND closed trigger badge
        verified_state = read_flow_settings(page, open_popover=True)
        mismatches: list[str] = []

        if verified_state.get("mode") != norm_mode:
            mismatches.append(f"mode expected={norm_mode} got={verified_state.get('mode')}")
        if verified_state.get("aspect") != norm_aspect:
            mismatches.append(f"aspect expected={norm_aspect} got={verified_state.get('aspect')}")
        if verified_state.get("trigger_aspect") and verified_state.get("trigger_aspect") != norm_aspect:
            mismatches.append(f"trigger_aspect expected={norm_aspect} got={verified_state.get('trigger_aspect')}")
        if verified_state.get("count") != norm_count:
            mismatches.append(f"count expected={norm_count} got={verified_state.get('count')}")
        if verified_state.get("trigger_count") and verified_state.get("trigger_count") != norm_count:
            mismatches.append(f"trigger_count expected={norm_count} got={verified_state.get('trigger_count')}")
        if norm_mode == "video":
            if norm_submode and verified_state.get("submode") != norm_submode:
                mismatches.append(f"submode expected={norm_submode} got={verified_state.get('submode')}")
            if norm_res and verified_state.get("resolution") != norm_res:
                mismatches.append(f"resolution expected={norm_res} got={verified_state.get('resolution')}")
            if target_dur is not None and verified_state.get("duration_sec") != target_dur:
                mismatches.append(f"duration_sec expected={target_dur} got={verified_state.get('duration_sec')}")
            if target_dur is not None and verified_state.get("trigger_duration_sec") not in (None, target_dur):
                mismatches.append(f"trigger_duration_sec expected={target_dur} got={verified_state.get('trigger_duration_sec')}")
        else:
            if norm_thinking and verified_state.get("thinking_level") != norm_thinking:
                mismatches.append(f"thinking_level expected={norm_thinking} got={verified_state.get('thinking_level')}")
        if model and not _model_matches(model, verified_state.get("model")):
            mismatches.append(f"model expected~={model} got={verified_state.get('model')}")

        if not mismatches:
            return verified_state
        last_mismatches = mismatches
        if attempt == 0:
            page.wait_for_timeout(400)

    raise RuntimeError(
        "HARD PRE-GENERATION GATE BLOCKED — Flow settings did not match request (0 credits spent): "
        + "; ".join(last_mismatches)
    )


# ---------------------------------------------------------------------------
# Upload, Download (CORS-Free), and FFprobe Media Verification
# ---------------------------------------------------------------------------

def _upload_ingredients(page: Any, ingredients: list[Path]) -> None:
    for asset in ingredients:
        if not asset.exists():
            raise FileNotFoundError(f"Ingredient file not found: {asset}")
        add_btn = page.locator("button[aria-label='Add ingredients to the prompt box']").first
        add_btn.click()
        page.wait_for_timeout(600)
        file_input = page.locator("input[type='file']").first
        if file_input.count() > 0:
            file_input.set_input_files(str(asset))
            page.wait_for_timeout(2500)
        else:
            up_btn = page.locator("button:has-text('Upload'), [role='menuitem']:has-text('Upload')").first
            with page.expect_file_chooser(timeout=8000) as fc_info:
                up_btn.click()
            fc_info.value.set_files(str(asset))
            page.wait_for_timeout(2500)


def _download_flow_asset(page: Any, src: str, dest: Path) -> int:
    """Download generated Flow video/image without hitting in-page CORS `TypeError: Failed to fetch`."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.startswith("data:"):
        if ";base64," not in src:
            raise RuntimeError(f"Unsupported non-base64 data URI for Flow asset: {src[:80]}")
        _, b64_data = src.split(";base64,", 1)
        raw = base64.b64decode(b64_data)
        if len(raw) < 1024:
            raise RuntimeError(f"Flow asset data URI decoded to unexpectedly small payload ({len(raw)} bytes)")
        dest.write_bytes(raw)
        return len(raw)
    if src.startswith("blob:"):
        b64 = page.evaluate(
            """async (u) => {
              const res = await fetch(u);
              const buf = await res.arrayBuffer();
              const bytes = new Uint8Array(buf);
              let bin = '';
              const chunk = 0x8000;
              for (let i = 0; i < bytes.length; i += chunk) {
                bin += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
              }
              return btoa(bin);
            }""",
            src,
        )
        raw = base64.b64decode(b64)
        dest.write_bytes(raw)
        return len(raw)

    resp = page.request.get(src, timeout=45000)
    if not resp.ok:
        raise RuntimeError(f"Flow asset download failed: HTTP {resp.status} for {src[:120]}")
    body = resp.body()
    if len(body) < 1024:
        raise RuntimeError(f"Flow asset download returned unexpectedly small payload ({len(body)} bytes)")
    dest.write_bytes(body)
    return len(body)


_FLOW_ERROR_RE = re.compile(
    r"(policy|safety|guideline|violat|prohibit|inappropriate|unsafe|blocked|"
    r"cannot generate|unable to generate|failed to generate|generation failed|"
    r"something went wrong|couldn't generate|could not generate|error occurred|request failed)",
    re.IGNORECASE,
)


def _collect_media_srcs(page: Any, mode: str) -> list[str]:
    """Collect candidate media URLs/data URIs from the live Flow DOM."""
    if mode == "video":
        srcs = page.evaluate(
            """() => Array.from(document.querySelectorAll('video source, video[src]'))
                .map(el => el.currentSrc || el.src)
                .filter(Boolean)"""
        )
        return list(dict.fromkeys(srcs))

    srcs = page.evaluate(
        """() => {
            const out = [];
            for (const el of document.querySelectorAll('img')) {
                const src = el.currentSrc || el.src || '';
                if (!src || src.startsWith('data:image/svg')) continue;
                const w = el.naturalWidth || 0;
                const matchesKnown =
                    src.includes('googleusercontent') ||
                    src.startsWith('blob:') ||
                    src.startsWith('https://storage') ||
                    src.includes('flow.google.com/asb/') ||
                    src.includes('labs.google') ||
                    src.includes('aisandbox') ||
                    src.startsWith('data:image/png') ||
                    src.startsWith('data:image/jpeg') ||
                    src.startsWith('data:image/webp');
                if (w >= 256 || matchesKnown) {
                    out.push(src);
                }
            }
            return out;
        }"""
    )
    return list(dict.fromkeys(srcs))


def _collect_dom_img_diagnostics(page: Any, limit: int = 12) -> str:
    """Return a compact summary of DOM <img> src/alt/size for timeout diagnostics."""
    try:
        items = page.evaluate(
            """(lim) => Array.from(document.querySelectorAll('img')).slice(0, lim).map(el => ({
                src: (el.currentSrc || el.src || '').slice(0, 120),
                alt: (el.alt || '').slice(0, 60),
                w: el.naturalWidth || 0,
                h: el.naturalHeight || 0
            }))""",
            limit,
        )
        if not items:
            return "none"
        return "; ".join(
            f"[src={it.get('src')!r}, alt={it.get('alt')!r}, {it.get('w')}x{it.get('h')}]"
            for it in items
        )
    except Exception as exc:
        return f"<unavailable: {exc}>"


def _detect_flow_page_error(page: Any) -> str | None:
    """Check visible alerts/toasts/banners for Flow policy or generation errors."""
    try:
        candidates = page.evaluate(
            """() => {
                const sels = [
                    '[role="alert"]',
                    '[aria-live="assertive"]',
                    '[aria-live="polite"]',
                    '[class*="toast"]',
                    '[class*="snackbar"]',
                    '[class*="error"]',
                    '[class*="banner"]',
                    '[data-testid*="error"]'
                ];
                const seen = new Set();
                const texts = [];
                for (const sel of sels) {
                    for (const el of document.querySelectorAll(sel)) {
                        if (el.offsetParent === null) continue;
                        const t = (el.innerText || '').replace(/\\s+/g, ' ').trim();
                        if (t && t.length <= 500 && !seen.has(t)) {
                            seen.add(t);
                            texts.push(t);
                        }
                    }
                }
                return texts;
            }"""
        )
    except Exception:
        return None

    for txt in candidates or []:
        if _FLOW_ERROR_RE.search(txt):
            return txt
    return None


def _confirm_generation_started(page: Any, start_btn: Any, prompt_box: Any, before_srcs: set[str], mode: str) -> None:
    """Wait briefly after clicking Start generation to confirm Flow accepted the job."""
    for _ in range(16):
        _check_flow_quota(page)
        err = _detect_flow_page_error(page)
        if err:
            raise RuntimeError(f"Google Flow in-page error/policy banner: {err}")

        if any(s not in before_srcs for s in _collect_media_srcs(page, mode)):
            return

        try:
            if start_btn.is_disabled() or start_btn.get_attribute("aria-disabled") == "true":
                return
        except Exception:
            return

        try:
            if not (prompt_box.inner_text() or "").strip():
                return
        except Exception:
            pass

        started = page.evaluate(
            """() => {
                if (document.querySelector('[role="progressbar"], [aria-busy="true"]')) return true;
                const txt = (document.body ? document.body.innerText : '').toLowerCase();
                return /\\b(generating|creating|queued|rendering)\\b/.test(txt);
            }"""
        )
        if started:
            return
        page.wait_for_timeout(500)

    raise RuntimeError("Google Flow generation did not appear to start after clicking 'Start generation'.")


def _probe_video_media(path: Path) -> dict[str, Any] | None:
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,duration",
                "-show_entries",
                "format=duration",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        info = json.loads(proc.stdout)
        streams = info.get("streams") or [{}]
        s0 = streams[0]
        w = int(s0.get("width") or 0)
        h = int(s0.get("height") or 0)
        dur_raw = s0.get("duration") or (info.get("format") or {}).get("duration")
        dur = round(float(dur_raw), 2) if dur_raw else None
        orient = "vertical" if h > w else ("horizontal" if w > h else "square")
        return {"width": w, "height": h, "duration_sec": dur, "orientation": orient}
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Public Agent Entrypoints (Called by CLI and `flow_mcp_server.py`)
# ---------------------------------------------------------------------------

def inspect_flow(account_channel: str | None = None, project_url: str | None = None) -> dict[str, Any]:
    ch = get_channel_config(account_channel)
    bus = StudioBus()
    bus.emit(AGENT_ID, SHARED_CHANNEL_ID, ROLE, STATION, "working", "Inspecting Google Flow Studio & live settings...", progress=0.4)
    try:
        with connect_channel_browser(ch) as browser:
            pg = find_or_open_tab(browser, "flow.google.com", project_url or "https://flow.google.com/")
            url = _ensure_flow_project(pg, project_url=project_url)
            _check_flow_quota(pg)
            settings = read_flow_settings(pg, open_popover=True)
            res = {
                "ok": True,
                "agent_id": AGENT_ID,
                "backend": "flow_browser_cdp",
                "gemini_api_key_present": bool(os.environ.get("GEMINI_API_KEY")),
                "project_url": url,
                "settings": settings,
                "settings_label": settings.get("raw_trigger", ""),
                "prompt_box_ready": pg.locator("div[role='textbox'][aria-label='What do you want to create?']").count() > 0,
                "ingredients_ready": pg.locator("button[aria-label='Add ingredients to the prompt box']").count() > 0,
            }
            bus.emit(
                AGENT_ID,
                SHARED_CHANNEL_ID,
                ROLE,
                STATION,
                "idle",
                f"Flow ready: {settings.get('mode')} {settings.get('aspect')} {settings.get('duration_sec') or ''}s {settings.get('count')} ({settings.get('model')})",
                progress=1.0,
            )
            return res
    except QuotaLimitReached:
        raise
    except HumanGateRequired as exc:
        bus.emit(AGENT_ID, SHARED_CHANNEL_ID, ROLE, STATION, "blocked", str(exc), needs_human=True)
        return {"ok": False, "needs_human": True, "error": str(exc)}
    except Exception as exc:
        bus.emit(AGENT_ID, SHARED_CHANNEL_ID, ROLE, STATION, "error", f"Flow inspect error: {exc}")
        return {"ok": False, "error": str(exc)}


def configure_flow_only(
    *,
    account_channel: str | None = None,
    mode: str = "video",
    aspect: str = "9:16",
    duration_sec: int | None = None,
    count: str | int = "x1",
    resolution: str | None = "720p",
    submode: str | None = "Ingredients",
    model: str | None = None,
    thinking_level: str | None = None,
    project_url: str | None = None,
) -> dict[str, Any]:
    """Configure and verify Google Flow settings WITHOUT generating (0 credits spent)."""
    ch = get_channel_config(account_channel)
    bus = StudioBus()
    bus.emit(
        AGENT_ID,
        SHARED_CHANNEL_ID,
        ROLE,
        STATION,
        "working",
        f"Configuring Flow settings ({mode} {aspect} {duration_sec or ''}s {count})...",
        progress=0.45,
    )
    try:
        with connect_channel_browser(ch) as browser:
            pg = find_or_open_tab(browser, "flow.google.com", project_url or "https://flow.google.com/")
            url = _ensure_flow_project(pg, project_url=project_url)
            _check_flow_quota(pg)
            verified = configure_and_verify_flow_settings(
                pg,
                mode=mode,
                aspect=aspect,
                duration_sec=duration_sec,
                count=count,
                resolution=resolution,
                submode=submode,
                model=model,
                thinking_level=thinking_level,
            )
            bus.emit(
                AGENT_ID,
                SHARED_CHANNEL_ID,
                ROLE,
                STATION,
                "idle",
                f"Verified Flow settings: {verified.get('raw_trigger')}",
                progress=1.0,
            )
            return {"ok": True, "agent_id": AGENT_ID, "project_url": url, "verified_settings": verified}
    except QuotaLimitReached:
        raise
    except HumanGateRequired as exc:
        bus.emit(AGENT_ID, SHARED_CHANNEL_ID, ROLE, STATION, "blocked", str(exc), needs_human=True)
        return {"ok": False, "needs_human": True, "error": str(exc)}
    except Exception as exc:
        bus.emit(AGENT_ID, SHARED_CHANNEL_ID, ROLE, STATION, "error", f"Flow configure error: {exc}")
        return {"ok": False, "error": str(exc)}


def generate_in_flow(
    mode: str,
    prompt: str,
    out_path: Path,
    *,
    requesting_channel: str | None = None,
    aspect: str = "9:16",
    duration_sec: int | None = None,
    count: str | int = "x1",
    resolution: str | None = "720p",
    submode: str | None = "Ingredients",
    model: str | None = None,
    thinking_level: str | None = None,
    ingredients: list[Path] | None = None,
    project_url: str | None = None,
    timeout_sec: int = 240,
    dry_run: bool = False,
) -> dict[str, Any]:
    if mode.strip().lower() == "image" and model is None:
        model = "Nano Banana 3"
    ch = get_channel_config(requesting_channel)
    bus = StudioBus()
    norm_aspect = normalize_aspect(aspect, mode=mode)
    norm_count = normalize_count(count)
    expected_count = int(norm_count[1:])
    orient_label = "vertical 9:16" if norm_aspect == "9:16" else ("horizontal 16:9" if norm_aspect == "16:9" else norm_aspect)
    dur_tag = f" {duration_sec}s" if (mode == "video" and duration_sec) else ""

    bus.emit(
        AGENT_ID,
        SHARED_CHANNEL_ID,
        ROLE,
        STATION,
        "working",
        f"[{requesting_channel}] Configuring Flow {mode} ({orient_label}{dur_tag}, {norm_count})...",
        progress=0.12,
    )

    try:
        with connect_channel_browser(ch) as browser:
            pg = find_or_open_tab(browser, "flow.google.com", project_url or "https://flow.google.com/")
            url = _ensure_flow_project(pg, project_url=project_url)
            _check_flow_quota(pg)

            # Configure + HARD VERIFICATION GATE before touching prompt or spending credits
            verified = configure_and_verify_flow_settings(
                pg,
                mode=mode,
                aspect=norm_aspect,
                duration_sec=duration_sec,
                count=norm_count,
                resolution=resolution if mode == "video" else None,
                submode=submode if mode == "video" else None,
                model=model,
                thinking_level=thinking_level if mode == "image" else None,
            )
            active_model = verified.get("model") or ("Omni 1.2 Flash" if mode == "video" else "Nano Banana 3")

            if ingredients:
                bus.emit(AGENT_ID, SHARED_CHANNEL_ID, ROLE, STATION, "working", f"Uploading {len(ingredients)} ingredient(s)...", progress=0.25)
                _upload_ingredients(pg, ingredients)

            before_srcs = set(_collect_media_srcs(pg, mode))

            box = pg.locator("div[role='textbox'][aria-label='What do you want to create?']").first
            box.click()
            pg.keyboard.press("Control+A")
            pg.keyboard.press("Backspace")
            box.type(prompt, delay=6)

            if dry_run:
                bus.emit(
                    AGENT_ID,
                    SHARED_CHANNEL_ID,
                    ROLE,
                    STATION,
                    "done",
                    f"Dry-run verified ({verified.get('raw_trigger')}) — 0 credits spent",
                    progress=1.0,
                )
                return {
                    "ok": True,
                    "dry_run": True,
                    "agent_id": AGENT_ID,
                    "mode": mode,
                    "model": active_model,
                    "project_url": url,
                    "verified_settings": verified,
                    "prompt": prompt,
                }

            start_btn = pg.locator("button[aria-label='Start generation']").first
            if start_btn.count() == 0:
                raise RuntimeError("Google Flow 'Start generation' button not found.")
            btn_ready = False
            for _ in range(20):
                _check_flow_quota(pg)
                err = _detect_flow_page_error(pg)
                if err:
                    raise RuntimeError(f"Google Flow in-page error/policy banner: {err}")
                if start_btn.is_visible() and not start_btn.is_disabled() and start_btn.get_attribute("aria-disabled") != "true":
                    btn_ready = True
                    break
                pg.wait_for_timeout(250)
            if not btn_ready:
                raise RuntimeError("Google Flow 'Start generation' button is disabled or not visible.")

            bus.emit(
                AGENT_ID,
                SHARED_CHANNEL_ID,
                ROLE,
                STATION,
                "working",
                f"Generating {active_model} ({orient_label}{dur_tag}, {norm_count}, ~{verified.get('credits_estimate')} cr)...",
                progress=0.38,
            )
            start_btn.click()
            _confirm_generation_started(pg, start_btn, box, before_srcs, mode)

            deadline = time.time() + timeout_sec
            new_srcs: list[str] = []
            first_seen_at: float | None = None
            while time.time() < deadline:
                pg.wait_for_timeout(3500)
                check_human_gate(pg, "google-flow")
                _check_flow_quota(pg)
                err = _detect_flow_page_error(pg)
                if err:
                    raise RuntimeError(f"Google Flow in-page error/policy banner: {err}")
                cur_srcs = _collect_media_srcs(pg, mode)
                diff = [s for s in cur_srcs if s not in before_srcs and not s.startswith("data:image/svg")]
                if diff:
                    new_srcs = diff
                    if len(new_srcs) >= expected_count:
                        break
                    if first_seen_at is None:
                        first_seen_at = time.time()
                    elif time.time() - first_seen_at >= 25:
                        # Grace window elapsed for sibling versions
                        break
                elapsed = timeout_sec - (deadline - time.time())
                bus.emit(
                    AGENT_ID,
                    SHARED_CHANNEL_ID,
                    ROLE,
                    STATION,
                    "working",
                    f"Rendering {active_model} ({len(new_srcs)}/{expected_count})... {int(elapsed)}s",
                    progress=min(0.88, 0.38 + 0.5 * (elapsed / timeout_sec)),
                )

            if not new_srcs:
                diag = _collect_dom_img_diagnostics(pg) if mode == "image" else "n/a"
                raise TimeoutError(
                    f"Google Flow {active_model} did not finish within {timeout_sec}s. Observed DOM imgs: {diag}"
                )

            # Download all generated versions via CORS-free Playwright request API
            out_paths: list[str] = []
            sizes: list[int] = []
            media_probes: list[dict[str, Any] | None] = []
            for idx, src in enumerate(new_srcs[:expected_count]):
                dest = out_path if idx == 0 else out_path.with_name(f"{out_path.stem}_v{idx + 1}{out_path.suffix}")
                nbytes = _download_flow_asset(pg, src, dest)
                out_paths.append(str(dest))
                sizes.append(nbytes)
                probe = _probe_video_media(dest) if mode == "video" else None
                media_probes.append(probe)

            # Verify orientation on downloaded video if ffprobe succeeded
            orientation_warning = None
            if mode == "video" and media_probes and media_probes[0]:
                p0 = media_probes[0]
                expected_orient = "vertical" if norm_aspect == "9:16" else "horizontal"
                if p0["orientation"] != expected_orient:
                    orientation_warning = (
                        f"Downloaded video is {p0['width']}x{p0['height']} ({p0['orientation']}), expected {expected_orient}."
                    )

            bus.emit(
                AGENT_ID,
                SHARED_CHANNEL_ID,
                ROLE,
                STATION,
                "done",
                f"Delivered {len(out_paths)} file(s) ({verified.get('raw_trigger')}) to {requesting_channel}",
                progress=1.0,
            )
            return {
                "ok": True,
                "agent_id": AGENT_ID,
                "mode": mode,
                "model": active_model,
                "project_url": url,
                "verified_settings": verified,
                "output_path": out_paths[0],
                "output_paths": out_paths,
                "size_bytes": sizes[0],
                "sizes_bytes": sizes,
                "media_info": media_probes[0] if media_probes else None,
                "all_media_info": media_probes,
                "orientation_warning": orientation_warning,
            }
    except QuotaLimitReached:
        raise
    except HumanGateRequired as exc:
        bus.emit(AGENT_ID, SHARED_CHANNEL_ID, ROLE, STATION, "blocked", str(exc), needs_human=True)
        return {"ok": False, "needs_human": True, "error": str(exc)}
    except Exception as exc:
        if detect_quota_error(str(exc)):
            raise QuotaLimitReached("google-flow", str(exc)) from exc
        bus.emit(AGENT_ID, SHARED_CHANNEL_ID, ROLE, STATION, "error", f"Flow error: {exc}")
        return {"ok": False, "error": str(exc)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Shared External Google Flow Agent (Omni + Nano Banana).")
    parser.add_argument("--ticket", type=Path, default=None, help="JSON handoff ticket from Content Creator Advisor")
    parser.add_argument("--channel", default=None)
    parser.add_argument("--mode", choices=["inspect", "configure", "image", "video"], default="inspect")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--aspect", default="9:16", help="Orientation/aspect: '9:16'/'vertical' or '16:9'/'horizontal'")
    parser.add_argument("--duration-sec", type=int, default=None, help="Video duration in seconds (Flow Length slider, e.g. 5..15)")
    parser.add_argument("--count", default="x1", help="Number of versions to generate: x1, x2, x3, x4 (or 1..4)")
    parser.add_argument("--resolution", default="720p", help="Video resolution: 720p or 360p")
    parser.add_argument("--submode", default="Ingredients", help="Video sub-mode: Ingredients or Frames")
    parser.add_argument("--model", default=None, help="Optional Flow model family name (e.g. 'Omni 1.2 Flash', 'Veo 3.1 - Lite')")
    parser.add_argument("--thinking-level", default=None, help="Image thinking level: Low, Medium, High")
    parser.add_argument("--ingredient", action="append", default=[])
    parser.add_argument("--project-url", default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--result-json", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args()

    try:
        if args.ticket:
            t = json.loads(args.ticket.read_text(encoding="utf-8"))
            mode = t.get("mode", "inspect")
            ch_slug = t.get("channel", args.channel)
            if mode == "inspect":
                res = inspect_flow(ch_slug, project_url=t.get("project_url"))
            elif mode == "configure":
                res = configure_flow_only(
                    account_channel=ch_slug,
                    mode=t.get("target_mode", "video"),
                    aspect=t.get("aspect", "9:16"),
                    duration_sec=t.get("duration_sec"),
                    count=t.get("count", "x1"),
                    resolution=t.get("resolution", "720p"),
                    submode=t.get("submode", "Ingredients"),
                    model=t.get("model"),
                    thinking_level=t.get("thinking_level"),
                    project_url=t.get("project_url"),
                )
            else:
                res = generate_in_flow(
                    mode=mode,
                    prompt=t["prompt"],
                    out_path=Path(t["output_path"]),
                    requesting_channel=ch_slug,
                    aspect=t.get("aspect", "9:16"),
                    duration_sec=t.get("duration_sec"),
                    count=t.get("count", "x1"),
                    resolution=t.get("resolution", "720p"),
                    submode=t.get("submode", "Ingredients"),
                    model=t.get("model"),
                    thinking_level=t.get("thinking_level"),
                    ingredients=[Path(x) for x in t.get("ingredients", [])],
                    project_url=t.get("project_url"),
                    timeout_sec=int(t.get("timeout", 240)),
                    dry_run=bool(t.get("dry_run", args.dry_run)),
                )
        elif args.mode == "inspect":
            res = inspect_flow(args.channel, project_url=args.project_url)
        elif args.mode == "configure":
            res = configure_flow_only(
                account_channel=args.channel,
                mode="video",
                aspect=args.aspect,
                duration_sec=args.duration_sec,
                count=args.count,
                resolution=args.resolution,
                submode=args.submode,
                model=args.model,
                thinking_level=args.thinking_level,
                project_url=args.project_url,
            )
        else:
            if not args.prompt:
                raise SystemExit("--prompt is required for image/video generation")
            cfg = load_studio_config()
            ext = "mp4" if args.mode == "video" else "png"
            out = args.out or (Path(cfg["downloads_dir"]) / "shared_ai" / f"flow_{args.mode}_{int(time.time())}.{ext}")
            res = generate_in_flow(
                args.mode,
                args.prompt,
                out,
                requesting_channel=args.channel,
                aspect=args.aspect,
                duration_sec=args.duration_sec,
                count=args.count,
                resolution=args.resolution,
                submode=args.submode,
                model=args.model,
                thinking_level=args.thinking_level,
                ingredients=[Path(x) for x in args.ingredient],
                project_url=args.project_url,
                timeout_sec=args.timeout,
                dry_run=args.dry_run,
            )
    except QuotaLimitReached as exc:
        StudioBus().emit(AGENT_ID, SHARED_CHANNEL_ID, ROLE, STATION, "paused_quota", str(exc))
        out_err = {"ok": False, "paused_quota": True, "service": exc.service, "error": str(exc)}
        if args.result_json:
            args.result_json.write_text(json.dumps(out_err, indent=2), encoding="utf-8")
        print(json.dumps(out_err, indent=2))
        return EXIT_QUOTA_PAUSED

    if args.result_json:
        args.result_json.parent.mkdir(parents=True, exist_ok=True)
        args.result_json.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
