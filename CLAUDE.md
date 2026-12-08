# CLAUDE.md — La Casa del Contenido (Multi-Agent Shorts Studio)

This repository is a portable multi-agent short-form video studio (`La Casa del Contenido`) with a live 3D Pixel-Art HQ (`http://127.0.0.1:8787`), Remotion 9:16 renderer, multimodal Vision scouting/editing, daily scheduler, and Telegram phone controller.

## First-Time Setup or Updating?
Read and follow **[AGENT_SETUP.md](AGENT_SETUP.md)**:
- **Part A** for fresh installation on this PC
- **Part B** for safely pulling upstream updates (`git pull --ff-only origin main`) without touching local user data

## Key Architecture Paths
- `studio/agents/vision_brain.py` — Multi-agent AI backend adapter (`auto` -> `agy` | `claude` | `codex` | `gemini_api`). When Claude Code CLI (`claude`) is installed, specialist agents run via `claude -p --output-format json --add-dir <vault> --allowedTools Read --resume <session_id>`.
- `studio/agents/ceo_orchestrator.py` — Orchestrator (`The Professor`), delegates strictly to Berlin (`advisor_agent.py`), Rio (`scraper_agent.py`), Denver (`editor_agent.py`), Helsinki (`publisher_agent.py`), Nairobi (`flow_agent.py`), and Palermo (`dev_engineer_agent.py` — Harness² R&D & on-demand ecosystem lookup).
- `studio/hq-server/server.py` + `studio/hq-web/` — FastAPI + Three.js/React/Vite 3D HQ (`127.0.0.1:8787`).
- `studio/remotion-engine/` — Remotion 1080×1920 Ranking Shorts engine.
- `studio/scripts/init_studio.py` — Idempotent bootstrap, health check (`--check`), and post-pull refresh (`--update`).

## Strict Security & Git Rules
- **NEVER `git push`** back to the upstream template repository unless you are the repository owner.
- **NEVER commit** `studio/.env`, `studio/config/channels.json`, `profiles/`, `studio/state/`, `studio/output/`, or `studio/downloads/`.
- **NEVER bypass logins, CAPTCHAs, or 2FA** — always let the human user log into Chrome via `open-<slug>-login.bat`.
- **NEVER spend paid API/Flow credits** during setup or testing unless explicitly authorized.
- **NEVER read or interfere with `studio/state/private_chats/`** — direct 1-on-1 owner-to-agent chats belong strictly to that individual agent's isolated session.
