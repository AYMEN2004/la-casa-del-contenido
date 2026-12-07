# AGENT_SETUP.md — Universal AI Agent Install & Update Runbook

> **Audience:** Any AI coding agent (**Antigravity**, **Claude Code**, **OpenAI Codex / ChatGPT**, **Cursor**, **Windsurf**) setting up or updating this studio on a user's Windows 11 PC.
>
> Follow every step in order and verify each check before reporting completion.

---

## Non-Negotiable Rules for AI Agents

1. **Read-Only Upstream — NEVER Push Back:**
   - Treat the upstream GitHub repo as **strictly read-only** (like installing a skill).
   - **NEVER** run `git push` or attempt to publish the user's changes back to the upstream repository.
2. **Zero Secrets or Personal Data in Git:**
   - **NEVER** commit `studio/.env`, `studio/config/channels.json`, `profiles/`, `studio/state/`, `studio/output/`, `studio/downloads/`, or `open-*-login.bat`. All of these are already protected by `.gitignore`.
   - **NEVER** ask the user to paste API keys or Telegram bot tokens into a public chat if they can edit `studio/.env` directly.
3. **Never Bypass Logins, CAPTCHAs, or 2FA:**
   - Always have the human user sign into YouTube, TikTok, Instagram, and Facebook themselves using the generated `open-<slug>-login.bat` Chrome profile launcher.
4. **Zero Paid Credits Spent During Setup:**
   - Do **NOT** trigger Google Flow generations or paid vidIQ queries during installation or updates.
5. **Preserve User Data on Updates:**
   - During updates (`git pull`), **NEVER** overwrite `studio/.env`, `studio/config/channels.json`, `studio/state/studio.db`, `profiles/`, or `studio/output/`.

---

## PART A — Fresh Installation Protocol (New PC)

### Step 1: Clone the Repository
Clone into a clean working directory (for example `C:\Users\<User>\Videos\shorts-studio`):
```powershell
git clone <REPO_URL> shorts-studio
cd shorts-studio
```

### Step 2: Check Prerequisites
Verify the host machine has the required system tools:
```powershell
git --version
python --version
node -v
npm -v
ffmpeg -version | Select-Object -First 1
ffprobe -version | Select-Object -First 1
```
- Require **Python 3.11+**, **Node.js 20+**, **FFmpeg/ffprobe**, and **Google Chrome**.
- If any prerequisite is missing, install it (e.g. via `winget`) or tell the user clearly before continuing.

### Step 3: Create Isolated Python Virtual Environment & Install Packages
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r studio\requirements.txt
```
*(Note: System Google Chrome is used via CDP / `channel="chrome"`, so you do NOT need to download heavy Chromium binaries with `playwright install` unless the user wants standalone Chromium.)*

### Step 4: Install Node.js Dependencies & Build the 3D HQ Frontend
```powershell
Push-Location studio\remotion-engine
npm install
Pop-Location

Push-Location studio\hq-web
npm install
npm run build
Pop-Location
```

### Step 5: Configure the User's Channel & Bootstrap Local Files
Ask the user **3 quick questions** (or use sensible defaults if they say "just use defaults"):
1. **Channel display name** (e.g., `Daily Cat Moments`)
2. **Channel handle / watermark** (e.g., `@DailyCatMoments`)
3. **Channel niche** (e.g., `Funny & Viral Cat Ranking Moments` — or Dogs, Sports Fails, Cars, Gaming, etc.)

Then run the safe bootstrap script (creates `.env`, `channels.json`, runtime directories, and `open-<slug>-login.bat` without touching any existing files):
```powershell
.\.venv\Scripts\python.exe studio\scripts\init_studio.py --slug channel1 --name "My Shorts Channel" --handle "@YourChannel" --niche "Funny & Viral Cat Ranking Moments"
```
- Optional: if the user uses Obsidian and wants agent bibles stored inside their own vault, pass `--vault "C:\Path\To\ObsidianVault"`. Otherwise, leave it omitted — the studio uses the bundled clean templates in `studio/templates/obsidian/` out of the box!
- If the user chose a non-cat niche, update `topic_presets` and `publishing.hashtags` inside their local `studio/config/channels.json` and edit `studio/templates/obsidian/studio/channels/channel-template.md` (or their custom vault's channel note) to match their niche!

### Step 6: Configure the AI Agent Backend (`studio/.env`)
Run the zero-token health check to see which AI backend was auto-detected:
```powershell
.\.venv\Scripts\python.exe studio\agents\vision_brain.py --status
```
`vision_brain.py` checks `STUDIO_AGENT_BACKEND` in `studio/.env` (default `auto`):
- **Antigravity user:** `agy` on `PATH` → automatically selected (`agy`).
- **Claude Code user:** `claude` on `PATH` → automatically selected (`claude`).
- **OpenAI Codex user:** `codex` on `PATH` → automatically selected (`codex`).
- **ChatGPT / Cursor / No-CLI user:** Have the user paste their own free/paid Google AI Studio key into `GEMINI_API_KEY=...` inside `studio/.env` (and optionally set `STUDIO_AGENT_BACKEND=gemini_api`).

Optional **Telegram Phone Controller** setup (only if the user wants phone control):
1. User creates a bot via `@BotFather` on Telegram and puts `TELEGRAM_BOT_TOKEN=...` into `studio/.env`.
2. Start HQ, user sends `/myid` to their bot to get their numeric Telegram User ID, and puts `TELEGRAM_ALLOWED_USERS=<id>` into `studio/.env`.
3. Restart HQ — the Telegram bot boots automatically!

### Step 7: Onboard Specialist Agents & Start the 3D HQ
1. Run one-time specialist onboarding (for `agy` or `claude` backends; instant no-op validation for `codex`/`gemini_api`):
```powershell
.\.venv\Scripts\python.exe studio\agents\vision_brain.py --onboard all
```
2. Launch the 3D Pixel-Art HQ server (`http://127.0.0.1:8787`):
```powershell
Start-Process powershell.exe -WindowStyle Hidden -ArgumentList "-NoProfile","-ExecutionPolicy","Bypass","-File","studio\scripts\start-hq.ps1"
```
3. Wait 3 seconds and verify BOTH the server and overall health check:
```powershell
Start-Sleep -Seconds 3
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8787/api/snapshot | Select-Object StatusCode
.\.venv\Scripts\python.exe studio\scripts\init_studio.py --check
```
Confirm `"ok": true` and `StatusCode: 200`!

### Step 8: Human Browser Login & First Semi-Production Test
Tell the user:
1. Open **`http://127.0.0.1:8787`** in Chrome (or double-click `open-3d-company-hq.bat`) to view their live 3D HQ.
2. Double-click **`open-<slug>-login.bat`** in the repo folder to open their channel's isolated Chrome profile (`port 9231`) and manually sign into their own **YouTube Studio, TikTok, Instagram, and Facebook** accounts.
3. Click **`RUN SEMI PRODUCTION`** in the 3D HQ dashboard first! That scouts, Vision-reviews, Vision-edits, and renders a full `.mp4` Short into the `SHORTS` tab **without uploading anything** so they can inspect quality before enabling uploads or Daily Automation!

---

## PART B — Safe Update Protocol (Pulling New Upstream Features)

When the user says **"Update my studio from GitHub"** (or similar), execute these exact steps:

### Step 1: Stop the Running Local HQ Server Safely
```powershell
.\studio\scripts\stop-hq.ps1
```
*(Folder-scoped — only stops processes inside this studio directory.)*

### Step 2: Check Local Git Status & Pull Read-Only From Upstream
```powershell
git status --short
```
- Because `studio/.env`, `studio/config/channels.json`, `studio/state/`, `profiles/`, `studio/output/`, and `studio/downloads/` are all `.gitignore`d, normal users will have a clean tracked working tree.
- If `git status --short` shows unexpected edits to tracked files, warn the user or run `git stash push -m "local-before-update"` before pulling so their local tweaks aren't lost.
- Pull updates read-only (never push!):
```powershell
git pull --ff-only origin main
```

### Step 3: Run Safe Post-Pull Refresh & Dependency Updates
```powershell
.\.venv\Scripts\python.exe studio\scripts\init_studio.py --update
.\.venv\Scripts\python.exe -m pip install -r studio\requirements.txt

Push-Location studio\remotion-engine
npm install
Pop-Location

Push-Location studio\hq-web
npm install
npm run build
Pop-Location
```

### Step 4: Restart HQ & Verify Everything Still Works
```powershell
Start-Process powershell.exe -WindowStyle Hidden -ArgumentList "-NoProfile","-ExecutionPolicy","Bypass","-File","studio\scripts\start-hq.ps1"
Start-Sleep -Seconds 3
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8787/api/snapshot | Select-Object StatusCode
.\.venv\Scripts\python.exe studio\scripts\init_studio.py --check
```
Report concisely what changed (`git log -n 5 --oneline`) and confirm their local `channels.json`, `.env`, `studio.db`, and rendered videos were completely untouched!

---

## PART C — Notes by AI Agent Platform

- **Antigravity (`agy`):** Works out of the box with `STUDIO_AGENT_BACKEND=auto` (detects `agy` first, full persistent `--resume` sessions).
- **Claude Code (`claude`):** Auto-reads `CLAUDE.md` -> `AGENT_SETUP.md`. `vision_brain.py` automatically invokes `claude -p --output-format json --add-dir <vault> --allowedTools Read --resume <session_id>`.
- **OpenAI Codex CLI (`codex`):** Auto-reads `AGENTS.md` -> `AGENT_SETUP.md`. `vision_brain.py` automatically invokes `codex exec --sandbox read-only -i <storyboard.jpg>`.
- **ChatGPT Desktop / Web / Cursor / Windsurf:** Follow Part A & B verbatim in PowerShell, and configure `GEMINI_API_KEY` inside `studio/.env` so `vision_brain.py` runs multimodal scouting & editing with zero extra CLI dependencies!
