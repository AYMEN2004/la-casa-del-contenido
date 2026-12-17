#!/usr/bin/env python3
"""
Pure-Python Stdlib Google Drive API v3 Client (`france-relay/drive_client.py`).

Shared identically by BOTH:
  - Algeria Production HQ (`studio/agents/relay_bridge.py`)
  - France Publisher & Stats Relay (`france-relay/relay_app.py`)

Features:
  - Zero third-party pip dependencies (stdlib `urllib`, `http.client`, `ssl`, `json` only!)
  - OAuth 2.0 + automatic token refresh (`drive` scope so shared folders work across accounts)
  - Auto-creates / resolves `LaCasa_France_Relay/{queue,results,stats}`
  - 8 MB resumable chunked uploads (handles 30 MB Shorts up to multi-GB Blender 3D renders!)
  - Streaming file downloads + JSON read/write + automatic cleanup after publish
"""

from __future__ import annotations

import http.client
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
DRIVE_SCOPES = (
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/userinfo.email",
)
CHUNK_SIZE = 8 * 1024 * 1024  # 8 MB (multiple of 256 KB)


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _form_post(url: str, data: dict[str, str], timeout: int = 25) -> dict[str, Any]:
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Google OAuth HTTP {exc.code}: {err}") from exc


def build_drive_auth_url(client_id: str, redirect_uri: str, state: str) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(DRIVE_SCOPES),
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent select_account",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}"


def exchange_drive_code(
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    token_path: Path,
) -> dict[str, Any]:
    res = _form_post(
        GOOGLE_TOKEN_URL,
        {
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
    )
    access_token = str(res.get("access_token") or "").strip()
    if not access_token:
        raise RuntimeError(f"Google Drive OAuth did not return access_token: {res}")

    prev: dict[str, Any] = {}
    if token_path.exists():
        try:
            prev = json.loads(token_path.read_text(encoding="utf-8"))
        except Exception:
            prev = {}

    refresh_token = str(res.get("refresh_token") or prev.get("refresh_token") or "").strip()
    email = ""
    try:
        req = urllib.request.Request(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            email = str(json.loads(resp.read().decode("utf-8", errors="replace")).get("email") or "")
    except Exception:
        pass

    stored = {
        "platform": "google_drive",
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": int(time.time()) + int(res.get("expires_in") or 3600),
        "email": email or prev.get("email", ""),
        "connected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _atomic_write_json(token_path, stored)
    return stored


class DriveClient:
    """Zero-dependency Google Drive API v3 client with automatic token refresh."""

    def __init__(self, token_path: Path, client_id: str, client_secret: str):
        self.token_path = Path(token_path)
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()

    def load_token(self) -> dict[str, Any] | None:
        if not self.token_path.exists():
            return None
        try:
            data = json.loads(self.token_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def is_connected(self) -> bool:
        tok = self.load_token()
        return bool(tok and (tok.get("refresh_token") or tok.get("access_token")))

    def get_access_token(self) -> str:
        tok = self.load_token()
        if not tok:
            raise RuntimeError("Google Drive is not connected yet. Click 'Connect Google Drive' first.")
        now = int(time.time())
        access = str(tok.get("access_token") or "").strip()
        if access and int(tok.get("expires_at") or 0) > now + 120:
            return access

        refresh = str(tok.get("refresh_token") or "").strip()
        if not refresh:
            raise RuntimeError("Google Drive token expired and no refresh_token is saved. Reconnect Google Drive.")
        if not self.client_id or not self.client_secret:
            raise RuntimeError("Missing Google Client ID / Client Secret to refresh Drive token.")

        ref = _form_post(
            GOOGLE_TOKEN_URL,
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": refresh,
                "grant_type": "refresh_token",
            },
        )
        new_access = str(ref.get("access_token") or "").strip()
        if not new_access:
            raise RuntimeError(f"Failed to refresh Google Drive token: {ref}")
        tok["access_token"] = new_access
        tok["expires_at"] = now + int(ref.get("expires_in") or 3600)
        tok["refreshed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _atomic_write_json(self.token_path, tok)
        return new_access

    def _api_json(
        self,
        method: str,
        url: str,
        *,
        body: dict[str, Any] | None = None,
        timeout: int = 30,
    ) -> dict[str, Any]:
        token = self.get_access_token()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        raw_body: bytes | None = None
        if body is not None:
            raw_body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=UTF-8"
        req = urllib.request.Request(url, data=raw_body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                txt = resp.read().decode("utf-8", errors="replace").strip()
                return json.loads(txt) if txt else {}
        except urllib.error.HTTPError as exc:
            err = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Drive API HTTP {exc.code}: {err}") from exc

    def list_files(
        self,
        parent_id: str,
        *,
        mime_type: str | None = None,
        name_equals: str | None = None,
        page_size: int = 100,
    ) -> list[dict[str, Any]]:
        parts = [f"'{parent_id}' in parents", "trashed = false"]
        if mime_type:
            parts.append(f"mimeType = '{mime_type}'")
        if name_equals:
            safe_n = name_equals.replace("'", "\\'")
            parts.append(f"name = '{safe_n}'")
        q = " and ".join(parts)
        params = urllib.parse.urlencode(
            {
                "q": q,
                "fields": "files(id,name,mimeType,size,modifiedTime)",
                "orderBy": "modifiedTime asc",
                "pageSize": str(page_size),
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
        )
        data = self._api_json("GET", f"{DRIVE_API_BASE}/files?{params}")
        return list(data.get("files") or [])

    def find_or_create_folder(self, name: str, parent_id: str | None = None) -> dict[str, Any]:
        safe_n = name.replace("'", "\\'")
        q_parts = [
            f"name = '{safe_n}'",
            "mimeType = 'application/vnd.google-apps.folder'",
            "trashed = false",
        ]
        if parent_id:
            q_parts.append(f"'{parent_id}' in parents")
        params = urllib.parse.urlencode(
            {
                "q": " and ".join(q_parts),
                "fields": "files(id,name,webViewLink)",
                "pageSize": "10",
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
        )
        found = self._api_json("GET", f"{DRIVE_API_BASE}/files?{params}").get("files") or []
        if found:
            return found[0]

        meta: dict[str, Any] = {
            "name": name,
            "mimeType": "application/vnd.google-apps.folder",
        }
        if parent_id:
            meta["parents"] = [parent_id]
        return self._api_json(
            "POST",
            f"{DRIVE_API_BASE}/files?fields=id,name,webViewLink&supportsAllDrives=true",
            body=meta,
        )

    def ensure_relay_structure(self, root_folder_id: str | None = None, root_name: str = "LaCasa_France_Relay") -> dict[str, str]:
        """Ensure root folder + `queue`, `results`, `stats` subfolders exist and return their IDs."""
        if root_folder_id and root_folder_id.strip():
            root_id = root_folder_id.strip()
            root_info = self._api_json(
                "GET",
                f"{DRIVE_API_BASE}/files/{urllib.parse.quote(root_id)}?fields=id,name,webViewLink&supportsAllDrives=true",
            )
            root_url = root_info.get("webViewLink") or f"https://drive.google.com/drive/folders/{root_id}"
        else:
            root_info = self.find_or_create_folder(root_name)
            root_id = root_info["id"]
            root_url = root_info.get("webViewLink") or f"https://drive.google.com/drive/folders/{root_id}"

        q_dir = self.find_or_create_folder("queue", parent_id=root_id)
        r_dir = self.find_or_create_folder("results", parent_id=root_id)
        s_dir = self.find_or_create_folder("stats", parent_id=root_id)
        return {
            "root_id": root_id,
            "root_url": root_url,
            "queue_id": q_dir["id"],
            "results_id": r_dir["id"],
            "stats_id": s_dir["id"],
        }

    def upload_json(self, parent_id: str, filename: str, payload: dict[str, Any], *, overwrite: bool = True) -> dict[str, Any]:
        """Upload (or update in-place) a JSON file in a Drive folder."""
        token = self.get_access_token()
        raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")

        existing_id: str | None = None
        if overwrite:
            matches = self.list_files(parent_id, name_equals=filename, page_size=5)
            if matches:
                existing_id = matches[0]["id"]

        if existing_id:
            url = f"{DRIVE_UPLOAD_BASE}/files/{urllib.parse.quote(existing_id)}?uploadType=media&fields=id,name,modifiedTime&supportsAllDrives=true"
            req = urllib.request.Request(
                url,
                data=raw,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json; charset=UTF-8",
                    "Content-Length": str(len(raw)),
                },
                method="PATCH",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))

        boundary = f"lacasa_{int(time.time() * 1000)}"
        meta = json.dumps({"name": filename, "parents": [parent_id], "mimeType": "application/json"}).encode("utf-8")
        body = (
            f"--{boundary}\r\n"
            "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        ).encode("utf-8") + meta + (
            f"\r\n--{boundary}\r\n"
            "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        ).encode("utf-8") + raw + f"\r\n--{boundary}--\r\n".encode("utf-8")

        url = f"{DRIVE_UPLOAD_BASE}/files?uploadType=multipart&fields=id,name,modifiedTime&supportsAllDrives=true"
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": f"multipart/related; boundary={boundary}",
                "Content-Length": str(len(body)),
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def upload_file_resumable(
        self,
        parent_id: str,
        local_path: Path,
        remote_name: str | None = None,
        *,
        mime_type: str = "video/mp4",
        progress_cb: Callable[[float, str], None] | None = None,
    ) -> dict[str, Any]:
        """Upload any size video (.mp4 / Blender render) cleanly in 8 MB chunks via Drive Resumable API."""
        fpath = Path(local_path)
        if not fpath.is_file():
            raise FileNotFoundError(f"File not found: {fpath}")
        token = self.get_access_token()
        total = fpath.stat().st_size
        name = remote_name or fpath.name

        meta_bytes = json.dumps({"name": name, "parents": [parent_id]}, ensure_ascii=False).encode("utf-8")
        init_url = f"{DRIVE_UPLOAD_BASE}/files?uploadType=resumable&fields=id,name,size&supportsAllDrives=true"
        init_req = urllib.request.Request(
            init_url,
            data=meta_bytes,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": mime_type,
                "X-Upload-Content-Length": str(total),
            },
            method="POST",
        )
        with urllib.request.urlopen(init_req, timeout=30) as resp:
            upload_uri = resp.headers.get("Location") or resp.headers.get("location")
        if not upload_uri:
            raise RuntimeError("Drive resumable upload init returned no Location URI.")

        parsed = urllib.parse.urlparse(upload_uri)
        path_q = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        ssl_ctx = ssl.create_default_context()

        offset = 0
        final_json: dict[str, Any] = {}
        with fpath.open("rb") as fh:
            while offset < total:
                fh.seek(offset)
                chunk = fh.read(CHUNK_SIZE)
                if not chunk:
                    break
                end_b = offset + len(chunk) - 1
                headers = {
                    "Authorization": f"Bearer {token}",
                    "Content-Type": mime_type,
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {offset}-{end_b}/{total}",
                }
                last_err: Exception | None = None
                for attempt in range(3):
                    conn = http.client.HTTPSConnection(parsed.netloc, timeout=180, context=ssl_ctx)
                    try:
                        conn.request("PUT", path_q, body=chunk, headers=headers)
                        resp = conn.getresponse()
                        raw_body = resp.read().decode("utf-8", errors="replace")
                        if resp.status in (200, 201):
                            final_json = json.loads(raw_body) if raw_body.strip() else {}
                            offset = total
                            last_err = None
                            break
                        if resp.status == 308:
                            rng = resp.getheader("Range") or ""
                            m = re.search(r"bytes=0-(\d+)", rng)
                            offset = int(m.group(1)) + 1 if m else end_b + 1
                            last_err = None
                            break
                        if resp.status in (500, 502, 503, 504) and attempt < 2:
                            time.sleep(2 * (attempt + 1))
                            continue
                        raise RuntimeError(f"Drive chunk upload HTTP {resp.status}: {raw_body[:400]}")
                    except Exception as exc:
                        last_err = exc
                        if attempt < 2:
                            time.sleep(2 * (attempt + 1))
                    finally:
                        conn.close()
                if last_err is not None:
                    raise last_err
                if progress_cb:
                    progress_cb(
                        min(0.98, offset / max(1, total)),
                        f"Syncing {name} to Drive ({round(offset / (1024 * 1024), 1)}/{round(total / (1024 * 1024), 1)} MB)...",
                    )
        return final_json

    def download_json(self, file_id: str) -> dict[str, Any]:
        token = self.get_access_token()
        url = f"{DRIVE_API_BASE}/files/{urllib.parse.quote(file_id)}?alt=media&supportsAllDrives=true"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))

    def download_file(self, file_id: str, dest_path: Path) -> Path:
        token = self.get_access_token()
        url = f"{DRIVE_API_BASE}/files/{urllib.parse.quote(file_id)}?alt=media&supportsAllDrives=true"
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f"{dest.name}.{os.getpid()}.part")
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=300) as resp, tmp.open("wb") as out_fh:
            while True:
                buf = resp.read(1024 * 1024)
                if not buf:
                    break
                out_fh.write(buf)
        os.replace(tmp, dest)
        return dest

    def delete_file(self, file_id: str) -> bool:
        token = self.get_access_token()
        url = f"{DRIVE_API_BASE}/files/{urllib.parse.quote(file_id)}?supportsAllDrives=true"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"}, method="DELETE")
        try:
            with urllib.request.urlopen(req, timeout=20):
                return True
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return True
            raise RuntimeError(f"Drive delete HTTP {exc.code}") from exc
