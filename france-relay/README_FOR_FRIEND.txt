La Casa del Contenido — France Publisher & Auto-Stats Relay (3-Step Setup)
===========================================================================

Zero coding, zero pip installs, ~15 MB RAM. All channel logins stay 100% on your PC in France!

STEP 1 — Make sure Python 3.10+ is installed
  - If you don't have Python yet, install it from https://www.python.org/downloads/
  - IMPORTANT: Tick "Add python.exe to PATH" during installation.

STEP 2 — Connect Your Accounts (2 Minutes, One Time Only!)
  1. Double-click `start-france-relay.bat`.
  2. A clean dashboard opens automatically at http://127.0.0.1:8790
  3. Click "Connect Google Drive" and sign into the Google account that has access to the shared `LaCasa_France_Relay` folder.
  4. Click "Connect YT", "Connect IG/FB", and "Connect TT" for each channel and click Allow.
     (All tokens stay saved strictly inside your local `tokens/` folder — never sent anywhere!)

STEP 3 — Turn On Silent Windows Auto-Start (Optional — Recommended!)
  - Right-click `install-autostart.ps1` -> "Run with PowerShell".
  - From now on, whenever your PC turns on, it quietly checks the Drive queue every 20 seconds,
    uploads new Shorts automatically from France, and syncs live video stats back every 3 hours!
  - You can open http://127.0.0.1:8790 anytime to check status or trigger a manual sync.
