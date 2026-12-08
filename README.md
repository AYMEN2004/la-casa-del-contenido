# La Casa del Contenido — Multi-Agent Shorts Studio & 3D HQ

An autonomous multi-agent short-form video production studio with a live **3D Pixel-Art Corporate HQ** (`http://127.0.0.1:8787`), **Remotion 9:16 video engine**, **multimodal Vision scouting & editing**, **Daily Automation Scheduler**, and a **secure Telegram Phone Controller**.

Works with **any AI coding agent** on Windows 11: **Antigravity (`agy`)**, **Claude Code (`claude`)**, **OpenAI Codex (`codex`)**, **Cursor**, or a plain **Gemini API key (`GEMINI_API_KEY`)**.

---

## Install in 1 Prompt (Using Any AI Agent)

Give your repo URL to **Antigravity, Claude Code, Codex, or Cursor** and paste:

> *"Clone `<YOUR_GITHUB_REPO_URL>` into a new folder on my PC, read `AGENT_SETUP.md`, and set up the whole studio for my channel."*

Your agent will install dependencies, configure your own isolated channel (`studio/config/channels.json`), detect your AI backend, build the 3D HQ, verify everything, and guide you to sign into your own social accounts locally.

## Update Later in 1 Prompt (Keeps All Your Channels, Videos & Secrets Safe!)

Whenever the repo owner releases new features or upgrades, paste this to your agent:

> *"Read the Update Protocol in `AGENT_SETUP.md` and safely pull the latest updates for my studio without touching my channels, `.env`, or videos."*

> **Read-Only Sharing Model:** This repository is distributed as a **read-only template** (just like installing a skill). Anyone with the link can `git clone` and `git pull` updates onto their own PC, while **all personal configs, tokens, Chrome profiles, videos, and local edits stay strictly on their own machine** and can never push back to the upstream GitHub repo.

---

## Meet the 7-Agent Studio Crew

| Codename | Role | Responsibility |
| :--- | :--- | :--- |
| **The Professor** | CEO & Mastermind | Single orchestrator (`ceo_orchestrator.py`), SQLite checkpoints, quota pause/resume |
| **Berlin** | Head Content Strategist | Pre-Production Strategy Meetings (`meeting_room.py`), titles, search briefs, captions & SEO |
| **Nairobi** | External AI Studio | Optional Google Flow Studio (`flow_agent.py` + `flow_mcp_server.py`) for AI hooks/images |
| **Rio** | Viral Clip Scout | Parallel TikTok & Instagram discovery (`scraper_agent.py`) + Vision anti-AI-slop review + Manual Mode |
| **Denver** | Remotion Video Editor | 12-frame timestamped Vision editing (`editor_agent.py`), Remotion 1080×1920 render & `-14 LUFS` FFmpeg QC |
| **Helsinki** | Multi-Platform Publisher | Draft-first uploads (`publisher_agent.py`) to YouTube Shorts, TikTok, Instagram Reels & Facebook Reels with SHA-256 QC lock & CAPTCHA/2FA human-in-the-loop pause |
| **Palermo** | Chief Systems Engineer (R&D) | Evidence-only Harness² R&D audits (`dev_engineer_agent.py`), isolated Git worktree prototyping, and on-demand `skills.sh` + GitHub lookup |

---

## Supported AI Agent Backends (`STUDIO_AGENT_BACKEND`)

Set `STUDIO_AGENT_BACKEND=auto` (default) in `studio/.env` and `vision_brain.py` automatically detects the best available backend on your PC:

| Backend | Requirement | Multimodal Vision | Persistent Sessions |
| :--- | :--- | :---: | :---: |
| `agy` | Google Antigravity CLI (`agy` on PATH) | Native file vision | Yes (`--resume`) |
| `claude` | Anthropic Claude Code CLI (`claude` on PATH) | Native file vision (`--allowedTools Read`) | Yes (`--resume`) |
| `codex` | OpenAI Codex CLI (`codex` on PATH) | Native image flags (`-i`) | Stateless per task |
| `gemini_api` | `GEMINI_API_KEY` in `studio/.env` (no CLI needed!) | Inline JPEG base64 via Gemini REST API | Stateless per task |

---

## Core Features

- **Live 3D Pixel-Art HQ (`http://127.0.0.1:8787`):** Watch all 7 agents walk between desks, attend War Room strategy meetings, animate Remotion monitors, and dispatch jobs in **AUTOMATIC** or **MANUAL** mode.
- **Manual Mode + Telegram Phone Bot:** Send 5 TikTok/Instagram links (or a hook + 4 links) from bed via Telegram (`studio/agents/telegram_bot.py`) — strict allowlist security, zero third-party bot libraries, and automatic `.mp4` preview delivery back to your phone.
- **Daily Automation Scheduler:** Live 3-mode switcher (`MANUAL ON-DEMAND` | `SEMI DAILY` | `SAFE DRAFTS DAILY`), same-day catch-up, emergency `STOP ALL` kill switch, and optional silent Windows logon auto-start (`studio/scripts/register-autostart.ps1`).
- **Security Locks in Code:** Localhost-only CORS (`127.0.0.1:8787`), QC→Publish SHA-256 hash lock, strict `.gitignore` for all secrets/profiles/media, and hard human-gate pauses for login/CAPTCHA/2FA.

---

## Prerequisites (Windows 11)

- **Git** (`git`)
- **Python 3.11+**
- **Node.js 20+ / 22+** (with `npm` and `npx`)
- **FFmpeg & ffprobe** on `PATH`
- **Google Chrome** (standard install)
- At least one AI backend: `agy`, `claude`, `codex`, or a `GEMINI_API_KEY`

For full step-by-step instructions (for both humans and AI agents), read **[AGENT_SETUP.md](AGENT_SETUP.md)**.
