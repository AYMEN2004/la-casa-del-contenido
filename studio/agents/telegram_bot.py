#!/usr/bin/env python3
"""
Organized Telegram Bot Controller (`studio/agents/telegram_bot.py`) — Control Your Studio From Your Phone!

Architecture & Security (aligned with `ai-agent-hq-architect` skill):
  - ZERO external pip dependencies (pure Python stdlib `urllib.request` long-polling + multipart video upload).
  - ZERO secrets in code or chat: reads `studio/.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USERS`,
    `TELEGRAM_ALLOWED_CHATS`). Empty allowlist = REFUSES ALL COMMANDS (except safe read-only `/myid`).
  - SINGLE-ENGINE RULE: Never executes `scraper_agent` or `editor_agent` directly — forwards all runs
    cleanly to the local HQ server (`http://127.0.0.1:8787/api/manual/run` & `/api/ceo/run`).
  - ATOMIC DRAFTS: Persists in-progress phone drafts in `studio/state/telegram_drafts.json` via `.tmp` + `os.replace`.
  - AUTO VIDEO PREVIEW: When a run finishes rendering, automatically sends the finished `.mp4` Short
    right back into your Telegram chat so you can watch it from bed!

Works in BOTH direct private DM with your bot AND private Telegram Channels / Groups (`channel_post` supported)!
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

STUDIO_DIR = Path(__file__).resolve().parent.parent
AGENTS_DIR = Path(__file__).resolve().parent
ENV_PATH = STUDIO_DIR / ".env"
DRAFTS_PATH = STUDIO_DIR / "state" / "telegram_drafts.json"
TG_UPLOADS_DIR = STUDIO_DIR / "downloads" / "telegram_uploads"

sys.path.insert(0, str(AGENTS_DIR))
from bus import load_studio_config  # noqa: E402

COLOR_MAP: dict[str, str] = {
    "cyan": "#00E5FF",
    "blue": "#38BDF8",
    "orange": "#FF9F1C",
    "yellow": "#FFE600",
    "purple": "#A855F7",
    "green": "#10B981",
    "rose": "#F43F5E",
    "red": "#FF1A1A",
}

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Safe `.env` Loader & Secret Masking
# ---------------------------------------------------------------------------

def load_local_env(path: Path = ENV_PATH) -> dict[str, str]:
    vals: dict[str, str] = {}
    if path.exists():
        for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k:
                vals[k] = v
                os.environ.setdefault(k, v)
    return vals


def mask_secrets(text: str, token: str = "") -> str:
    out = text
    if token:
        out = out.replace(token, "[REDACTED_TOKEN]")
    out = re.sub(r"(?<!\d)\d{8,12}:[A-Za-z0-9_-]{30,}", "[REDACTED_TG_TOKEN]", out)
    return out


def parse_id_set(raw: str | None) -> set[int]:
    out: set[int] = set()
    for part in (raw or "").split(","):
        p = part.strip()
        if not p:
            continue
        try:
            out.add(int(p))
        except ValueError:
            continue
    return out


def is_authorized(
    user_id: int | None,
    chat_id: int | None,
    allowed_users: set[int],
    allowed_chats: set[int],
) -> bool:
    """Strict allowlist lock: empty allowlists ALWAYS return False (never open to strangers!)."""
    if not allowed_users and not allowed_chats:
        return False
    if user_id is not None and user_id in allowed_users:
        return True
    if chat_id is not None and chat_id in allowed_chats:
        return True
    return False


# ---------------------------------------------------------------------------
# Atomic Draft Storage (`studio/state/telegram_drafts.json`)
# ---------------------------------------------------------------------------

_DRAFT_LOCK = threading.Lock()


def _load_drafts() -> dict[str, dict[str, Any]]:
    if not DRAFTS_PATH.exists():
        return {}
    try:
        return json.loads(DRAFTS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_drafts(data: dict[str, dict[str, Any]]) -> None:
    DRAFTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = DRAFTS_PATH.with_name(f"{DRAFTS_PATH.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, DRAFTS_PATH)


def default_draft() -> dict[str, Any]:
    cfg = load_studio_config()
    chs = cfg.get("channels") or []
    first_slug = chs[0]["slug"] if chs else "channel1"
    return {
        "channel": first_slug,
        "title": "",
        "hook_source": None,
        "clip_urls": [],
        "topic_color": "#00E5FF",
        "style_notes": "",
        "engagement_bait": True,
    }


def get_draft(chat_id: int) -> dict[str, Any]:
    with _DRAFT_LOCK:
        all_d = _load_drafts()
        d = all_d.get(str(chat_id))
        if not d:
            d = default_draft()
            all_d[str(chat_id)] = d
            _save_drafts(all_d)
        return dict(d)


def update_draft(chat_id: int, patch: dict[str, Any]) -> dict[str, Any]:
    with _DRAFT_LOCK:
        all_d = _load_drafts()
        cur = all_d.get(str(chat_id)) or default_draft()
        cur.update(patch)
        all_d[str(chat_id)] = cur
        _save_drafts(all_d)
        return dict(cur)


def reset_draft(chat_id: int) -> dict[str, Any]:
    with _DRAFT_LOCK:
        all_d = _load_drafts()
        fresh = default_draft()
        all_d[str(chat_id)] = fresh
        _save_drafts(all_d)
        return dict(fresh)


# ---------------------------------------------------------------------------
# One-Shot Structured Message Parser (`/manual`)
# ---------------------------------------------------------------------------

def parse_manual_block(text: str) -> dict[str, Any]:
    """
    Parse an organized multi-line `/manual` message from Telegram:
        /manual
        channel: channel1
        title: Ranking Funniest Orange Cat Moments
        mode: semi
        color: orange
        style: preserve build-ups, orange vibe
        hook: https://...
        https://www.tiktok.com/...
        https://www.instagram.com/reel/...
        ...
    """
    draft = default_draft()
    mode = "semi"
    clips: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith("/manual"):
            continue
        low = line.lower()
        if low.startswith("channel:"):
            draft["channel"] = line.split(":", 1)[1].strip() or draft["channel"]
        elif low.startswith("title:"):
            draft["title"] = line.split(":", 1)[1].strip()
        elif low.startswith("hook:"):
            val = line.split(":", 1)[1].strip()
            urls = URL_RE.findall(val)
            draft["hook_source"] = urls[0] if urls else (val or None)
        elif low.startswith("style:") or low.startswith("notes:") or low.startswith("look:"):
            draft["style_notes"] = line.split(":", 1)[1].strip()
        elif low.startswith("color:"):
            c = line.split(":", 1)[1].strip().lower()
            draft["topic_color"] = COLOR_MAP.get(c, c if re.fullmatch(r"#[0-9a-f]{6}", c) else "#00E5FF")
        elif low.startswith("mode:"):
            m = line.split(":", 1)[1].strip().lower()
            mode = "full" if "full" in m or "draft" in m else "semi"
        elif low.startswith("bait:"):
            b = line.split(":", 1)[1].strip().lower()
            draft["engagement_bait"] = b not in ("off", "false", "no", "0")
        else:
            found = URL_RE.findall(line)
            for u in found:
                if u not in clips:
                    clips.append(u)

    draft["clip_urls"] = clips
    draft["mode"] = mode
    return draft


# ---------------------------------------------------------------------------
# Telegram Bot API + Local HQ HTTP Client (Pure Stdlib)
# ---------------------------------------------------------------------------

class TelegramAPI:
    def __init__(self, token: str) -> None:
        self.token = token
        self.base = f"https://api.telegram.org/bot{token}"

    def call(self, method: str, payload: dict[str, Any] | None = None, timeout: int = 35) -> dict[str, Any]:
        url = f"{self.base}/{method}"
        data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def send_message(self, chat_id: int, text: str, reply_markup: dict[str, Any] | None = None) -> None:
        clean = mask_secrets(text, self.token)
        # Split cleanly under Telegram's 4096 char limit
        chunks = [clean[i : i + 3900] for i in range(0, len(clean), 3900)] or ["(empty)"]
        for idx, ch_txt in enumerate(chunks):
            body: dict[str, Any] = {"chat_id": chat_id, "text": ch_txt, "disable_web_page_preview": True}
            if reply_markup and idx == len(chunks) - 1:
                body["reply_markup"] = reply_markup
            try:
                self.call("sendMessage", body, timeout=20)
            except Exception as exc:
                print(f"[tg] sendMessage failed: {mask_secrets(str(exc), self.token)}", flush=True)

    def answer_callback(self, callback_id: str, text: str = "") -> None:
        try:
            self.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text[:180]}, timeout=10)
        except Exception:
            pass

    def download_file(self, file_id: str, dest_dir: Path, prefix: str = "tg_video") -> Path | None:
        try:
            info = self.call("getFile", {"file_id": file_id}, timeout=20)
            file_path = (info.get("result") or {}).get("file_path")
            if not file_path:
                return None
            ext = Path(file_path).suffix or ".mp4"
            dest_dir.mkdir(parents=True, exist_ok=True)
            out = dest_dir / f"{prefix}_{int(time.time())}_{uuid.uuid4().hex[:6]}{ext}"
            dl_url = f"https://api.telegram.org/file/bot{self.token}/{file_path}"
            with urllib.request.urlopen(dl_url, timeout=90) as resp:
                out.write_bytes(resp.read())
            return out if out.exists() and out.stat().st_size > 1024 else None
        except Exception as exc:
            print(f"[tg] download_file failed: {mask_secrets(str(exc), self.token)}", flush=True)
            return None

    def send_video(self, chat_id: int, video_path: Path, caption: str = "") -> bool:
        """Upload finished Short MP4 (<50 MB) directly back to the user's phone via multipart/form-data!"""
        if not video_path.exists() or video_path.stat().st_size > 49 * 1024 * 1024:
            return False
        boundary = f"----StudioHQBoundary{uuid.uuid4().hex}"
        parts: list[bytes] = []

        def add_field(name: str, value: str) -> None:
            parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
            )

        add_field("chat_id", str(chat_id))
        add_field("supports_streaming", "true")
        if caption:
            add_field("caption", mask_secrets(caption[:1000], self.token))

        header = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="video"; filename="{video_path.name}"\r\n'
            f"Content-Type: video/mp4\r\n\r\n"
        ).encode("utf-8")
        body = b"".join(parts) + header + video_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/sendVideo",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                res = json.loads(resp.read().decode("utf-8", errors="replace"))
                return bool(res.get("ok"))
        except Exception as exc:
            print(f"[tg] sendVideo failed: {mask_secrets(str(exc), self.token)}", flush=True)
            return False


class HQClient:
    def __init__(self, base_url: str) -> None:
        self.base = base_url.rstrip("/")

    def get(self, path: str) -> dict[str, Any]:
        req = urllib.request.Request(f"{self.base}{path}", method="GET")
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def post(self, path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read().decode("utf-8", errors="replace"))
            except Exception:
                body = {"ok": False, "error": str(exc)}
            return exc.code, body


# ---------------------------------------------------------------------------
# Formatted Cards & Inline Keyboards
# ---------------------------------------------------------------------------

def _channel_display(slug: str) -> str:
    cfg = load_studio_config()
    for c in cfg.get("channels", []):
        if c["slug"] == slug:
            return f"{c['display_name']} ({c['handle']})"
    return slug


def _draft_card(draft: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    has_hook = bool(draft.get("hook_source"))
    needed = 4 if has_hook else 5
    clips = draft.get("clip_urls") or []
    ready = bool(draft.get("title", "").strip()) and len(clips) >= needed

    lines = [
        "🎬 MANUAL PRODUCTION DRAFT",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📺 Channel: {_channel_display(draft['channel'])}",
        f"🏷️ Title: {draft['title'] or '(not set — send /title Your Title)'}",
        f"🎨 Color: {draft.get('topic_color', '#00E5FF')} | Bait ranks: {'ON (1·2·3·6·4)' if draft.get('engagement_bait', True) else 'OFF (1-5)'}",
        f"🪝 Hook: {draft['hook_source'][:52] + '…' if has_hook and len(str(draft['hook_source'])) > 52 else (draft['hook_source'] or 'None (5 real clips)')}",
        f"🎨 Style: {draft.get('style_notes') or '(default Denver Vision editing)'}",
        f"📎 Clips ({len(clips)}/{needed}):",
    ]
    if clips:
        for i, u in enumerate(clips, 1):
            short_u = u if len(u) <= 55 else u[:52] + "…"
            lines.append(f"  {i}. {short_u}")
    else:
        lines.append("  (Share TikTok/IG links directly into this chat!)")

    if ready:
        lines.append("\n✅ READY TO LAUNCH! Tap Semi (preview only) or Full (4-platform drafts):")
    else:
        rem = max(0, needed - len(clips))
        todo = []
        if not draft.get("title", "").strip():
            todo.append("send /title ...")
        if rem > 0:
            todo.append(f"share {rem} more clip link(s)")
        lines.append("\n⏳ Still needed: " + " + ".join(todo))

    keyboard = {
        "inline_keyboard": [
            [
                {"text": "🎬 Run Semi (Preview)", "callback_data": "run:semi"},
                {"text": "🚀 Run Full (Drafts)", "callback_data": "run:full"},
            ],
            [
                {"text": "📺 Pick Channel", "callback_data": "pick:channel"},
                {"text": "🎨 Pick Color", "callback_data": "pick:color"},
            ],
            [
                {"text": "↩️ Undo Last Clip", "callback_data": "draft:undo"},
                {"text": "🗑️ Clear Draft", "callback_data": "draft:clear"},
            ],
        ]
    }
    return "\n".join(lines), keyboard


def _watch_and_deliver(tg: TelegramAPI, hq: HQClient, chat_id: int, label: str, prev_video_name: str | None) -> None:
    """Wait for HQ pipeline to finish, then send the rendered Short MP4 straight back to Telegram!"""
    deadline = time.time() + 900  # 15 min max watch
    time.sleep(5)
    while time.time() < deadline:
        try:
            snap = hq.get("/api/snapshot")
            if not snap.get("pipeline_running"):
                jobs = snap.get("recent_jobs") or []
                latest_job = jobs[0] if jobs else {}
                videos = snap.get("videos") or []
                newest_vid = videos[0] if videos else None

                out_mp4 = latest_job.get("output_mp4")
                mp4_path = Path(out_mp4) if out_mp4 else None
                if (not mp4_path or not mp4_path.exists()) and newest_vid and newest_vid.get("name") != prev_video_name:
                    out_dir = Path(load_studio_config()["output_dir"])
                    mp4_path = out_dir / newest_vid["rel_path"]

                status = latest_job.get("status", "finished")
                title = latest_job.get("title") or label
                if mp4_path and mp4_path.exists():
                    tg.send_message(chat_id, f"✅ Finished: {title}\nStatus: {status}\nUploading preview video to your phone...")
                    sent = tg.send_video(chat_id, mp4_path, caption=f"🎬 {title} ({round(mp4_path.stat().st_size / 1048576, 1)} MB)")
                    if not sent:
                        tg.send_message(chat_id, f"⚠️ Video rendered at `{mp4_path.name}` (watch in HQ SHORTS tab — file may exceed Telegram's 50MB limit).")
                else:
                    # Check if any agent reported an error
                    errs = [f"{a['name']}: {a['message']}" for a in snap.get("agents", []) if a.get("status") in ("error", "blocked")]
                    err_txt = ("\n" + "\n".join(errs)) if errs else ""
                    tg.send_message(chat_id, f"⚠️ Job finished without a new MP4 (status={status}).{err_txt}")
                return
        except Exception:
            pass
        time.sleep(6)
    tg.send_message(chat_id, "⏱️ Still rendering after 15 minutes — check the 3D HQ dashboard.")


def _launch_manual_from_draft(tg: TelegramAPI, hq: HQClient, chat_id: int, draft: dict[str, Any], skip_publish: bool) -> None:
    has_hook = bool(draft.get("hook_source"))
    needed = 4 if has_hook else 5
    clips = draft.get("clip_urls") or []
    if not draft.get("title", "").strip():
        tg.send_message(chat_id, "❌ Set a title first! Example:\n/title Ranking Funniest Orange Cat Moments")
        return
    if len(clips) < needed:
        tg.send_message(chat_id, f"❌ Need {needed} clip links ({len(clips)}/{needed} saved). Share {needed - len(clips)} more link(s)!")
        return

    prev_vid = None
    try:
        snap = hq.get("/api/snapshot")
        vids = snap.get("videos") or []
        prev_vid = vids[0]["name"] if vids else None
    except Exception:
        tg.send_message(chat_id, "❌ Local 3D HQ server (127.0.0.1:8787) is offline! Start your PC HQ server first.")
        return

    code, res = hq.post(
        "/api/manual/run",
        {
            "channel": draft["channel"],
            "title": draft["title"].strip(),
            "clip_urls": clips[:needed],
            "hook_source": draft.get("hook_source"),
            "topic_color": draft.get("topic_color", "#00E5FF"),
            "style_notes": draft.get("style_notes") or None,
            "engagement_bait": bool(draft.get("engagement_bait", True)),
            "skip_publish": skip_publish,
            "live": False,
        },
    )
    if code != 200 or not res.get("ok"):
        tg.send_message(chat_id, f"❌ HQ refused job ({code}): {res.get('error', 'unknown error')}")
        return

    mode_str = "SEMI PRODUCTION (render + send preview)" if skip_publish else "FULL PRODUCTION (render + 4-platform drafts)"
    tg.send_message(
        chat_id,
        f"🚀 Launched {mode_str}!\n📺 {_channel_display(draft['channel'])}\n🏷️ {draft['title']}\n\nRio is downloading your exact links -> Denver will Vision-edit & render -> I'll send the finished video right here!",
    )
    reset_draft(chat_id)
    threading.Thread(
        target=_watch_and_deliver,
        args=(tg, hq, chat_id, draft["title"], prev_vid),
        daemon=True,
    ).start()


# ---------------------------------------------------------------------------
# Command & Update Router
# ---------------------------------------------------------------------------

def handle_message(
    tg: TelegramAPI,
    hq: HQClient,
    msg: dict[str, Any],
    allowed_users: set[int],
    allowed_chats: set[int],
) -> None:
    chat_id = (msg.get("chat") or {}).get("id")
    user_id = (msg.get("from") or {}).get("id")
    if chat_id is None:
        return
    text = (msg.get("text") or msg.get("caption") or "").strip()

    # Safe read-only ID lookup so the owner can easily put their ID into `studio/.env`
    if text.lower().split()[0] in ("/myid", "/id") if text else False:
        tg.send_message(
            chat_id,
            f"🆔 Your Telegram IDs (copy into studio/.env — never share publicly):\n• user_id: {user_id}\n• chat_id: {chat_id}",
        )
        return

    if not is_authorized(user_id, chat_id, allowed_users, allowed_chats):
        return  # Silent drop for unauthorized users!

    # Handle direct video file sent from phone (e.g. AI hook MP4 or clip MP4!)
    video_obj = msg.get("video") or (msg.get("document") if str((msg.get("document") or {}).get("mime_type", "")).startswith("video/") else None)
    if video_obj and video_obj.get("file_id"):
        is_hook_vid = "hook" in text.lower()
        tg.send_message(chat_id, "⬇️ Downloading your video from Telegram...")
        saved = tg.download_file(video_obj["file_id"], TG_UPLOADS_DIR, prefix="hook" if is_hook_vid else "clip")
        if not saved:
            tg.send_message(chat_id, "❌ Could not download that video (check Telegram's 20MB bot download limit, or send a URL instead).")
            return
        d = get_draft(chat_id)
        if is_hook_vid:
            d = update_draft(chat_id, {"hook_source": str(saved)})
            tg.send_message(chat_id, f"🪝 Saved video as AI/Custom Hook! Now share 4 clip links + /title.")
        else:
            clips = list(d.get("clip_urls") or [])
            clips.append(str(saved))
            d = update_draft(chat_id, {"clip_urls": clips})
        card, kb = _draft_card(d)
        tg.send_message(chat_id, card, reply_markup=kb)
        return

    if not text:
        return

    low = text.lower()
    if low.startswith(("/start", "/help")):
        help_txt = (
            "🤖 LA CASA DEL CONTENIDO — Phone Controller\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Control your PC Studio from bed:\n\n"
            "1️⃣ Tap /new to start a Manual video draft\n"
            "2️⃣ Share TikTok/IG links straight to this chat (auto-collected 1..5!)\n"
            "3️⃣ Set title: /title Ranking Funniest Cat Heist Moments\n"
            "4️⃣ Optional Hook: /hook <url> (or send a video with caption 'hook')\n"
            "5️⃣ Optional Style: /style keep build-ups, orange theme\n"
            "6️⃣ Tap 🎬 Run Semi (renders & sends preview here!) or 🚀 Run Full\n\n"
            "⚡ Power Mode: paste /manual + channel/title/style/links in 1 message.\n"
            "🤖 Auto Mode: /auto [optional idea] (runs Automatic Semi Production).\n"
            "📊 /hq — live crew status | /status — current draft | /clear — reset."
        )
        d = get_draft(chat_id)
        _, kb = _draft_card(d)
        tg.send_message(chat_id, help_txt, reply_markup=kb)
        return

    if low.startswith("/new") or low.startswith("/clear"):
        d = reset_draft(chat_id)
        card, kb = _draft_card(d)
        tg.send_message(chat_id, "🆕 Fresh manual draft ready!\n\n" + card, reply_markup=kb)
        return

    if low.startswith("/status"):
        card, kb = _draft_card(get_draft(chat_id))
        tg.send_message(chat_id, card, reply_markup=kb)
        return

    if low.startswith("/hq"):
        try:
            snap = hq.get("/api/snapshot")
            running = "🟢 RUNNING" if snap.get("pipeline_running") else "⚪ IDLE"
            lines = [f"🏢 HQ Status: {running}", f"🎞️ Used clips: {snap.get('used_clips_count', 0)}"]
            for a in snap.get("agents", []):
                lines.append(f"• {a['name']}: [{a['status']}] {a.get('message', '')[:60]}")
            tg.send_message(chat_id, "\n".join(lines))
        except Exception as exc:
            tg.send_message(chat_id, f"❌ HQ offline: {exc}")
        return

    if low.startswith("/title"):
        val = text[6:].strip()
        if not val:
            tg.send_message(chat_id, "Usage: /title Ranking Funniest Orange Cat Moments")
            return
        d = update_draft(chat_id, {"title": val})
        card, kb = _draft_card(d)
        tg.send_message(chat_id, f"✅ Title set!\n\n{card}", reply_markup=kb)
        return

    if low.startswith("/hook"):
        val = text[5:].strip()
        if val.lower() in ("clear", "none", "off", "-"):
            d = update_draft(chat_id, {"hook_source": None})
            card, kb = _draft_card(d)
            tg.send_message(chat_id, "🧹 Hook cleared (back to 5 clip links).\n\n" + card, reply_markup=kb)
            return
        urls = URL_RE.findall(val)
        hook_val = urls[0] if urls else val
        if not hook_val:
            tg.send_message(chat_id, "Usage: /hook <url or .mp4 path> (or send a video with caption 'hook', or /hook clear)")
            return
        d = update_draft(chat_id, {"hook_source": hook_val})
        card, kb = _draft_card(d)
        tg.send_message(chat_id, f"🪝 Hook saved!\n\n{card}", reply_markup=kb)
        return

    if low.startswith("/style"):
        val = text[6:].strip()
        d = update_draft(chat_id, {"style_notes": val})
        card, kb = _draft_card(d)
        tg.send_message(chat_id, f"🎨 Style notes saved!\n\n{card}", reply_markup=kb)
        return

    if low.startswith("/color"):
        c = text[6:].strip().lower()
        hex_c = COLOR_MAP.get(c, c if re.fullmatch(r"#[0-9a-f]{6}", c) else None)
        if not hex_c:
            tg.send_message(chat_id, f"Available colors: {', '.join(COLOR_MAP.keys())} (or #RRGGBB)")
            return
        d = update_draft(chat_id, {"topic_color": hex_c})
        card, kb = _draft_card(d)
        tg.send_message(chat_id, f"🎨 Topic color set to {hex_c}!\n\n{card}", reply_markup=kb)
        return

    if low.startswith("/bait"):
        b = text[5:].strip().lower()
        val = b not in ("off", "false", "no", "0")
        d = update_draft(chat_id, {"engagement_bait": val})
        card, kb = _draft_card(d)
        tg.send_message(chat_id, f"🔢 Engagement-bait numbering: {'ON' if val else 'OFF'}\n\n{card}", reply_markup=kb)
        return

    if low.startswith("/channel"):
        slug = text[8:].strip().lower()
        cfg = load_studio_config()
        valid = [c["slug"] for c in cfg.get("channels", [])]
        if slug not in valid:
            tg.send_message(chat_id, f"Available channels: {', '.join(valid)}")
            return
        d = update_draft(chat_id, {"channel": slug})
        card, kb = _draft_card(d)
        tg.send_message(chat_id, f"📺 Channel switched to {_channel_display(slug)}!\n\n{card}", reply_markup=kb)
        return

    if low.startswith("/manual"):
        parsed = parse_manual_block(text)
        skip_pub = parsed.get("mode", "semi") != "full"
        _launch_manual_from_draft(tg, hq, chat_id, parsed, skip_publish=skip_pub)
        return

    if low.startswith("/auto"):
        idea = text[5:].strip() or None
        prev_vid = None
        try:
            snap = hq.get("/api/snapshot")
            vids = snap.get("videos") or []
            prev_vid = vids[0]["name"] if vids else None
        except Exception:
            tg.send_message(chat_id, "❌ Local 3D HQ server (127.0.0.1:8787) is offline!")
            return
        code, res = hq.post(
            "/api/ceo/run",
            {
                "channel": get_draft(chat_id)["channel"],
                "direction": idea,
                "dry_run": False,
                "skip_publish": True,
                "use_flow": False,
                "live": False,
                "with_meeting": True,
            },
        )
        if code != 200 or not res.get("ok"):
            tg.send_message(chat_id, f"❌ HQ refused auto job: {res.get('error')}")
            return
        tg.send_message(chat_id, f"🤖 Launched AUTOMATIC Semi Production (with Strategy Meeting){f' on: {idea}' if idea else ''}!\nI'll send the rendered Short right here when Denver finishes.")
        threading.Thread(target=_watch_and_deliver, args=(tg, hq, chat_id, idea or "Auto Short", prev_vid), daemon=True).start()
        return

    # Auto-collect any shared TikTok/Instagram URLs straight into the active draft!
    found_urls = URL_RE.findall(text)
    if found_urls:
        d = get_draft(chat_id)
        clips = list(d.get("clip_urls") or [])
        added = 0
        for u in found_urls:
            if u not in clips:
                clips.append(u)
                added += 1
        d = update_draft(chat_id, {"clip_urls": clips})
        card, kb = _draft_card(d)
        tg.send_message(chat_id, f"✅ Added {added} clip link(s)!\n\n{card}", reply_markup=kb)
        return

    tg.send_message(chat_id, "Send TikTok/IG links directly, or tap /new, /title, /hook, /style, /status, or /help.")


def handle_callback(
    tg: TelegramAPI,
    hq: HQClient,
    cb: dict[str, Any],
    allowed_users: set[int],
    allowed_chats: set[int],
) -> None:
    cb_id = cb.get("id", "")
    user_id = (cb.get("from") or {}).get("id")
    msg = cb.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    data = str(cb.get("data") or "")

    if chat_id is None or not is_authorized(user_id, chat_id, allowed_users, allowed_chats):
        tg.answer_callback(cb_id, "Unauthorized")
        return

    if data == "run:semi":
        tg.answer_callback(cb_id, "Launching Semi Production...")
        _launch_manual_from_draft(tg, hq, chat_id, get_draft(chat_id), skip_publish=True)
    elif data == "run:full":
        tg.answer_callback(cb_id, "Launching Full Draft Production...")
        _launch_manual_from_draft(tg, hq, chat_id, get_draft(chat_id), skip_publish=False)
    elif data == "draft:clear":
        tg.answer_callback(cb_id, "Draft cleared")
        card, kb = _draft_card(reset_draft(chat_id))
        tg.send_message(chat_id, "🗑️ Draft cleared.\n\n" + card, reply_markup=kb)
    elif data == "draft:undo":
        d = get_draft(chat_id)
        clips = list(d.get("clip_urls") or [])
        if clips:
            clips.pop()
            d = update_draft(chat_id, {"clip_urls": clips})
            tg.answer_callback(cb_id, "Removed last clip")
        else:
            tg.answer_callback(cb_id, "No clips to undo")
        card, kb = _draft_card(d)
        tg.send_message(chat_id, card, reply_markup=kb)
    elif data == "pick:channel":
        tg.answer_callback(cb_id)
        cfg = load_studio_config()
        rows = [
            [{"text": f"📺 {c['display_name']} ({c['handle']})", "callback_data": f"setch:{c['slug']}"}]
            for c in cfg.get("channels", [])
        ]
        tg.send_message(chat_id, "Choose channel:", reply_markup={"inline_keyboard": rows})
    elif data.startswith("setch:"):
        slug = data.split(":", 1)[1]
        d = update_draft(chat_id, {"channel": slug})
        tg.answer_callback(cb_id, f"Channel: {slug}")
        card, kb = _draft_card(d)
        tg.send_message(chat_id, card, reply_markup=kb)
    elif data == "pick:color":
        tg.answer_callback(cb_id)
        kb = {
            "inline_keyboard": [
                [
                    {"text": "🩵 Cyan", "callback_data": "setcol:cyan"},
                    {"text": "🧡 Orange", "callback_data": "setcol:orange"},
                    {"text": "💛 Yellow", "callback_data": "setcol:yellow"},
                ],
                [
                    {"text": "💜 Purple", "callback_data": "setcol:purple"},
                    {"text": "💚 Green", "callback_data": "setcol:green"},
                    {"text": "🩷 Rose", "callback_data": "setcol:rose"},
                ],
            ]
        }
        tg.send_message(chat_id, "Choose title topic color:", reply_markup=kb)
    elif data.startswith("setcol:"):
        cname = data.split(":", 1)[1]
        d = update_draft(chat_id, {"topic_color": COLOR_MAP.get(cname, "#00E5FF")})
        tg.answer_callback(cb_id, f"Color: {cname}")
        card, kb = _draft_card(d)
        tg.send_message(chat_id, card, reply_markup=kb)


def run_bot_forever() -> int:
    load_local_env()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print(
            "[telegram-bot] TELEGRAM_BOT_TOKEN is empty. Copy studio/.env.example -> studio/.env and paste your @BotFather token there.",
            flush=True,
        )
        return 1

    allowed_users = parse_id_set(os.environ.get("TELEGRAM_ALLOWED_USERS"))
    allowed_chats = parse_id_set(os.environ.get("TELEGRAM_ALLOWED_CHATS"))
    hq_url = os.environ.get("HQ_SERVER_URL", "http://127.0.0.1:8787").strip()

    tg = TelegramAPI(token)
    hq = HQClient(hq_url)

    me = tg.call("getMe", timeout=15)
    bot_user = (me.get("result") or {}).get("username", "unknown")
    print(
        f"[telegram-bot] Online as @{bot_user} -> HQ {hq_url} | allowed_users={len(allowed_users)} allowed_chats={len(allowed_chats)}",
        flush=True,
    )
    if not allowed_users and not allowed_chats:
        print(
            "[telegram-bot] SECURITY LOCK: TELEGRAM_ALLOWED_USERS is empty — only `/myid` is active until you paste your user_id into studio/.env!",
            flush=True,
        )

    offset = 0
    while True:
        try:
            res = tg.call(
                "getUpdates",
                {
                    "offset": offset,
                    "timeout": 25,
                    "allowed_updates": ["message", "channel_post", "callback_query"],
                },
                timeout=35,
            )
            for upd in res.get("result") or []:
                offset = max(offset, int(upd["update_id"]) + 1)
                if "message" in upd:
                    handle_message(tg, hq, upd["message"], allowed_users, allowed_chats)
                elif "channel_post" in upd:
                    handle_message(tg, hq, upd["channel_post"], allowed_users, allowed_chats)
                elif "callback_query" in upd:
                    handle_callback(tg, hq, upd["callback_query"], allowed_users, allowed_chats)
        except KeyboardInterrupt:
            print("[telegram-bot] Stopped cleanly.", flush=True)
            return 0
        except Exception as exc:
            print(f"[telegram-bot] Poll error: {mask_secrets(str(exc), token)}", flush=True)
            time.sleep(3)


if __name__ == "__main__":
    raise SystemExit(run_bot_forever())
