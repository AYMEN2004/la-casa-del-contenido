#!/usr/bin/env python3
"""
Organized Multi-Department Telegram Bot Controller (`studio/agents/telegram_bot.py`).

Architecture & Security (aligned with `ai-agent-hq-architect` skill):
  - ZERO external bot SDK dependencies (pure Python stdlib `urllib.request` long-polling + multipart uploads).
  - ZERO secrets in code or chat: reads `studio/.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USERS`,
    `TELEGRAM_ALLOWED_CHATS`). Empty allowlist = REFUSES ALL COMMANDS (except safe read-only `/myid`).
  - MULTI-DEPARTMENT FORUM TOPICS (`message_thread_id`):
      * Keeps every channel & department strictly isolated inside your private HQ Supergroup:
        `🎬 <Channel Name>`, `📊 Executive Reports`, `🛠️ R&D — Palermo`, `🚨 Urgent Alerts`, `📖 Studio Manual`.
      * Drafts are isolated per `(chat_id, thread_id)` and auto-bound to that topic's channel slug!
  - 1-TAP VIDEO APPROVALS:
      * Every Semi Production `.mp4` preview arrives with `✅ Approve & Stage Drafts` / `❌ Reject` buttons.
      * Approval runs `publisher_agent.py` strictly in Safe Draft Mode (NEVER auto-live!).
  - NATIVE `/` MENU + `/help` USER CATALOG + `/rd` (Palermo Harness² Audit) + `/report` (Executive PDF Report).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

STUDIO_DIR = Path(__file__).resolve().parent.parent
AGENTS_DIR = Path(__file__).resolve().parent
STATE_DIR = STUDIO_DIR / "state"
LOGS_DIR = STUDIO_DIR / "logs"
ENV_PATH = STUDIO_DIR / ".env"
DRAFTS_PATH = STATE_DIR / "telegram_drafts.json"
TOPICS_PATH = STATE_DIR / "telegram_topics.json"
APPROVALS_PATH = STATE_DIR / "telegram_approvals.json"
TG_UPLOADS_DIR = STUDIO_DIR / "downloads" / "telegram_uploads"

sys.path.insert(0, str(AGENTS_DIR))
from bus import get_default_channel_slug, load_studio_config  # noqa: E402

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

BOT_COMMANDS = [
    {"command": "help", "description": "Full Studio User Catalog & simple quick guide"},
    {"command": "status", "description": "Show current channel draft & launch buttons"},
    {"command": "new", "description": "Start a fresh Manual video draft"},
    {"command": "title", "description": "Set video title (/title Ranking Funniest ...)"},
    {"command": "hook", "description": "Set optional Clip #1 Hook URL/path (/hook clear)"},
    {"command": "style", "description": "Set Denver pacing & label notes"},
    {"command": "color", "description": "Set title accent color (cyan, orange, yellow...)"},
    {"command": "auto", "description": "Run Automatic Semi Production (/auto [idea])"},
    {"command": "hq", "description": "Live 7-agent 3D HQ crew status"},
    {"command": "rd", "description": "Ask Palermo to run a Harness² R&D audit"},
    {"command": "report", "description": "Executive Studio Summary + PDF + British voice note"},
    {"command": "voice", "description": "Switch & audition British Male Kokoro report voices"},
    {"command": "talk", "description": "Talk to Main Agent & get a British voice reply"},
    {"command": "reset_chat", "description": "Reset Main Agent Telegram voice chat memory"},
    {"command": "setup_topics", "description": "Create & organize all HQ Forum Group topics"},
    {"command": "myid", "description": "Show your Telegram User, Chat & Topic IDs"},
]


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
# Atomic Persistence (Drafts, Forum Topics Map, Pending Video Approvals)
# ---------------------------------------------------------------------------

_STATE_LOCK = threading.Lock()


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def load_topics_map() -> dict[str, Any]:
    return _read_json(TOPICS_PATH, {"hq_chat_id": None, "topics": {}})


def save_topics_map(data: dict[str, Any]) -> None:
    with _STATE_LOCK:
        _atomic_write_json(TOPICS_PATH, data)


def resolve_topic_route(role_or_channel: str) -> tuple[int | None, int | None]:
    """Return `(hq_chat_id, thread_id)` for a channel slug (`channel:<slug>`) or department (`reports`, `rd`, `alerts`, `help`)."""
    tm = load_topics_map()
    hq_cid = tm.get("hq_chat_id")
    topics = tm.get("topics") or {}
    entry = topics.get(role_or_channel) or topics.get(f"channel:{role_or_channel}")
    if hq_cid and isinstance(entry, dict) and entry.get("thread_id"):
        return int(hq_cid), int(entry["thread_id"])
    return None, None


def _topic_channel_for(chat_id: int, thread_id: int | None) -> str | None:
    if thread_id is None:
        return None
    tm = load_topics_map()
    if tm.get("hq_chat_id") != chat_id:
        return None
    for info in (tm.get("topics") or {}).values():
        if isinstance(info, dict) and info.get("thread_id") == thread_id and info.get("channel_slug"):
            return str(info["channel_slug"])
    return None


def _is_boss_voice_topic(chat_id: int, thread_id: int | None) -> bool:
    if thread_id is None:
        return False
    tm = load_topics_map()
    if tm.get("hq_chat_id") != chat_id:
        return False
    bv = (tm.get("topics") or {}).get("boss_voice")
    return isinstance(bv, dict) and bv.get("thread_id") == thread_id


def _draft_key(chat_id: int, thread_id: int | None = None) -> str:
    return f"{chat_id}:{thread_id}" if thread_id else str(chat_id)


def default_draft(channel_override: str | None = None) -> dict[str, Any]:
    first_slug = channel_override or get_default_channel_slug()
    return {
        "channel": first_slug,
        "title": "",
        "hook_source": None,
        "clip_urls": [],
        "topic_color": "#00E5FF",
        "style_notes": "",
        "engagement_bait": True,
    }


def get_draft(chat_id: int, thread_id: int | None = None) -> dict[str, Any]:
    locked_ch = _topic_channel_for(chat_id, thread_id)
    key = _draft_key(chat_id, thread_id)
    with _STATE_LOCK:
        all_d = _read_json(DRAFTS_PATH, {})
        d = all_d.get(key)
        if not d:
            d = default_draft(locked_ch)
            all_d[key] = d
            _atomic_write_json(DRAFTS_PATH, all_d)
        elif locked_ch and d.get("channel") != locked_ch:
            d["channel"] = locked_ch
            all_d[key] = d
            _atomic_write_json(DRAFTS_PATH, all_d)
        return dict(d)


def update_draft(chat_id: int, patch: dict[str, Any], thread_id: int | None = None) -> dict[str, Any]:
    locked_ch = _topic_channel_for(chat_id, thread_id)
    key = _draft_key(chat_id, thread_id)
    with _STATE_LOCK:
        all_d = _read_json(DRAFTS_PATH, {})
        cur = all_d.get(key) or default_draft(locked_ch)
        cur.update(patch)
        if locked_ch:
            cur["channel"] = locked_ch
        all_d[key] = cur
        _atomic_write_json(DRAFTS_PATH, all_d)
        return dict(cur)


def reset_draft(chat_id: int, thread_id: int | None = None) -> dict[str, Any]:
    locked_ch = _topic_channel_for(chat_id, thread_id)
    key = _draft_key(chat_id, thread_id)
    with _STATE_LOCK:
        all_d = _read_json(DRAFTS_PATH, {})
        fresh = default_draft(locked_ch)
        all_d[key] = fresh
        _atomic_write_json(DRAFTS_PATH, all_d)
        return dict(fresh)


def save_pending_approval(rec: dict[str, Any]) -> str:
    aid = f"ap_{int(time.time())}_{uuid.uuid4().hex[:4]}"
    with _STATE_LOCK:
        all_a = _read_json(APPROVALS_PATH, {})
        all_a[aid] = {**rec, "id": aid, "status": "pending", "created_at": datetime.now().isoformat(timespec="seconds")}
        # Keep most recent 40 approvals
        if len(all_a) > 40:
            for old_k in list(all_a.keys())[:-40]:
                del all_a[old_k]
        _atomic_write_json(APPROVALS_PATH, all_a)
    return aid


def get_approval(aid: str) -> dict[str, Any] | None:
    with _STATE_LOCK:
        all_a = _read_json(APPROVALS_PATH, {})
        rec = all_a.get(aid)
        return dict(rec) if isinstance(rec, dict) else None


def update_approval(aid: str, patch: dict[str, Any]) -> None:
    with _STATE_LOCK:
        all_a = _read_json(APPROVALS_PATH, {})
        if aid in all_a and isinstance(all_a[aid], dict):
            all_a[aid].update(patch)
            _atomic_write_json(APPROVALS_PATH, all_a)


# ---------------------------------------------------------------------------
# One-Shot Structured Message Parser (`/manual`)
# ---------------------------------------------------------------------------

def parse_manual_block(text: str, channel_override: str | None = None) -> dict[str, Any]:
    draft = default_draft(channel_override)
    mode = "semi"
    clips: list[str] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.lower().startswith("/manual"):
            continue
        low = line.lower()
        if low.startswith("channel:") and not channel_override:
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
# Telegram Bot API + Local HQ HTTP Client (Pure Stdlib + Forum Topic Support)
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

    def set_my_commands(self, commands: list[dict[str, str]]) -> bool:
        try:
            res = self.call("setMyCommands", {"commands": commands}, timeout=15)
            return bool(res.get("ok"))
        except Exception:
            return False

    def create_forum_topic(self, chat_id: int, name: str, icon_color: int | None = None) -> int | None:
        body: dict[str, Any] = {"chat_id": chat_id, "name": name[:128]}
        if icon_color is not None:
            body["icon_color"] = icon_color
        res = self.call("createForumTopic", body, timeout=20)
        if res.get("ok") and isinstance(res.get("result"), dict):
            return int(res["result"]["message_thread_id"])
        return None

    def pin_chat_message(self, chat_id: int, message_id: int) -> None:
        try:
            self.call("pinChatMessage", {"chat_id": chat_id, "message_id": message_id, "disable_notification": True}, timeout=15)
        except Exception:
            pass

    def send_chat_action(self, chat_id: int, action: str = "typing", thread_id: int | None = None) -> None:
        try:
            body: dict[str, Any] = {"chat_id": chat_id, "action": action}
            if thread_id:
                body["message_thread_id"] = thread_id
            self.call("sendChatAction", body, timeout=10)
        except Exception:
            pass

    def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        thread_id: int | None = None,
    ) -> int | None:
        clean = mask_secrets(text, self.token)
        chunks = [clean[i : i + 3900] for i in range(0, len(clean), 3900)] or ["(empty)"]
        last_msg_id: int | None = None
        for idx, ch_txt in enumerate(chunks):
            body: dict[str, Any] = {"chat_id": chat_id, "text": ch_txt, "disable_web_page_preview": True}
            if thread_id:
                body["message_thread_id"] = thread_id
            if reply_markup and idx == len(chunks) - 1:
                body["reply_markup"] = reply_markup
            try:
                res = self.call("sendMessage", body, timeout=20)
                if res.get("ok") and isinstance(res.get("result"), dict):
                    last_msg_id = int(res["result"].get("message_id", 0) or 0) or last_msg_id
            except Exception as exc:
                print(f"[tg] sendMessage failed: {mask_secrets(str(exc), self.token)}", flush=True)
        return last_msg_id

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

    def _send_multipart_file(
        self,
        method: str,
        field_name: str,
        mime_type: str,
        chat_id: int,
        file_path: Path,
        *,
        caption: str = "",
        thread_id: int | None = None,
        reply_markup: dict[str, Any] | None = None,
        extra_fields: dict[str, str] | None = None,
    ) -> bool:
        if not file_path.exists() or file_path.stat().st_size > 49 * 1024 * 1024:
            return False
        boundary = f"----StudioHQBoundary{uuid.uuid4().hex}"
        parts: list[bytes] = []

        def add_field(name: str, value: str) -> None:
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
            )

        add_field("chat_id", str(chat_id))
        if thread_id:
            add_field("message_thread_id", str(thread_id))
        if caption:
            add_field("caption", mask_secrets(caption[:1000], self.token))
        if reply_markup:
            add_field("reply_markup", json.dumps(reply_markup, ensure_ascii=False))
        for k, v in (extra_fields or {}).items():
            add_field(k, v)

        header = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{field_name}"; filename="{file_path.name}"\r\n'
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode("utf-8")
        body = b"".join(parts) + header + file_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/{method}",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                res = json.loads(resp.read().decode("utf-8", errors="replace"))
                return bool(res.get("ok"))
        except Exception as exc:
            print(f"[tg] {method} failed: {mask_secrets(str(exc), self.token)}", flush=True)
            return False

    def send_video(
        self,
        chat_id: int,
        video_path: Path,
        caption: str = "",
        thread_id: int | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        return self._send_multipart_file(
            "sendVideo",
            "video",
            "video/mp4",
            chat_id,
            video_path,
            caption=caption,
            thread_id=thread_id,
            reply_markup=reply_markup,
            extra_fields={"supports_streaming": "true"},
        )

    def send_document(
        self,
        chat_id: int,
        doc_path: Path,
        caption: str = "",
        thread_id: int | None = None,
    ) -> bool:
        return self._send_multipart_file(
            "sendDocument",
            "document",
            "application/pdf" if doc_path.suffix.lower() == ".pdf" else "application/octet-stream",
            chat_id,
            doc_path,
            caption=caption,
            thread_id=thread_id,
        )

    def send_voice(
        self,
        chat_id: int,
        ogg_path: Path,
        caption: str = "",
        thread_id: int | None = None,
    ) -> bool:
        return self._send_multipart_file(
            "sendVoice",
            "voice",
            "audio/ogg",
            chat_id,
            ogg_path,
            caption=caption,
            thread_id=thread_id,
        )


class HQClient:
    def __init__(self, base_url: str) -> None:
        self.base = base_url.rstrip("/")

    def get(self, path: str, timeout: int = 15) -> dict[str, Any]:
        req = urllib.request.Request(f"{self.base}{path}", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def post(self, path: str, payload: dict[str, Any], timeout: int = 25) -> tuple[int, dict[str, Any]]:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read().decode("utf-8", errors="replace"))
            except Exception:
                body = {"ok": False, "error": str(exc)}
            return exc.code, body


# ---------------------------------------------------------------------------
# Comprehensive Plain-English `/help` User Catalog + Forum Topic Provisioning
# ---------------------------------------------------------------------------

def build_user_catalog_text() -> str:
    cfg = load_studio_config()
    chs = cfg.get("channels") or []
    first_ch = chs[0]["display_name"] if chs else "Channel 01"
    ch_names = ", ".join(f"{c['display_name']} ({c['handle']})" for c in chs) or "Channel 01"
    return (
        "📖 LA CASA DEL CONTENIDO — STUDIO USER CATALOG\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "Simple cheat-sheet whenever you forget how anything works:\n\n"
        "🏢 1. YOUR HQ DEPARTMENT ROOMS (FORUM TOPICS)\n"
        "Each topic is strictly isolated so channels & reports never mix:\n"
        "• 🎙️ Boss Voice Line — Hold 🎤 mic (or type!) to have a 2-way voice conversation with your Main Agent (100% local Whisper + British Kokoro voice, $0 forever)!\n"
        f"• 🎬 {first_ch} — Channel 1 room. Drop 5 links, watch rendered .mp4 previews, and tap ✅ Approve & Stage Drafts!\n"
        "• 📊 Executive Reports — Type /report anytime for studio stats + downloadable PDF + British Male Kokoro voice briefing!\n"
        "• 🛠️ R&D — Palermo — Type /rd to ask Palermo to audit your logs & suggest safe Harness² upgrades.\n"
        "• 🚨 Urgent Alerts — Login/CAPTCHA pauses, quota limits, or failed runs.\n"
        "• 📖 Studio Manual — This guide (pinned so you can always find it!).\n\n"
        "📱 2. MAKE A VIDEO MANUALLY (FROM BED — 4 STEPS)\n"
        f"1️⃣ Go to your channel topic (e.g. 🎬 {first_ch}) or DM me.\n"
        "2️⃣ Set the title:\n"
        "    /title Ranking Funniest Cat Fails\n"
        "3️⃣ Share 5 TikTok or Instagram links (one by one, or all in 1 message).\n"
        "    • Want a custom Clip #1 Hook? Send /hook <url> (or upload a video with caption 'hook') + only 4 links.\n"
        "    • Want custom pacing/vibe? Send /style keep build-ups, punchy labels.\n"
        "4️⃣ Tap 🎬 Run Semi (Preview)!\n"
        "    → Rio downloads your exact clips → Denver Vision-edits & renders → I send the finished .mp4 right here with:\n"
        "       [ ✅ Approve & Stage Drafts ]  [ ❌ Reject / Skip ]\n"
        "    → Tap ✅ Approve and Helsinki stages Safe Drafts across YouTube, TikTok, Instagram & Facebook (never auto-posts live!).\n\n"
        "🤖 3. AUTOMATIC MODE (LET THE CREW DO EVERYTHING)\n"
        "• Send /auto  (Berlin invents a fresh viral topic + Strategy Meeting)\n"
        "• Or /auto orange cat heist  (give Berlin a direction)\n"
        "• Renders the Short and sends the preview .mp4 right here for your 1-tap approval!\n\n"
        "⚡ 4. POWER ONE-SHOT MESSAGE (/manual)\n"
        "Paste everything in one message:\n"
        "  /manual\n"
        "  title: Ranking Wildest Cat Jumps\n"
        "  color: orange\n"
        "  style: keep jump build-ups\n"
        "  https://tiktok.com/...\n"
        "  (5 links total)\n\n"
        "🛠️ 5. ALL QUICK COMMANDS\n"
        "• /help — Open this catalog\n"
        "• /status — View your current draft + buttons\n"
        "• /new or /clear — Start a fresh draft\n"
        "• /title <text> — Set video title\n"
        "• /hook <url|clear> — Set or clear custom Clip #1 hook\n"
        "• /style <notes> — Give Denver pacing/label notes\n"
        "• /color <cyan|orange|yellow|purple|green|rose>\n"
        "• /bait <on|off> — Toggle 1·2·3·6·4 engagement-bait ranks\n"
        "• /auto [idea] — Launch Automatic Semi Production\n"
        "• /hq — Live status of all 7 agents on your PC\n"
        "• /rd [focus] — Ask Palermo to run a Harness² R&D audit\n"
        "• /report — Generate Executive Studio Summary + PDF + British voice note\n"
        "• /voice — Switch & audition British Male voices (George, Daniel, Lewis, Fable)\n"
        "• /talk <msg> — Chat with Main Agent & get a British Male voice reply (or just hold 🎤 mic anywhere!)\n"
        "• /reset_chat — Reset Main Agent Telegram voice chat memory\n"
        "• /myid — Show your Telegram User, Chat & Topic IDs\n\n"
        f"📺 Active Channels: {ch_names}\n"
        "🖥️ 3D HQ Dashboard on PC: http://127.0.0.1:8787"
    )


def setup_hq_forum_topics(tg: TelegramAPI, chat_id: int) -> dict[str, Any]:
    """Create & bind organized department Topics inside the user's private Forum Supergroup."""
    cfg = load_studio_config()
    tm = load_topics_map()
    if tm.get("hq_chat_id") != chat_id:
        tm = {"hq_chat_id": chat_id, "topics": {}}
    topics: dict[str, Any] = tm.setdefault("topics", {})
    created: list[str] = []

    # 1. One dedicated Topic per configured Channel (completely isolated!)
    for ch in cfg.get("channels") or []:
        slug = ch["slug"]
        key = f"channel:{slug}"
        if key not in topics:
            name = f"🎬 {ch['display_name']}"
            tid = tg.create_forum_topic(chat_id, name, icon_color=0x6FB9F0)
            if tid:
                topics[key] = {"thread_id": tid, "name": name, "role": "channel", "channel_slug": slug}
                created.append(name)
                card, kb = _draft_card(default_draft(slug), locked_channel=True)
                tg.send_message(
                    chat_id,
                    f"📺 Welcome to {ch['display_name']} ({ch['handle']})!\n"
                    "This department is isolated strictly to this channel.\n"
                    "Share 5 links + /title, or send /auto to let the crew produce a Short for your 1-tap approval!\n\n" + card,
                    reply_markup=kb,
                    thread_id=tid,
                )

    # 2. Core HQ Departments
    dept_specs = [
        (
            "boss_voice",
            "🎙️ Boss Voice Line",
            0xFF93B2,
            "🎙️ Direct 2-Way Voice Line with Your Main Agent (Mastermind)\n\n"
            "Hold the 🎤 mic button and talk naturally — or just type a message here!\n"
            "• Your voice is transcribed 100% locally via faster-whisper\n"
            "• Answered with full studio + Obsidian context\n"
            "• Spoken back in George's British Male Kokoro voice ($0 forever!)\n\n"
            "You can also ask me to run /report, ask Palermo for an audit, or launch an Auto Semi video by voice!\n"
            "Send /reset_chat anytime for a fresh conversation.",
        ),
        ("reports", "📊 Executive Reports", 0x8EEE98, "📊 Executive Reports Department\n\nType /report anytime for a live Studio Executive Summary + downloadable PDF + British Male Kokoro voice briefing!"),
        ("rd", "🛠️ R&D — Palermo", 0xFFD67E, "🛠️ Palermo's Harness² R&D Department\n\nType /rd (or /rd <focus>) to ask Palermo to audit real studio logs & suggest safe Git-sandboxed upgrades."),
        ("alerts", "🚨 Urgent Alerts", 0xFB6F5F, "🚨 Urgent Alerts Room\n\nCAPTCHA/2FA pauses, quota limits, and critical pipeline alerts will appear here immediately."),
        ("help", "📖 Studio Manual", 0xCB86DB, None),
    ]
    for key, name, color, welcome in dept_specs:
        if key not in topics:
            tid = tg.create_forum_topic(chat_id, name, icon_color=color)
            if tid:
                topics[key] = {"thread_id": tid, "name": name, "role": key}
                created.append(name)
                if key == "help":
                    mid = tg.send_message(chat_id, build_user_catalog_text(), thread_id=tid)
                    if mid:
                        tg.pin_chat_message(chat_id, mid)
                elif welcome:
                    tg.send_message(chat_id, welcome, thread_id=tid)

    save_topics_map(tm)
    return {"ok": True, "hq_chat_id": chat_id, "created": created, "topics": topics}


# ---------------------------------------------------------------------------
# Formatted Cards, Executive PDF Report, & 1-Tap Video Approval Flow
# ---------------------------------------------------------------------------

def _channel_display(slug: str) -> str:
    cfg = load_studio_config()
    for c in cfg.get("channels", []):
        if c["slug"] == slug:
            return f"{c['display_name']} ({c['handle']})"
    return slug


def _draft_card(draft: dict[str, Any], *, locked_channel: bool = False) -> tuple[str, dict[str, Any]]:
    has_hook = bool(draft.get("hook_source"))
    needed = 4 if has_hook else 5
    clips = draft.get("clip_urls") or []
    ready = bool(draft.get("title", "").strip()) and len(clips) >= needed

    lines = [
        "🎬 MANUAL PRODUCTION DRAFT",
        "━━━━━━━━━━━━━━━━━━━━",
        f"📺 Channel: {_channel_display(draft['channel'])}" + (" 🔒" if locked_channel else ""),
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
        lines.append("\n✅ READY TO LAUNCH! Tap Semi (preview + 1-tap approve) or Full (direct drafts):")
    else:
        rem = max(0, needed - len(clips))
        todo = []
        if not draft.get("title", "").strip():
            todo.append("send /title ...")
        if rem > 0:
            todo.append(f"share {rem} more clip link(s)")
        lines.append("\n⏳ Still needed: " + " + ".join(todo))

    row2 = [{"text": "🎨 Pick Color", "callback_data": "pick:color"}]
    if not locked_channel:
        row2.insert(0, {"text": "📺 Pick Channel", "callback_data": "pick:channel"})

    keyboard = {
        "inline_keyboard": [
            [
                {"text": "🎬 Run Semi (Preview)", "callback_data": "run:semi"},
                {"text": "🚀 Run Full (Drafts)", "callback_data": "run:full"},
            ],
            row2,
            [
                {"text": "↩️ Undo Last Clip", "callback_data": "draft:undo"},
                {"text": "🗑️ Clear Draft", "callback_data": "draft:clear"},
            ],
        ]
    }
    return "\n".join(lines), keyboard


def _generate_executive_report(hq: HQClient) -> tuple[str, Path | None, str]:
    """Build a crisp text executive briefing, formatted PDF (reportlab), and spoken British script."""
    snap = hq.get("/api/snapshot", timeout=15)
    rd = {}
    try:
        rd = hq.get("/api/rd/proposals", timeout=10).get("store") or {}
    except Exception:
        pass

    jobs = snap.get("recent_jobs") or []
    uploads = snap.get("recent_uploads") or []
    videos = snap.get("videos") or []
    sched = snap.get("scheduler") or {}
    cfg = sched.get("config") or {}
    done_jobs = sum(1 for j in jobs if j.get("status") == "completed")
    ok_uploads = sum(1 for u in uploads if u.get("status") == "ok")
    active_props = [p for p in (rd.get("proposals") or []) if p.get("status") not in ("discarded", "rolled_back")]

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"📊 EXECUTIVE STUDIO REPORT — {now_str}",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"🏢 Studio: {snap.get('studio_name', 'La Casa del Contenido')}",
        f"🎞️ Rendered Shorts Ready: {len(videos)}",
        f"📎 Unique Clips Tracked: {snap.get('used_clips_count', 0)}",
        f"🎬 Recent Jobs Completed: {done_jobs}/{len(jobs)}",
        f"📤 Safe Drafts Staged: {ok_uploads}",
        f"📅 Daily Automation: {cfg.get('mode', 'manual_only')} ({sched.get('next_run_label', 'paused')})",
        f"🛠️ Palermo R&D Proposals: {len(active_props)} active (last audit: {rd.get('last_verdict') or 'none'})",
        "",
        "📺 Recent Shorts:",
    ]
    for v in videos[:6]:
        lines.append(f"  • {v['name']} ({v.get('size_mb', '?')} MB)")
    if not videos:
        lines.append("  (No rendered videos yet)")

    try:
        from relay_bridge import get_latest_france_stats_summary

        fr_stats = get_latest_france_stats_summary()
        if fr_stats:
            lines.append("")
            lines.append("🇫🇷 " + fr_stats)
    except Exception:
        pass

    summary_text = "\n".join(lines)

    # Generate crisp PDF report via reportlab (if installed)
    pdf_path: Path | None = None
    try:
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas as rl_canvas

        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        pdf_path = LOGS_DIR / f"executive-report-{datetime.now().strftime('%Y-%m-%d-%H%M')}.pdf"
        c = rl_canvas.Canvas(str(pdf_path), pagesize=letter)
        w_pg, h_pg = letter
        c.setFillColorRGB(0.06, 0.09, 0.16)
        c.rect(0, h_pg - 82, w_pg, 82, fill=1, stroke=0)
        c.setFillColorRGB(0.95, 0.97, 1.0)
        c.setFont("Helvetica-Bold", 18)
        c.drawString(42, h_pg - 42, "La Casa del Contenido — Executive Studio Report")
        c.setFont("Helvetica", 10)
        c.setFillColorRGB(0.4, 0.85, 0.95)
        c.drawString(42, h_pg - 62, f"Generated {now_str}  |  Automated Multi-Agent Shorts Company")

        y = h_pg - 115
        c.setFillColorRGB(0.1, 0.12, 0.18)
        for raw_ln in lines[2:]:
            clean_ln = re.sub(r"[^\x20-\x7E]", "", raw_ln.replace("•", "-")).strip()
            if not clean_ln:
                y -= 10
                continue
            is_hdr = clean_ln.endswith(":") and not clean_ln.startswith("-")
            c.setFont("Helvetica-Bold" if is_hdr else "Helvetica", 11 if is_hdr else 10.5)
            c.drawString(44, y, clean_ln[:95])
            y -= 18
            if y < 60:
                c.showPage()
                y = h_pg - 60
        c.save()
    except Exception:
        pdf_path = None

    try:
        from voice_studio import build_spoken_executive_briefing

        spoken_script = build_spoken_executive_briefing(snap, rd)
    except Exception:
        spoken_script = summary_text

    return summary_text, pdf_path, spoken_script


def _send_kokoro_voice_note(
    tg: TelegramAPI,
    chat_id: int,
    spoken_text: str,
    *,
    caption: str = "",
    voice: str | None = None,
    thread_id: int | None = None,
) -> bool:
    """Synthesize British Male Kokoro `.ogg` locally and send via Telegram `sendVoice`."""
    try:
        from voice_studio import load_voice_prefs, synthesize_ogg

        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        ogg_path = LOGS_DIR / f"voice-briefing-{datetime.now().strftime('%Y-%m-%d-%H%M%S')}.ogg"
        chosen = voice or load_voice_prefs()["voice"]
        synthesize_ogg(spoken_text, ogg_path, voice=chosen)
        cap = caption or f"🎙️ British Male Executive Briefing ({chosen} • Kokoro Local)"
        return tg.send_voice(chat_id, ogg_path, caption=cap, thread_id=thread_id)
    except Exception as exc:
        tg.send_message(chat_id, f"⚠️ Local Kokoro voice note skipped: {str(exc)[:200]}", thread_id=thread_id)
        return False


def _voice_picker_card() -> tuple[str, dict[str, Any]]:
    from voice_studio import BRITISH_MALE_VOICES, load_voice_prefs

    cur = load_voice_prefs()["voice"]
    lines = [
        "🎙️ LOCAL KOKORO VOICE STUDIO (BRITISH MALE)",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"Active Voice: {cur}",
        "",
    ]
    for vid, desc in BRITISH_MALE_VOICES.items():
        mark = "✅" if vid == cur else "•"
        lines.append(f"{mark} {vid} — {desc}")
    lines.append("\nTap any button below to switch & hear a live British voice sample:")
    kb = {
        "inline_keyboard": [
            [
                {"text": "🇬🇧 George (Chief of Staff)", "callback_data": "setvoice:bm_george"},
                {"text": "🇬🇧 Daniel (News Anchor)", "callback_data": "setvoice:bm_daniel"},
            ],
            [
                {"text": "🇬🇧 Lewis (Strategist)", "callback_data": "setvoice:bm_lewis"},
                {"text": "🇬🇧 Fable (Storyteller)", "callback_data": "setvoice:bm_fable"},
            ],
        ]
    }
    return "\n".join(lines), kb


_VOICE_CHAT_LOCK = threading.Lock()


def _build_live_hq_context(hq: HQClient) -> dict[str, Any]:
    ctx: dict[str, Any] = {"hq_online": False}
    try:
        snap = hq.get("/api/snapshot", timeout=10)
        sched = snap.get("scheduler") or {}
        cfg = sched.get("config") or {}
        videos = snap.get("videos") or []
        ctx = {
            "hq_online": True,
            "studio_name": snap.get("studio_name"),
            "pipeline_running": bool(snap.get("pipeline_running")),
            "rendered_shorts_count": len(videos),
            "latest_shorts": [v.get("name") for v in videos[:4]],
            "used_clips_count": snap.get("used_clips_count", 0),
            "scheduler_mode": cfg.get("mode", "manual_only"),
            "next_run_label": sched.get("next_run_label"),
            "agents": [
                {"name": a.get("name"), "status": a.get("status"), "msg": str(a.get("message") or "")[:70]}
                for a in (snap.get("agents") or [])
            ],
        }
        try:
            rd = hq.get("/api/rd/proposals", timeout=8).get("store") or {}
            active_p = [
                {"title": p.get("title"), "status": p.get("status")}
                for p in (rd.get("proposals") or [])
                if p.get("status") not in ("discarded", "rolled_back")
            ]
            ctx["palermo_active_proposals"] = active_p
        except Exception:
            pass
    except Exception:
        pass
    return ctx


def _execute_boss_voice_action(
    tg: TelegramAPI,
    hq: HQClient,
    chat_id: int,
    thread_id: int | None,
    action: dict[str, Any],
) -> None:
    atype = str(action.get("type") or "").strip().lower()
    if atype == "report":
        try:
            summary_txt, pdf_path, _ = _generate_executive_report(hq)
            tg.send_message(chat_id, summary_txt, thread_id=thread_id)
            if pdf_path and pdf_path.exists():
                tg.send_document(chat_id, pdf_path, caption="📄 Executive Studio PDF Report", thread_id=thread_id)
        except Exception as exc:
            tg.send_message(chat_id, f"⚠️ Report action failed: {str(exc)[:180]}", thread_id=thread_id)
    elif atype == "hq_status":
        try:
            snap = hq.get("/api/snapshot")
            running = "🟢 RUNNING" if snap.get("pipeline_running") else "⚪ IDLE"
            lines = [f"🏢 HQ Status: {running}", f"🎞️ Used clips: {snap.get('used_clips_count', 0)}"]
            for a in snap.get("agents", []):
                lines.append(f"• {a['name']}: [{a['status']}] {a.get('message', '')[:60]}")
            tg.send_message(chat_id, "\n".join(lines), thread_id=thread_id)
        except Exception as exc:
            tg.send_message(chat_id, f"⚠️ HQ status failed: {str(exc)[:180]}", thread_id=thread_id)
    elif atype == "rd_audit":
        focus = action.get("focus")
        try:
            code, res = hq.post("/api/rd/audit", {"focus": focus or None}, timeout=140)
            if code == 200 and res.get("ok"):
                lines = [f"🛠️ Palermo Harness² Verdict: {res.get('verdict', 'KEEP_BASE')}", res.get("summary") or ""]
                for p in res.get("added") or []:
                    lines.append(f"• {p['title']} [{p['impact']}/{p['effort']}]")
                tg.send_message(chat_id, "\n".join(lines), thread_id=thread_id)
            else:
                tg.send_message(chat_id, f"⚠️ R&D audit failed: {res.get('error', 'error')}", thread_id=thread_id)
        except Exception as exc:
            tg.send_message(chat_id, f"⚠️ R&D audit error: {str(exc)[:180]}", thread_id=thread_id)
    elif atype == "auto_semi":
        idea = action.get("direction") or None
        ch_slug = get_draft(chat_id, thread_id)["channel"]
        try:
            snap = hq.get("/api/snapshot")
            vids = snap.get("videos") or []
            prev_vid = vids[0]["name"] if vids else None
            code, res = hq.post(
                "/api/ceo/run",
                {
                    "channel": ch_slug,
                    "direction": idea,
                    "dry_run": False,
                    "skip_publish": True,
                    "use_flow": False,
                    "live": False,  # HARD SAFETY LOCK: voice action NEVER auto-publishes live!
                    "with_meeting": True,
                },
            )
            if code == 200 and res.get("ok"):
                tg.send_message(
                    chat_id,
                    f"🚀 Launched AUTOMATIC Semi Production for {_channel_display(ch_slug)}{f' ({idea})' if idea else ''}! Preview + 1-tap approval buttons will arrive when done.",
                    thread_id=thread_id,
                )
                threading.Thread(
                    target=_watch_and_deliver,
                    args=(tg, hq, chat_id, idea or "Auto Short", prev_vid),
                    kwargs={"channel": ch_slug, "skip_publish": True, "thread_id": thread_id},
                    daemon=True,
                ).start()
            else:
                tg.send_message(chat_id, f"⚠️ Could not start Auto Semi: {res.get('error', 'busy')}", thread_id=thread_id)
        except Exception as exc:
            tg.send_message(chat_id, f"⚠️ Auto Semi error: {str(exc)[:180]}", thread_id=thread_id)


def _run_boss_voice_conversation(
    tg: TelegramAPI,
    hq: HQClient,
    chat_id: int,
    thread_id: int | None,
    *,
    user_text: str | None = None,
    voice_file_id: str | None = None,
) -> None:
    """Full 2-way local voice loop: Whisper STT (optional) -> Main Studio Agent -> Kokoro British Male Voice Note."""
    with _VOICE_CHAT_LOCK:
        temp_in: Path | None = None
        try:
            if voice_file_id:
                tg.send_chat_action(chat_id, "typing", thread_id=thread_id)
                temp_in = tg.download_file(voice_file_id, TG_UPLOADS_DIR, prefix="voice_in")
                if not temp_in:
                    tg.send_message(chat_id, "❌ Could not download your voice note from Telegram.", thread_id=thread_id)
                    return
                from voice_studio import transcribe_audio

                stt = transcribe_audio(temp_in)
                user_text = str(stt.get("text") or "").strip()
                if not user_text:
                    tg.send_message(chat_id, "🤷 I couldn't hear clear speech in that voice note — try speaking a bit closer to the mic!", thread_id=thread_id)
                    return

            if not user_text:
                return

            tg.send_chat_action(chat_id, "record_voice", thread_id=thread_id)
            from vision_brain import boss_voice_turn

            turn = boss_voice_turn(user_text, _build_live_hq_context(hq))
            spoken = turn["spoken_reply"]
            text_note = turn.get("text_note")
            action = turn.get("action")

            msg_parts = []
            if voice_file_id:
                msg_parts.append(f'🎤 You: "{user_text}"')
            msg_parts.append(f"🎩 Main Agent:\n{spoken}")
            if text_note:
                msg_parts.append(f"\n📌 Note:\n{text_note}")
            tg.send_message(chat_id, "\n".join(msg_parts), thread_id=thread_id)

            tg.send_chat_action(chat_id, "record_voice", thread_id=thread_id)
            _send_kokoro_voice_note(
                tg,
                chat_id,
                spoken,
                caption="🎙️ Main Agent (Kokoro British Voice)",
                thread_id=thread_id,
            )

            if action:
                _execute_boss_voice_action(tg, hq, chat_id, thread_id, action)
        except Exception as exc:
            tg.send_message(chat_id, f"❌ Voice chat error: {str(exc)[:240]}", thread_id=thread_id)
        finally:
            if temp_in and temp_in.exists():
                try:
                    temp_in.unlink(missing_ok=True)
                except Exception:
                    pass


def _stage_approved_drafts(tg: TelegramAPI, chat_id: int, thread_id: int | None, approval: dict[str, Any]) -> None:
    """Run Helsinki (`publisher_agent.py`) strictly in Safe Draft Mode for an owner-approved Short!"""
    mp4_path = Path(str(approval.get("output_mp4") or ""))
    manifest_path = Path(str(approval.get("manifest_path") or "")) if approval.get("manifest_path") else None
    channel = str(approval.get("channel") or get_default_channel_slug())
    title = str(approval.get("title") or mp4_path.stem)
    job_id = str(approval.get("job_id") or f"tg-pub-{int(time.time())}")

    if not mp4_path.exists():
        tg.send_message(chat_id, f"❌ Could not find rendered video on disk: `{mp4_path.name}`", thread_id=thread_id)
        return

    tg.send_message(
        chat_id,
        f"📤 Approved! Helsinki is staging SAFE DRAFTS across YouTube, TikTok, Instagram & Facebook for:\n🏷️ {title}\n(Draft mode ONLY — never auto-published live!)",
        thread_id=thread_id,
    )

    ticket_dir = STATE_DIR / "handoffs" / job_id
    ticket_dir.mkdir(parents=True, exist_ok=True)
    ticket_path = ticket_dir / "telegram_approved_publish.json"
    out_path = ticket_dir / "telegram_approved_publish_result.json"

    cfg = load_studio_config()
    ch_cfg = next((c for c in cfg.get("channels", []) if c["slug"] == channel), cfg["channels"][0])
    hashtags = ch_cfg.get("publishing", {}).get("hashtags") or ["#shorts", "#viral"]
    caption = f"{title} — Which moment deserved #1? Drop your rank below! {' '.join(hashtags[:6])}"

    ticket = {
        "job_id": job_id,
        "channel": channel,
        "title": title,
        "video_path": str(mp4_path),
        "manifest_path": str(manifest_path) if manifest_path and manifest_path.exists() else None,
        "caption": caption,
        "hashtags": hashtags,
        "live": False,  # HARD SAFETY LOCK: Telegram 1-tap approval stages SAFE DRAFTS only!
        "dry_run": False,
    }
    _atomic_write_json(ticket_path, ticket)

    try:
        proc = subprocess.run(
            [sys.executable, str(AGENTS_DIR / "publisher_agent.py"), "--ticket", str(ticket_path), "--out", str(out_path)],
            capture_output=True,
            text=True,
            timeout=360,
        )
        res: dict[str, Any] = {}
        if out_path.exists():
            res = _read_json(out_path, {})
        plats = res.get("platforms") or {}
        if plats:
            rows = [f"• {p.upper()}: {info.get('status', '?')} ({info.get('detail') or info.get('error') or 'ok'})" for p, info in plats.items()]
            tg.send_message(chat_id, "✅ Helsinki Draft Staging Complete:\n" + "\n".join(rows), thread_id=thread_id)
        elif proc.returncode == 0:
            tg.send_message(chat_id, f"✅ Helsinki finished staging Safe Drafts for '{title}'!", thread_id=thread_id)
        else:
            err = (proc.stderr or proc.stdout or f"exit {proc.returncode}")[-280:]
            tg.send_message(chat_id, f"⚠️ Helsinki reported an issue:\n{err}", thread_id=thread_id)
    except Exception as exc:
        tg.send_message(chat_id, f"❌ Publisher error: {str(exc)[:220]}", thread_id=thread_id)


def _watch_and_deliver(
    tg: TelegramAPI,
    hq: HQClient,
    chat_id: int,
    label: str,
    prev_video_name: str | None,
    *,
    channel: str,
    skip_publish: bool,
    thread_id: int | None = None,
) -> None:
    """Wait for HQ pipeline to finish, then send the finished `.mp4` with 1-tap Approve/Reject buttons!"""
    deadline = time.time() + 900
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
                    tg.send_message(
                        chat_id,
                        f"✅ Finished: {title}\nStatus: {status}\nUploading preview video to your phone...",
                        thread_id=thread_id,
                    )
                    approve_kb = None
                    if skip_publish:
                        aid = save_pending_approval(
                            {
                                "job_id": latest_job.get("job_id") or f"job-{int(time.time())}",
                                "channel": channel,
                                "title": title,
                                "output_mp4": str(mp4_path),
                                "manifest_path": latest_job.get("manifest_path"),
                            }
                        )
                        approve_kb = {
                            "inline_keyboard": [
                                [
                                    {"text": "✅ Approve & Stage Drafts", "callback_data": f"approve:{aid}"},
                                    {"text": "❌ Reject / Skip", "callback_data": f"reject:{aid}"},
                                ]
                            ]
                        }
                    cap = f"🎬 {title} ({round(mp4_path.stat().st_size / 1048576, 1)} MB)" + (
                        "\nTap ✅ Approve below to stage Safe Drafts on YT / TT / IG / FB!" if skip_publish else ""
                    )
                    sent = tg.send_video(chat_id, mp4_path, caption=cap, thread_id=thread_id, reply_markup=approve_kb)
                    if not sent:
                        tg.send_message(
                            chat_id,
                            f"⚠️ Video rendered at `{mp4_path.name}` (watch in HQ SHORTS tab — file may exceed Telegram's 50MB limit).",
                            reply_markup=approve_kb,
                            thread_id=thread_id,
                        )
                else:
                    errs = [f"{a['name']}: {a['message']}" for a in snap.get("agents", []) if a.get("status") in ("error", "blocked")]
                    err_txt = ("\n" + "\n".join(errs)) if errs else ""
                    tg.send_message(chat_id, f"⚠️ Job finished without a new MP4 (status={status}).{err_txt}", thread_id=thread_id)
                return
        except Exception:
            pass
        time.sleep(6)
    tg.send_message(chat_id, "⏱️ Still rendering after 15 minutes — check the 3D HQ dashboard.", thread_id=thread_id)


def _launch_manual_from_draft(
    tg: TelegramAPI,
    hq: HQClient,
    chat_id: int,
    draft: dict[str, Any],
    skip_publish: bool,
    thread_id: int | None = None,
) -> None:
    has_hook = bool(draft.get("hook_source"))
    needed = 4 if has_hook else 5
    clips = draft.get("clip_urls") or []
    if not draft.get("title", "").strip():
        tg.send_message(chat_id, "❌ Set a title first! Example:\n/title Ranking Funniest Orange Cat Moments", thread_id=thread_id)
        return
    if len(clips) < needed:
        tg.send_message(chat_id, f"❌ Need {needed} clip links ({len(clips)}/{needed} saved). Share {needed - len(clips)} more link(s)!", thread_id=thread_id)
        return

    prev_vid = None
    try:
        snap = hq.get("/api/snapshot")
        vids = snap.get("videos") or []
        prev_vid = vids[0]["name"] if vids else None
    except Exception:
        tg.send_message(chat_id, "❌ Local 3D HQ server (127.0.0.1:8787) is offline! Start your PC HQ server first.", thread_id=thread_id)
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
        tg.send_message(chat_id, f"❌ HQ refused job ({code}): {res.get('error', 'unknown error')}", thread_id=thread_id)
        return

    mode_str = "SEMI PRODUCTION (preview + 1-tap approve)" if skip_publish else "FULL PRODUCTION (render + 4-platform drafts)"
    tg.send_message(
        chat_id,
        f"🚀 Launched {mode_str}!\n📺 {_channel_display(draft['channel'])}\n🏷️ {draft['title']}\n\nRio is downloading your exact links -> Denver will Vision-edit & render -> I'll send the finished video right here!",
        thread_id=thread_id,
    )
    reset_draft(chat_id, thread_id)
    threading.Thread(
        target=_watch_and_deliver,
        args=(tg, hq, chat_id, draft["title"], prev_vid),
        kwargs={"channel": draft["channel"], "skip_publish": skip_publish, "thread_id": thread_id},
        daemon=True,
    ).start()


# ---------------------------------------------------------------------------
# Command & Update Router (Supports DM + Multi-Department Forum Topics!)
# ---------------------------------------------------------------------------

def _parse_cmd(text: str) -> tuple[str, str]:
    """Extract normalized `/cmd` (stripping optional `@botname` suffix in groups) and remaining args."""
    if not text.startswith("/"):
        return "", text
    parts = text.split(None, 1)
    cmd_raw = parts[0].lower().split("@", 1)[0]
    arg = parts[1].strip() if len(parts) > 1 else ""
    return cmd_raw, arg


def handle_message(
    tg: TelegramAPI,
    hq: HQClient,
    msg: dict[str, Any],
    allowed_users: set[int],
    allowed_chats: set[int],
) -> None:
    chat_obj = msg.get("chat") or {}
    chat_id = chat_obj.get("id")
    user_id = (msg.get("from") or {}).get("id")
    thread_id = msg.get("message_thread_id")
    if chat_id is None:
        return
    text = (msg.get("text") or msg.get("caption") or "").strip()
    cmd, arg = _parse_cmd(text)

    if cmd in ("/myid", "/id"):
        tid_line = f"\n• topic_thread_id: {thread_id}" if thread_id else ""
        tg.send_message(
            chat_id,
            f"🆔 Your Telegram IDs (never share publicly):\n• user_id: {user_id}\n• chat_id: {chat_id}{tid_line}",
            thread_id=thread_id,
        )
        return

    if not is_authorized(user_id, chat_id, allowed_users, allowed_chats):
        return  # Silent drop for unauthorized users!

    locked_ch = _topic_channel_for(chat_id, thread_id)
    in_boss_voice = _is_boss_voice_topic(chat_id, thread_id)

    # Handle 2-Way Telegram Voice Notes (Whisper local STT -> Main Agent -> Kokoro British Male Voice Reply!)
    voice_obj = msg.get("voice") or msg.get("audio")
    if voice_obj and voice_obj.get("file_id"):
        threading.Thread(
            target=_run_boss_voice_conversation,
            args=(tg, hq, chat_id, thread_id),
            kwargs={"voice_file_id": voice_obj["file_id"]},
            daemon=True,
        ).start()
        return

    # Handle direct video file sent from phone (AI hook MP4 or clip MP4)
    video_obj = msg.get("video") or (msg.get("document") if str((msg.get("document") or {}).get("mime_type", "")).startswith("video/") else None)
    if video_obj and video_obj.get("file_id"):
        is_hook_vid = "hook" in text.lower()
        tg.send_message(chat_id, "⬇️ Downloading your video from Telegram...", thread_id=thread_id)
        saved = tg.download_file(video_obj["file_id"], TG_UPLOADS_DIR, prefix="hook" if is_hook_vid else "clip")
        if not saved:
            tg.send_message(chat_id, "❌ Could not download that video (check Telegram's 20MB bot download limit, or send a URL instead).", thread_id=thread_id)
            return
        d = get_draft(chat_id, thread_id)
        if is_hook_vid:
            d = update_draft(chat_id, {"hook_source": str(saved)}, thread_id)
            tg.send_message(chat_id, "🪝 Saved video as AI/Custom Hook! Now share 4 clip links + /title.", thread_id=thread_id)
        else:
            clips = list(d.get("clip_urls") or [])
            clips.append(str(saved))
            d = update_draft(chat_id, {"clip_urls": clips}, thread_id)
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, card, reply_markup=kb, thread_id=thread_id)
        return

    if not text:
        return

    if cmd in ("/start", "/help"):
        d = get_draft(chat_id, thread_id)
        _, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, build_user_catalog_text(), reply_markup=kb, thread_id=thread_id)
        return

    if cmd == "/setup_topics":
        if not chat_obj.get("is_forum"):
            tg.send_message(
                chat_id,
                "⚠️ Enable 'Topics' in this group's Edit settings first (and make me Admin with Manage Topics), then run /setup_topics again!",
                thread_id=thread_id,
            )
            return
        res = setup_hq_forum_topics(tg, chat_id)
        names = ", ".join(res.get("created") or []) or "all department topics already exist"
        tg.send_message(chat_id, f"✅ HQ Forum Topics organized!\nCreated: {names}", thread_id=thread_id)
        return

    if cmd in ("/new", "/clear"):
        d = reset_draft(chat_id, thread_id)
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, "🆕 Fresh manual draft ready!\n\n" + card, reply_markup=kb, thread_id=thread_id)
        return

    if cmd == "/status":
        card, kb = _draft_card(get_draft(chat_id, thread_id), locked_channel=bool(locked_ch))
        tg.send_message(chat_id, card, reply_markup=kb, thread_id=thread_id)
        return

    if cmd == "/hq":
        try:
            snap = hq.get("/api/snapshot")
            running = "🟢 RUNNING" if snap.get("pipeline_running") else "⚪ IDLE"
            lines = [f"🏢 HQ Status: {running}", f"🎞️ Used clips: {snap.get('used_clips_count', 0)}"]
            for a in snap.get("agents", []):
                lines.append(f"• {a['name']}: [{a['status']}] {a.get('message', '')[:60]}")
            tg.send_message(chat_id, "\n".join(lines), thread_id=thread_id)
        except Exception as exc:
            tg.send_message(chat_id, f"❌ HQ offline: {exc}", thread_id=thread_id)
        return

    if cmd == "/rd":
        tg.send_message(chat_id, "🛠️ Palermo is running a Harness² evidence-only R&D audit...", thread_id=thread_id)
        def _do_rd() -> None:
            try:
                code, res = hq.post("/api/rd/audit", {"focus": arg or None}, timeout=140)
                if code != 200 or not res.get("ok"):
                    tg.send_message(chat_id, f"❌ R&D audit failed: {res.get('error', 'error')}", thread_id=thread_id)
                    return
                verdict = res.get("verdict", "KEEP_BASE")
                added = res.get("added") or []
                hdr = "✅ Palermo checked the studio — everything looks healthy!" if verdict == "KEEP_BASE" else f"💡 Palermo found {len(added)} improvement(s):"
                lines = [hdr, res.get("summary") or ""]
                for p in added:
                    prob = p.get("plain_problem") or p.get("evidence") or ""
                    fix = p.get("plain_fix") or p.get("why_it_fits_owner") or ""
                    lines.append(f"\n• {p['title']}\n  Problem: {prob[:160]}\n  Fix: {fix[:160]}")
                if added:
                    lines.append("\nOpen 3D HQ → R&D tab to click BUILD FIX.")
                tg.send_message(chat_id, "\n".join(lines), thread_id=thread_id)
            except Exception as exc:
                tg.send_message(chat_id, f"❌ R&D error: {str(exc)[:200]}", thread_id=thread_id)
        threading.Thread(target=_do_rd, daemon=True).start()
        return

    if cmd == "/report":
        try:
            summary_txt, pdf_path, spoken_script = _generate_executive_report(hq)
            tg.send_message(chat_id, summary_txt, thread_id=thread_id)
            if pdf_path and pdf_path.exists():
                tg.send_document(chat_id, pdf_path, caption="📄 Executive Studio PDF Report", thread_id=thread_id)
            threading.Thread(
                target=_send_kokoro_voice_note,
                args=(tg, chat_id, spoken_script),
                kwargs={"thread_id": thread_id},
                daemon=True,
            ).start()
        except Exception as exc:
            tg.send_message(chat_id, f"❌ Report error: {exc}", thread_id=thread_id)
        return

    if cmd == "/voice":
        try:
            from voice_studio import BRITISH_MALE_VOICES, save_voice_prefs

            choice = arg.lower().strip()
            aliases = {"george": "bm_george", "daniel": "bm_daniel", "lewis": "bm_lewis", "fable": "bm_fable"}
            choice = aliases.get(choice, choice)
            if choice:
                if choice not in BRITISH_MALE_VOICES:
                    tg.send_message(
                        chat_id,
                        f"Available British Male voices: {', '.join(BRITISH_MALE_VOICES.keys())} (or just tap /voice)",
                        thread_id=thread_id,
                    )
                    return
                save_voice_prefs(choice)
                tg.send_message(chat_id, f"🎙️ Switched report voice to {choice}! Recording a quick sample...", thread_id=thread_id)
                sample = f"Good day, Boss. This is {choice.replace('bm_', '').title()}, reporting live from La Casa del Contenido. Ready to brief you whenever you need."
                threading.Thread(
                    target=_send_kokoro_voice_note,
                    args=(tg, chat_id, sample),
                    kwargs={"voice": choice, "caption": f"🇬🇧 Voice Sample: {choice}", "thread_id": thread_id},
                    daemon=True,
                ).start()
                return
            card, kb = _voice_picker_card()
            tg.send_message(chat_id, card, reply_markup=kb, thread_id=thread_id)
        except Exception as exc:
            tg.send_message(chat_id, f"❌ Voice studio error: {exc}", thread_id=thread_id)
        return

    if cmd == "/talk":
        if not arg:
            tg.send_message(
                chat_id,
                "🎙️ Hold the Telegram 🎤 mic button and talk to me directly, or send:\n/talk How is the studio looking today?",
                thread_id=thread_id,
            )
            return
        threading.Thread(
            target=_run_boss_voice_conversation,
            args=(tg, hq, chat_id, thread_id),
            kwargs={"user_text": arg},
            daemon=True,
        ).start()
        return

    if cmd == "/reset_chat":
        try:
            from vision_brain import reset_boss_voice_session

            reset_boss_voice_session()
            tg.send_message(chat_id, "🧹 Main Agent voice chat memory cleared! Start fresh anytime by voice or text.", thread_id=thread_id)
        except Exception as exc:
            tg.send_message(chat_id, f"❌ Reset error: {exc}", thread_id=thread_id)
        return

    if cmd == "/title":
        if not arg:
            tg.send_message(chat_id, "Usage: /title Ranking Funniest Orange Cat Moments", thread_id=thread_id)
            return
        d = update_draft(chat_id, {"title": arg}, thread_id)
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, f"✅ Title set!\n\n{card}", reply_markup=kb, thread_id=thread_id)
        return

    if cmd == "/hook":
        if arg.lower() in ("clear", "none", "off", "-"):
            d = update_draft(chat_id, {"hook_source": None}, thread_id)
            card, kb = _draft_card(d, locked_channel=bool(locked_ch))
            tg.send_message(chat_id, "🧹 Hook cleared (back to 5 clip links).\n\n" + card, reply_markup=kb, thread_id=thread_id)
            return
        urls = URL_RE.findall(arg)
        hook_val = urls[0] if urls else arg
        if not hook_val:
            tg.send_message(chat_id, "Usage: /hook <url or .mp4 path> (or send a video with caption 'hook', or /hook clear)", thread_id=thread_id)
            return
        d = update_draft(chat_id, {"hook_source": hook_val}, thread_id)
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, f"🪝 Hook saved!\n\n{card}", reply_markup=kb, thread_id=thread_id)
        return

    if cmd == "/style":
        d = update_draft(chat_id, {"style_notes": arg}, thread_id)
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, f"🎨 Style notes saved!\n\n{card}", reply_markup=kb, thread_id=thread_id)
        return

    if cmd == "/color":
        c = arg.lower()
        hex_c = COLOR_MAP.get(c, c if re.fullmatch(r"#[0-9a-f]{6}", c) else None)
        if not hex_c:
            tg.send_message(chat_id, f"Available colors: {', '.join(COLOR_MAP.keys())} (or #RRGGBB)", thread_id=thread_id)
            return
        d = update_draft(chat_id, {"topic_color": hex_c}, thread_id)
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, f"🎨 Topic color set to {hex_c}!\n\n{card}", reply_markup=kb, thread_id=thread_id)
        return

    if cmd == "/bait":
        val = arg.lower() not in ("off", "false", "no", "0")
        d = update_draft(chat_id, {"engagement_bait": val}, thread_id)
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, f"🔢 Engagement-bait numbering: {'ON' if val else 'OFF'}\n\n{card}", reply_markup=kb, thread_id=thread_id)
        return

    if cmd == "/channel":
        if locked_ch:
            tg.send_message(chat_id, f"🔒 This department topic is dedicated to {_channel_display(locked_ch)}!", thread_id=thread_id)
            return
        slug = arg.lower()
        cfg = load_studio_config()
        valid = [c["slug"] for c in cfg.get("channels", [])]
        if slug not in valid:
            tg.send_message(chat_id, f"Available channels: {', '.join(valid)}", thread_id=thread_id)
            return
        d = update_draft(chat_id, {"channel": slug}, thread_id)
        card, kb = _draft_card(d, locked_channel=False)
        tg.send_message(chat_id, f"📺 Channel switched to {_channel_display(slug)}!\n\n{card}", reply_markup=kb, thread_id=thread_id)
        return

    if cmd == "/manual":
        parsed = parse_manual_block(text, channel_override=locked_ch)
        skip_pub = parsed.get("mode", "semi") != "full"
        _launch_manual_from_draft(tg, hq, chat_id, parsed, skip_publish=skip_pub, thread_id=thread_id)
        return

    if cmd == "/auto":
        idea = arg or None
        ch_slug = get_draft(chat_id, thread_id)["channel"]
        prev_vid = None
        try:
            snap = hq.get("/api/snapshot")
            vids = snap.get("videos") or []
            prev_vid = vids[0]["name"] if vids else None
        except Exception:
            tg.send_message(chat_id, "❌ Local 3D HQ server (127.0.0.1:8787) is offline!", thread_id=thread_id)
            return
        code, res = hq.post(
            "/api/ceo/run",
            {
                "channel": ch_slug,
                "direction": idea,
                "dry_run": False,
                "skip_publish": True,
                "use_flow": False,
                "live": False,
                "with_meeting": True,
            },
        )
        if code != 200 or not res.get("ok"):
            tg.send_message(chat_id, f"❌ HQ refused auto job: {res.get('error')}", thread_id=thread_id)
            return
        tg.send_message(
            chat_id,
            f"🤖 Launched AUTOMATIC Semi Production (with Strategy Meeting) for {_channel_display(ch_slug)}{f' on: {idea}' if idea else ''}!\nI'll send the rendered Short right here with 1-tap Approve/Reject buttons when Denver finishes.",
            thread_id=thread_id,
        )
        threading.Thread(
            target=_watch_and_deliver,
            args=(tg, hq, chat_id, idea or "Auto Short", prev_vid),
            kwargs={"channel": ch_slug, "skip_publish": True, "thread_id": thread_id},
            daemon=True,
        ).start()
        return

    # Auto-collect any shared TikTok/Instagram URLs straight into this topic's isolated draft!
    found_urls = URL_RE.findall(text)
    if found_urls:
        d = get_draft(chat_id, thread_id)
        clips = list(d.get("clip_urls") or [])
        added = 0
        for u in found_urls:
            if u not in clips:
                clips.append(u)
                added += 1
        d = update_draft(chat_id, {"clip_urls": clips}, thread_id)
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, f"✅ Added {added} clip link(s)!\n\n{card}", reply_markup=kb, thread_id=thread_id)
        return

    # In `🎙️ Boss Voice Line` OR private DM, any normal non-URL text talks straight to the Main Agent with a British voice reply!
    if (in_boss_voice or chat_obj.get("type") == "private") and not text.startswith("/"):
        threading.Thread(
            target=_run_boss_voice_conversation,
            args=(tg, hq, chat_id, thread_id),
            kwargs={"user_text": text},
            daemon=True,
        ).start()
        return

    if text.startswith("/"):
        tg.send_message(chat_id, "Unknown command — tap /help for the full Studio User Catalog!", thread_id=thread_id)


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
    thread_id = msg.get("message_thread_id")
    data = str(cb.get("data") or "")

    if chat_id is None or not is_authorized(user_id, chat_id, allowed_users, allowed_chats):
        tg.answer_callback(cb_id, "Unauthorized")
        return

    locked_ch = _topic_channel_for(chat_id, thread_id)

    if data.startswith("approve:"):
        aid = data.split(":", 1)[1]
        rec = get_approval(aid)
        if not rec:
            tg.answer_callback(cb_id, "Approval expired")
            return
        if rec.get("status") != "pending":
            tg.answer_callback(cb_id, f"Already {rec.get('status')}")
            return
        update_approval(aid, {"status": "approved"})
        tg.answer_callback(cb_id, "Approved! Staging Safe Drafts...")
        threading.Thread(target=_stage_approved_drafts, args=(tg, chat_id, thread_id, rec), daemon=True).start()
        return

    if data.startswith("reject:"):
        aid = data.split(":", 1)[1]
        rec = get_approval(aid)
        if rec and rec.get("status") == "pending":
            update_approval(aid, {"status": "rejected"})
            tg.answer_callback(cb_id, "Skipped — 0 uploads")
            tg.send_message(chat_id, f"❌ Skipped '{rec.get('title')}' — nothing uploaded.", thread_id=thread_id)
        else:
            tg.answer_callback(cb_id, "Already handled")
        return

    if data == "run:semi":
        tg.answer_callback(cb_id, "Launching Semi Production...")
        _launch_manual_from_draft(tg, hq, chat_id, get_draft(chat_id, thread_id), skip_publish=True, thread_id=thread_id)
    elif data == "run:full":
        tg.answer_callback(cb_id, "Launching Full Draft Production...")
        _launch_manual_from_draft(tg, hq, chat_id, get_draft(chat_id, thread_id), skip_publish=False, thread_id=thread_id)
    elif data == "draft:clear":
        tg.answer_callback(cb_id, "Draft cleared")
        card, kb = _draft_card(reset_draft(chat_id, thread_id), locked_channel=bool(locked_ch))
        tg.send_message(chat_id, "🗑️ Draft cleared.\n\n" + card, reply_markup=kb, thread_id=thread_id)
    elif data == "draft:undo":
        d = get_draft(chat_id, thread_id)
        clips = list(d.get("clip_urls") or [])
        if clips:
            clips.pop()
            d = update_draft(chat_id, {"clip_urls": clips}, thread_id)
            tg.answer_callback(cb_id, "Removed last clip")
        else:
            tg.answer_callback(cb_id, "No clips to undo")
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, card, reply_markup=kb, thread_id=thread_id)
    elif data == "pick:channel":
        tg.answer_callback(cb_id)
        cfg = load_studio_config()
        rows = [
            [{"text": f"📺 {c['display_name']} ({c['handle']})", "callback_data": f"setch:{c['slug']}"}]
            for c in cfg.get("channels", [])
        ]
        tg.send_message(chat_id, "Choose channel:", reply_markup={"inline_keyboard": rows}, thread_id=thread_id)
    elif data.startswith("setch:"):
        slug = data.split(":", 1)[1]
        d = update_draft(chat_id, {"channel": slug}, thread_id)
        tg.answer_callback(cb_id, f"Channel: {slug}")
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, card, reply_markup=kb, thread_id=thread_id)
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
        tg.send_message(chat_id, "Choose title topic color:", reply_markup=kb, thread_id=thread_id)
    elif data.startswith("setcol:"):
        cname = data.split(":", 1)[1]
        d = update_draft(chat_id, {"topic_color": COLOR_MAP.get(cname, "#00E5FF")}, thread_id)
        tg.answer_callback(cb_id, f"Color: {cname}")
        card, kb = _draft_card(d, locked_channel=bool(locked_ch))
        tg.send_message(chat_id, card, reply_markup=kb, thread_id=thread_id)
    elif data.startswith("setvoice:"):
        vname = data.split(":", 1)[1]
        try:
            from voice_studio import save_voice_prefs

            save_voice_prefs(vname)
            tg.answer_callback(cb_id, f"Voice set to {vname}! Generating sample...")
            sample = f"Good day, Boss. This is {vname.replace('bm_', '').title()}, reporting live from La Casa del Contenido. Your British executive briefing voice is now active."
            threading.Thread(
                target=_send_kokoro_voice_note,
                args=(tg, chat_id, sample),
                kwargs={"voice": vname, "caption": f"🇬🇧 Active Report Voice: {vname}", "thread_id": thread_id},
                daemon=True,
            ).start()
        except Exception as exc:
            tg.answer_callback(cb_id, f"Error: {str(exc)[:100]}")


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
    tg.set_my_commands(BOT_COMMANDS)
    try:
        tm = load_topics_map()
        hq_cid = tm.get("hq_chat_id")
        if hq_cid:
            sync_res = setup_hq_forum_topics(tg, int(hq_cid))
            if sync_res.get("created"):
                print(
                    f"[telegram-bot] Auto-provisioned new HQ topics: {sync_res['created']}",
                    flush=True,
                )
    except Exception as exc:
        print(f"[telegram-bot] Startup topic sync skipped: {mask_secrets(str(exc), token)}", flush=True)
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
