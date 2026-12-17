#!/usr/bin/env python3
"""
Publisher Agent (`publisher_agent.py`) — Channel Office Worker (Strict Single-Responsibility).

ONLY uploads a QC-verified 1080x1920 Ranking Short across the channel's 4 social platforms:
  - YouTube Shorts  (`https://studio.youtube.com/`)
  - TikTok          (`https://www.tiktok.com/tiktokstudio/upload`)
  - Instagram Reels (`https://www.instagram.com/`)
  - Facebook Reels  (`https://www.facebook.com/reels/create`)

NEVER scrapes clips, NEVER opens Google Flow, and NEVER renders videos in Remotion.
Detects both Human Gates (CAPTCHAs/2FA/login -> pause & alert user) and Rate/Quota Limits
(HTTP 429 / upload limit -> EXIT_QUOTA_PAUSED so the company pauses until refill).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from browser_helper import (
    HumanGateRequired,
    check_human_gate,
    connect_channel_browser,
    find_or_open_tab,
    keep_channel_browser_open,
)
from bus import EXIT_QUOTA_PAUSED, QuotaLimitReached, StudioBus, detect_quota_error, get_channel_config, get_department_agent_id
from social_api import has_api_connection, upload_youtube_video


def build_caption(title: str, hashtags: list[str]) -> str:
    tags = " ".join(hashtags)
    return f"{title} 😂🐾\n\nWhich rank made you laugh the hardest? Comment below! 👇\n\n{tags}".strip()


def _check_upload_quota(page: Any, platform: str) -> None:
    try:
        snippet = page.evaluate("() => (document.body ? document.body.innerText.slice(0, 2500) : '')")
    except Exception:
        return
    if detect_quota_error(snippet):
        raise QuotaLimitReached(platform, f"{platform} daily upload/rate limit detected")


def publish_youtube(browser: Any, video_path: Path, title: str, description: str, draft_mode: bool = True) -> dict[str, Any]:
    pg = find_or_open_tab(browser, "studio.youtube.com", "https://studio.youtube.com/")
    pg.wait_for_load_state("domcontentloaded", timeout=15000)
    pg.wait_for_timeout(1200)
    check_human_gate(pg, "youtube")
    _check_upload_quota(pg, "youtube")

    # Dismiss any open previous upload dialog first
    close_prev = pg.locator("ytcp-uploads-dialog #close-button, ytcp-uploads-still-processing-dialog #close-button").first
    if close_prev.count() > 0:
        try:
            if close_prev.is_visible(timeout=500):
                close_prev.click()
                pg.wait_for_timeout(400)
        except Exception:
            pass

    for sel in ("#create-icon", "ytcp-button#create-icon", "button[aria-label='Create']", "#upload-icon"):
        loc = pg.locator(sel).first
        if loc.count() > 0:
            loc.click()
            pg.wait_for_timeout(500)
            break

    up_item = pg.locator("tp-yt-paper-item:has-text('Upload videos'), #text-item-0").first
    if up_item.count() > 0:
        up_item.click()
        pg.wait_for_timeout(700)

    file_input = pg.locator("input[type='file']").first
    file_input.wait_for(state="attached", timeout=15000)
    file_input.set_input_files(str(video_path))

    title_box = pg.locator("#textbox[aria-label*='title' i], ytcp-social-suggestions-textbox#title-textarea #textbox").first
    title_box.wait_for(state="visible", timeout=22000)
    _check_upload_quota(pg, "youtube")
    title_box.click()
    pg.keyboard.press("Control+A")
    pg.keyboard.press("Backspace")
    pg.keyboard.insert_text(f"{title} #shorts")

    desc_box = pg.locator("ytcp-social-suggestions-textbox#description-textarea #textbox").first
    if desc_box.count() > 0:
        desc_box.click()
        pg.keyboard.press("Control+A")
        pg.keyboard.press("Backspace")
        pg.keyboard.insert_text(description)

    not_kids = pg.locator("tp-yt-paper-radio-button[name='VIDEO_MADE_FOR_KIDS_NOT_MFK']").first
    if not_kids.count() > 0:
        not_kids.click()
        pg.wait_for_timeout(250)

    for _ in range(3):
        nxt = pg.locator("#next-button").first
        if nxt.count() > 0:
            nxt.click()
            pg.wait_for_timeout(550)

    vis_name = "PRIVATE" if draft_mode else "PUBLIC"
    vis_btn = pg.locator(f"tp-yt-paper-radio-button[name='{vis_name}']").first
    if vis_btn.count() > 0:
        vis_btn.click()
        pg.wait_for_timeout(350)

    link_el = pg.locator("a.ytcp-video-info[href*='youtu.be'], a[href*='youtube.com/shorts/']").first
    post_url = link_el.get_attribute("href") if link_el.count() > 0 else pg.url

    done_btn = pg.locator("#done-button").first
    done_btn.wait_for(state="visible", timeout=15000)
    # Wait briefly until upload allows saving
    for _ in range(15):
        if done_btn.get_attribute("disabled") is None and done_btn.get_attribute("aria-disabled") != "true":
            break
        pg.wait_for_timeout(500)
    done_btn.click()
    pg.wait_for_timeout(2200)

    # Close "Video saved" modal and switch directly to the SHORTS tab so user immediately sees their Short!
    close_after = pg.locator("ytcp-video-share-dialog #close-button, ytcp-uploads-still-processing-dialog #close-button").first
    if close_after.count() > 0:
        try:
            if close_after.is_visible(timeout=1500):
                close_after.click()
                pg.wait_for_timeout(400)
        except Exception:
            pass
    shorts_tab = pg.locator("#video-list-shorts-tab, tp-yt-paper-tab:has-text('Shorts')").first
    if shorts_tab.count() > 0:
        try:
            shorts_tab.click()
            pg.wait_for_timeout(600)
        except Exception:
            pass

    return {"ok": True, "platform": "youtube", "mode": "private_draft" if draft_mode else "public", "post_url": post_url}


def _dismiss_tiktok_modals(page: Any) -> None:
    """Dismiss harmless first-time TikTok Studio info modals & guided Joyride tour tooltips."""
    for _ in range(5):
        clicked = False
        # 1. Guided Joyride walkthrough tooltips ("Got it", "Last", "Skip", "Next")
        for sel in (
            "[role='alertdialog'] button:has-text('Got it')",
            "[role='alertdialog'] button:has-text('Skip')",
            "[role='alertdialog'] button[data-test-id='button-primary']",
            "[id*='joyride'] button:has-text('Got it')",
            "[data-floating-ui-portal] button:has-text('Turn on')",
            "[data-floating-ui-portal] button:has-text('Got it')",
            "[data-floating-ui-portal] button:has-text('Cancel')",
            ".TUXModal button:has-text('Turn on')",
            ".TUXModal button:has-text('Cancel')",
        ):
            btn = page.locator(sel).first
            try:
                if btn.count() > 0 and btn.is_visible(timeout=500):
                    btn.click()
                    page.wait_for_timeout(700)
                    clicked = True
                    break
            except Exception:
                continue
        if not clicked:
            has_overlay = (
                page.locator(".TUXModal-overlay, .react-joyride__overlay").count() > 0
            )
            if has_overlay:
                page.keyboard.press("Escape")
                page.wait_for_timeout(500)
            break


def _dismiss_facebook_modals(page: Any) -> None:
    """Dismiss harmless first-time Facebook Reels onboarding dialogs ('Review audience' / 'Update settings')."""
    for _ in range(4):
        dismissed = False
        dialogs = page.locator("div[role='dialog']")
        cnt = dialogs.count()
        for idx in range(cnt):
            dlg = dialogs.nth(idx)
            try:
                if not dlg.is_visible(timeout=300):
                    continue
                txt = (dlg.inner_text() or "").lower()
                if any(
                    k in txt
                    for k in (
                        "review audience",
                        "update settings",
                        "who can see your future posts",
                        "all video posts are now reels",
                        "default audience",
                    )
                ):
                    for label in ("Continue", "Save", "OK", "Got it", "Done"):
                        btn = dlg.locator(
                            f"div[role='button']:has-text('{label}'), button:has-text('{label}')"
                        ).first
                        if btn.count() > 0 and btn.is_visible(timeout=300):
                            btn.click()
                            page.wait_for_timeout(1000)
                            dismissed = True
                            break
                if dismissed:
                    break
            except Exception:
                continue
        if not dismissed:
            break


def publish_tiktok(browser: Any, video_path: Path, caption: str, draft_mode: bool = True) -> dict[str, Any]:
    pg = find_or_open_tab(browser, "tiktok.com/tiktokstudio/upload", "https://www.tiktok.com/tiktokstudio/upload")
    if "/tiktokstudio/upload" not in (pg.url or ""):
        pg.goto("https://www.tiktok.com/tiktokstudio/upload", wait_until="domcontentloaded", timeout=25000)
    pg.wait_for_timeout(1500)
    check_human_gate(pg, "tiktok")
    _check_upload_quota(pg, "tiktok")
    _dismiss_tiktok_modals(pg)

    cap_box = pg.locator("[contenteditable='true'], div.public-DraftEditor-content").first
    if cap_box.count() == 0:
        file_input = pg.locator("input[type='file']").first
        file_input.wait_for(state="attached", timeout=15000)
        file_input.set_input_files(str(video_path))
        cap_box.wait_for(state="visible", timeout=25000)
    check_human_gate(pg, "tiktok")
    _check_upload_quota(pg, "tiktok")
    _dismiss_tiktok_modals(pg)

    cap_box = pg.locator("[contenteditable='true'], div.public-DraftEditor-content").first
    if cap_box.count() > 0:
        cap_box.click()
        pg.keyboard.press("Control+A")
        pg.keyboard.press("Backspace")
        pg.keyboard.insert_text(caption)
        pg.wait_for_timeout(500)

    if draft_mode:
        draft_btn = pg.locator("button:has-text('Save draft'), button:has-text('Draft')").first
        if draft_btn.count() > 0:
            draft_btn.click()
            pg.wait_for_timeout(1800)
            return {"ok": True, "platform": "tiktok", "mode": "saved_draft", "post_url": pg.url}
        return {"ok": True, "platform": "tiktok", "mode": "staged_in_tab", "post_url": pg.url}

    pg.locator("button:has-text('Post')").last.click()
    pg.wait_for_timeout(3000)
    return {"ok": True, "platform": "tiktok", "mode": "public", "post_url": pg.url}


def _dismiss_instagram_reels_modal(page: Any) -> None:
    """Dismiss late-appearing 'Video posts are now shared as reels' OK modal if visible."""
    ok_btn = page.locator("button:has-text('OK')").first
    try:
        if ok_btn.count() > 0 and ok_btn.is_visible(timeout=1500):
            ok_btn.click()
            page.wait_for_timeout(500)
    except Exception:
        pass


def publish_instagram(browser: Any, video_path: Path, caption: str, draft_mode: bool = True) -> dict[str, Any]:
    pg = find_or_open_tab(browser, "instagram.com", "https://www.instagram.com/")
    pg.wait_for_load_state("domcontentloaded", timeout=15000)
    pg.wait_for_timeout(1200)
    check_human_gate(pg, "instagram")
    _check_upload_quota(pg, "instagram")

    pg.locator("svg[aria-label='New post'], a:has-text('Create'), span:has-text('Create')").first.click()
    pg.wait_for_timeout(800)
    post_sub = pg.locator("a:has-text('Post'), span:has-text('Post')").first
    if post_sub.count() > 0 and pg.locator("input[type='file']").count() == 0:
        post_sub.click()
        pg.wait_for_timeout(700)

    file_input = pg.locator("input[type='file']").first
    file_input.wait_for(state="attached", timeout=15000)
    file_input.set_input_files(str(video_path))
    pg.wait_for_timeout(2500)

    # Dismiss "Video posts are now shared as reels" info modal
    _dismiss_instagram_reels_modal(pg)

    # CRITICAL: Switch crop to ORIGINAL / 9:16 so Instagram does NOT crop our 1080x1920 Short to 1:1 square!
    crop_btn = pg.locator("button:has(svg[aria-label='Select crop']), svg[aria-label='Select crop']").first
    if crop_btn.count() > 0:
        try:
            crop_btn.click()
            pg.wait_for_timeout(450)
            orig_opt = pg.locator("span:has-text('Original'), button:has-text('Original'), span:has-text('9:16')").first
            if orig_opt.count() > 0:
                orig_opt.click()
                pg.wait_for_timeout(450)
        except Exception:
            pass

    for _ in range(2):
        _dismiss_instagram_reels_modal(pg)
        nxt = pg.locator("div[role='button']:has-text('Next'), button:has-text('Next')").first
        try:
            nxt.wait_for(state="visible", timeout=8000)
            nxt.click()
            pg.wait_for_timeout(1200)
        except Exception:
            break

    cap_box = pg.locator(
        "div[aria-label*='Write a caption' i], "
        "textarea[aria-label*='Write a caption' i], "
        "div[role='dialog'] div[role='textbox'][contenteditable='true']"
    ).first
    cap_box.wait_for(state="visible", timeout=12000)
    cap_box.click()
    pg.keyboard.insert_text(caption)
    pg.wait_for_timeout(600)

    if draft_mode:
        # Instagram Web has no "Save Draft" for Reels; leave the 9:16 captioned modal cleanly open for 1-click Share!
        return {"ok": True, "platform": "instagram", "mode": "staged_ready_to_share_9x16", "post_url": pg.url}

    pg.locator("div[role='button']:has-text('Share'), button:has-text('Share')").first.click()
    pg.wait_for_timeout(4500)
    return {"ok": True, "platform": "instagram", "mode": "public", "post_url": pg.url}


def publish_facebook(browser: Any, video_path: Path, caption: str, draft_mode: bool = True) -> dict[str, Any]:
    pg = None
    for existing in browser.contexts[0].pages:
        if "facebook.com" in (existing.url or ""):
            try:
                if existing.locator("div[aria-label*='Describe your reel' i]").count() > 0:
                    pg = existing
                    pg.bring_to_front()
                    break
            except Exception:
                continue
    if pg is None:
        pg = find_or_open_tab(browser, "facebook.com/reels/create", "https://www.facebook.com/reels/create")
        if "/reels/create" not in (pg.url or "") and pg.locator("div[aria-label*='Describe your reel' i]").count() == 0:
            pg.goto("https://www.facebook.com/reels/create", wait_until="domcontentloaded", timeout=25000)
    pg.wait_for_timeout(1800)
    check_human_gate(pg, "facebook")
    _check_upload_quota(pg, "facebook")
    _dismiss_facebook_modals(pg)

    cap_box = pg.locator("div[aria-label*='Describe your reel' i]").first
    if cap_box.count() == 0:
        file_input = pg.locator("input[type='file']").first
        file_input.wait_for(state="attached", timeout=15000)
        file_input.set_input_files(str(video_path))
        pg.wait_for_timeout(3200)

        for _ in range(2):
            _dismiss_facebook_modals(pg)
            nxt = pg.locator("div[role='button']:has-text('Next'), button:has-text('Next')").first
            if nxt.count() > 0:
                nxt.click()
                pg.wait_for_timeout(1000)

    _dismiss_facebook_modals(pg)
    cap_box = pg.locator("div[aria-label*='Describe your reel' i]").first
    cap_box.wait_for(state="visible", timeout=12000)
    cap_box.click(timeout=8000)
    pg.keyboard.press("Control+A")
    pg.keyboard.press("Backspace")
    pg.keyboard.insert_text(caption)
    pg.wait_for_timeout(600)

    if draft_mode:
        # Click Save draft if Facebook offers one; otherwise keep captioned composer open for 1-click Publish!
        save_draft = pg.locator("div[role='button']:has-text('Save draft'), button:has-text('Save draft')").first
        if save_draft.count() > 0:
            try:
                if save_draft.is_visible(timeout=800):
                    save_draft.click()
                    pg.wait_for_timeout(1500)
                    return {"ok": True, "platform": "facebook", "mode": "saved_draft", "post_url": pg.url}
            except Exception:
                pass
        return {"ok": True, "platform": "facebook", "mode": "staged_ready_to_publish", "post_url": pg.url}

    pg.locator("div[role='button']:has-text('Publish'), div[role='button']:has-text('Post'), button:has-text('Publish')").first.click()
    pg.wait_for_timeout(4500)
    return {"ok": True, "platform": "facebook", "mode": "public", "post_url": pg.url}


def run_publisher(
    channel_slug: str,
    job_id: str,
    video_path: Path,
    title: str,
    *,
    caption_override: str | None = None,
    hashtags_override: list[str] | None = None,
    platforms: list[str] | None = None,
    draft_mode: bool | None = None,
    privacy: str | None = None,
    publish_at: str | None = None,
    api_only: bool = False,
    dry_run: bool = False,
    expected_sha256: str | None = None,
) -> tuple[int, dict[str, Any]]:
    ch = get_channel_config(channel_slug)
    bus = StudioBus()
    agent_id = get_department_agent_id("publisher")

    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found for publishing: {video_path}")

    # Hard QC -> Publish Integrity Lock: verify rendered MP4 SHA-256 matches Denver's QC hash!
    if expected_sha256 and not dry_run:
        h = hashlib.sha256()
        with video_path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        actual = h.hexdigest()
        if actual.lower() != str(expected_sha256).lower():
            msg = f"Integrity lock blocked publish: {video_path.name} hash changed after SYC QC!"
            bus.emit(agent_id, ch["channel_id"], "publisher", "upload_tower", "error", msg)
            return 1, {"ok": False, "error": msg, "expected_sha256": expected_sha256, "actual_sha256": actual}

    pub_cfg = ch["publishing"]
    targets = [str(p).strip().lower() for p in (platforms or pub_cfg.get("platforms", ["youtube", "tiktok", "instagram", "facebook"])) if str(p).strip()]
    is_draft = pub_cfg.get("draft_mode", True) if draft_mode is None else draft_mode
    resolved_privacy = (privacy or ("private" if is_draft else "public")).strip().lower()
    hashtags = hashtags_override or pub_cfg.get("hashtags", ["#shorts", "#viral"])
    caption = caption_override or build_caption(title, hashtags)

    # Pre-publish LUKE-IG Quality Gate: humanize prose & enforce Instagram's 5-hashtag cap
    try:
        from strategy_tools import run_ig_quality_gate

        ig_qa = run_ig_quality_gate(
            title,
            caption,
            hashtags,
            channel_id=str(ch.get("channel_id") or "hq"),
            job_id=job_id,
            handoff_to_pj=True,
        )
        title = ig_qa.get("cleaned_title") or title
        if "instagram" in targets:
            caption = ig_qa.get("ig_caption") or caption
            hashtags = ig_qa.get("ig_hashtags") or hashtags[:5]
        else:
            caption = ig_qa.get("cleaned_caption") or caption
            hashtags = ig_qa.get("all_hashtags") or hashtags[:8]
    except Exception:
        pass

    if dry_run:
        bus.emit(
            agent_id,
            ch["channel_id"],
            "publisher",
            "upload_tower",
            "done",
            f"Dry-run verified: ready to publish {video_path.name} to {', '.join(targets)} (draft={is_draft})",
            progress=1.0,
        )
        return 0, {
            "ok": True,
            "dry_run": True,
            "job_id": job_id,
            "video": str(video_path),
            "title": title,
            "caption": caption,
            "platforms": targets,
            "draft_mode": is_draft,
        }

    results: list[dict[str, Any]] = []
    api_targets = [p for p in targets if has_api_connection(ch["slug"], p)]
    browser_targets = [p for p in targets if p not in api_targets]
    total_steps = max(1, len(targets))
    done_steps = 0

    # PHASE 1: Zero-Chrome Direct Python API Uploads (dispatched to sub-agent PJ-API!)
    for plat in api_targets:
        base_prog = done_steps / total_steps
        bus.emit(
            agent_id,
            ch["channel_id"],
            "publisher",
            "upload_tower",
            "working",
            f"Dispatched PJ-API to upload {plat.upper()} (0 Chrome)...",
            progress=base_prog,
        )
        bus.emit(
            "pub-api-worker",
            ch["channel_id"],
            "sub_pub",
            "pub_sub_1",
            "working",
            f"Streaming MP4 to {plat.upper()} API (0 Chrome)...",
            progress=max(0.15, base_prog),
        )
        try:
            if plat == "youtube":
                def _yt_prog(frac: float, msg: str) -> None:
                    bus.emit(
                        agent_id,
                        ch["channel_id"],
                        "publisher",
                        "upload_tower",
                        "working",
                        msg,
                        progress=min(0.99, (done_steps + frac) / total_steps),
                    )

                r = upload_youtube_video(
                    ch["slug"],
                    video_path,
                    title,
                    caption,
                    hashtags=hashtags,
                    privacy=resolved_privacy,
                    publish_at=publish_at,
                    progress_cb=_yt_prog,
                )
            else:
                r = {"ok": False, "platform": plat, "error": f"Direct API uploader for '{plat}' not enabled yet."}

            bus.record_upload(
                job_id,
                ch["channel_id"],
                plat,
                "ok" if r.get("ok") else "error",
                r.get("mode", "api"),
                post_url=r.get("post_url"),
                error=r.get("error"),
            )
            results.append(r)
        except QuotaLimitReached as exc:
            bus.record_upload(job_id, ch["channel_id"], plat, "paused_quota", "paused", error=str(exc))
            bus.emit(agent_id, ch["channel_id"], "publisher", "upload_tower", "paused_quota", str(exc))
            return EXIT_QUOTA_PAUSED, {"ok": False, "paused_quota": True, "platform": plat, "error": str(exc), "results": results}
        except Exception as exc:
            if detect_quota_error(str(exc)):
                bus.emit(agent_id, ch["channel_id"], "publisher", "upload_tower", "paused_quota", str(exc))
                return EXIT_QUOTA_PAUSED, {"ok": False, "paused_quota": True, "platform": plat, "error": str(exc), "results": results}
            bus.record_upload(job_id, ch["channel_id"], plat, "error", "api_failed", error=str(exc))
            results.append({"ok": False, "platform": plat, "backend": "api", "error": str(exc)})
        done_steps += 1

    # PHASE 2: Automatic Chrome Fallback ONLY for platforms not yet connected via API
    if browser_targets and api_only:
        for plat in browser_targets:
            msg = f"{plat.upper()} API is not connected yet for {ch['display_name']} (connect it in PUB tab, or disable API-only mode)."
            bus.record_upload(job_id, ch["channel_id"], plat, "error", "api_not_connected", error=msg)
            results.append({"ok": False, "platform": plat, "error": msg})
    elif browser_targets:
        with connect_channel_browser(ch) as browser:
            for plat in browser_targets:
                bus.emit(
                    agent_id,
                    ch["channel_id"],
                    "publisher",
                    "upload_tower",
                    "working",
                    f"Uploading to {plat.upper()} ({'draft' if is_draft else 'live'})...",
                    progress=done_steps / total_steps,
                )
                try:
                    if plat == "youtube":
                        r = publish_youtube(browser, video_path, title, caption, draft_mode=is_draft)
                    elif plat == "tiktok":
                        r = publish_tiktok(browser, video_path, caption, draft_mode=is_draft)
                    elif plat == "instagram":
                        r = publish_instagram(browser, video_path, caption, draft_mode=is_draft)
                    elif plat == "facebook":
                        r = publish_facebook(browser, video_path, caption, draft_mode=is_draft)
                    else:
                        r = {"ok": False, "platform": plat, "error": f"Unknown platform {plat}"}

                    bus.record_upload(job_id, ch["channel_id"], plat, "ok" if r.get("ok") else "error", r.get("mode", ""), post_url=r.get("post_url"), error=r.get("error"))
                    results.append(r)
                except QuotaLimitReached as exc:
                    bus.record_upload(job_id, ch["channel_id"], plat, "paused_quota", "paused", error=str(exc))
                    bus.emit(agent_id, ch["channel_id"], "publisher", "upload_tower", "paused_quota", str(exc))
                    return EXIT_QUOTA_PAUSED, {"ok": False, "paused_quota": True, "platform": plat, "error": str(exc), "results": results}
                except HumanGateRequired as exc:
                    keep_channel_browser_open(ch)
                    bus.record_upload(job_id, ch["channel_id"], plat, "needs_human", "blocked", post_url=exc.url, error=str(exc))
                    bus.emit(agent_id, ch["channel_id"], "publisher", "upload_tower", "blocked", str(exc), progress=done_steps / total_steps, needs_human=True)
                    results.append({"ok": False, "platform": plat, "needs_human": True, "error": str(exc)})
                except Exception as exc:
                    if detect_quota_error(str(exc)):
                        bus.emit(agent_id, ch["channel_id"], "publisher", "upload_tower", "paused_quota", str(exc))
                        return EXIT_QUOTA_PAUSED, {"ok": False, "paused_quota": True, "platform": plat, "error": str(exc), "results": results}
                    bus.record_upload(job_id, ch["channel_id"], plat, "error", "failed", error=str(exc))
                    results.append({"ok": False, "platform": plat, "error": str(exc)})
                done_steps += 1

    all_ok = all(r.get("ok") for r in results) and len(results) > 0
    any_human = any(r.get("needs_human") for r in results)
    api_count = sum(1 for r in results if r.get("ok") and r.get("backend"))
    suffix = f" ({api_count} via 0-Chrome API)" if api_count else ""
    if api_targets:
        bus.emit(
            "pub-api-worker",
            ch["channel_id"],
            "sub_pub",
            "pub_sub_1",
            "done" if api_count > 0 else "warning",
            f"Completed {api_count}/{len(api_targets)} Zero-Chrome API upload(s)",
            progress=1.0,
        )
    bus.emit(
        agent_id,
        ch["channel_id"],
        "publisher",
        "upload_tower",
        "done" if all_ok else ("blocked" if any_human else "warning"),
        f"Published {sum(1 for r in results if r.get('ok'))}/{len(results)} platforms{suffix}",
        progress=1.0,
        needs_human=any_human,
    )
    return (0 if all_ok else 1), {"ok": all_ok, "job_id": job_id, "draft_mode": is_draft, "results": results}


def main() -> int:
    parser = argparse.ArgumentParser(description="Isolated Channel Office Publisher Agent (YT / TikTok / IG / FB).")
    parser.add_argument("--ticket", type=Path, default=None, help="JSON Handoff Ticket from Content Creator Advisor")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not args.ticket:
        raise SystemExit("--ticket is required")
    t = json.loads(args.ticket.read_text(encoding="utf-8"))
    rc, res = run_publisher(
        t["channel"],
        t["job_id"],
        Path(t["video_path"]),
        t["title"],
        caption_override=t.get("caption"),
        hashtags_override=t.get("hashtags"),
        platforms=t.get("platforms"),
        draft_mode=bool(t.get("draft_mode", True)),
        privacy=t.get("privacy"),
        publish_at=t.get("publish_at"),
        api_only=bool(t.get("api_only", False)),
        dry_run=bool(t.get("dry_run", args.dry_run)),
        expected_sha256=t.get("expected_sha256"),
    )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
