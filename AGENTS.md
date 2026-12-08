# AGENTS.md — La Casa del Contenido (Multi-Agent Shorts Studio)

Welcome! This repo is designed so **any AI agent** (Antigravity, Claude Code, OpenAI Codex, Cursor, Windsurf) can install and update the entire multi-agent Shorts studio cleanly on a Windows 11 PC.

## Setup & Update Runbook
Always read **[AGENT_SETUP.md](AGENT_SETUP.md)** first:
- **New PC Setup:** Follow **Part A** in `AGENT_SETUP.md`.
- **Pulling Updates Later:** Follow **Part B** in `AGENT_SETUP.md` (`stop-hq.ps1` -> `git pull --ff-only origin main` -> `init_studio.py --update` -> rebuild -> `start-hq.ps1`).

## Non-Negotiable Rules
1. **Read-Only Upstream:** Never run `git push` back to the upstream template repository (unless you are the repo owner intentionally publishing a release).
2. **Zero Secrets in Git:** Never commit `studio/.env`, `studio/config/channels.json`, `profiles/`, `studio/state/`, `studio/output/`, `studio/downloads/`, or `open-*-login.bat`.
3. **Strict Role Isolation:** Keep each specialist agent scoped to its role (Berlin = Strategy, Rio = TikTok/IG Scout, Denver = Remotion Editor, Helsinki = Publisher, Nairobi = External Flow AI, Palermo = Harness² Systems Engineer + on-demand `skills.sh`/GitHub research in isolated Git worktrees).
4. **Human Login Gate:** Never bypass logins, CAPTCHAs, or 2FA; users sign into their own Chrome profile via `open-<slug>-login.bat`.
5. **AI Backend Auto-Detection:** `studio/agents/vision_brain.py` supports `STUDIO_AGENT_BACKEND=auto|agy|claude|codex|gemini_api` (`auto` checks `agy` -> `claude` -> `codex` -> `GEMINI_API_KEY`).
6. **Private Direct Agent Chats (`studio/state/private_chats/`):** NEVER read, inspect, summarize, or interfere with any file in `studio/state/private_chats/`. Direct owner-to-agent chats belong strictly to that individual agent's isolated session.
