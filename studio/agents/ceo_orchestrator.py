#!/usr/bin/env python3
"""
CEO / Master Orchestrator Agent (`ceo_orchestrator.py`) — Strict Top-Level Executive.

STRICT ROLE BOUNDARY:
  - Talks ONLY to the User (CLI/chat) and delegates ONLY to the Content Creator Advisor
    (`advisor_agent.py`) in its own isolated subprocess via a JSON Handoff Ticket.
  - NEVER imports or executes `scraper_agent`, `flow_agent`, `editor_agent`, or `publisher_agent`!
  - Handles usage/quota auto-pause ("pause the game temporarily until refill") and clean `resume`.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

from bus import (
    EXIT_QUOTA_PAUSED,
    StudioBus,
    get_all_subagent_ids,
    get_channel_config,
    get_department_agent_id,
    load_studio_config,
    write_ticket,
)

AGENTS_DIR = Path(__file__).resolve().parent


def _allowed_agent_ids() -> set[str]:
    """Keep the 3D HQ roster strictly to our 8 Department Leads (incl. CLAUDE-3D) + 10 real department sub-agents."""
    return {
        "ceo",
        "content-advisor",
        "shared-flow-agent",
        "systems-engineer",
        "claude-3d-director",
        get_department_agent_id("scraper"),
        get_department_agent_id("editor"),
        get_department_agent_id("publisher"),
    } | get_all_subagent_ids()


def append_obsidian_run_log(summary: dict[str, Any]) -> Path | None:
    try:
        vault = Path(load_studio_config()["obsidian_vault"])
        runs_dir = vault / "studio" / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        today = date.today().isoformat()
        note = runs_dir / f"{today}.md"
        if not note.exists():
            note.write_text(
                f"---\ntitle: Studio Run Log — {today}\ntype: run-log\ncreated: {today}\nupdated: {today}\ntags: [studio, runs]\n---\n\n# Studio Run Log — {today}\n",
                encoding="utf-8",
            )
        ts = datetime.now().strftime("%H:%M:%S")
        ch = summary.get("channel", "?")
        title = summary.get("title", "Untitled")
        mode = summary.get("mode", "dry-run")
        status_txt = "PAUSED (QUOTA)" if summary.get("paused_quota") else ("OK" if summary.get("ok") else "NEEDS ATTENTION")
        out_mp4 = summary.get("editor", {}).get("output_mp4", "n/a")
        entry = (
            f"\n## [{ts}] {ch} | {title} ({mode})\n"
            f"- **Status:** {status_txt}\n"
            f"- **Job ID:** `{summary.get('job_id')}`\n"
            f"- **Rendered Video:** `{out_mp4}`\n"
        )
        with note.open("a", encoding="utf-8") as fh:
            fh.write(entry)
        return note
    except Exception:
        return None


def _delegate_to_advisor(job_id: str, ticket_payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    ticket_path = write_ticket(job_id, "ceo_to_advisor", ticket_payload)
    report_path = ticket_path.parent / "advisor_report.json"
    cmd = [sys.executable, str(AGENTS_DIR / "advisor_agent.py"), "--ticket", str(ticket_path), "--out", str(report_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    report: dict[str, Any] = {}
    if report_path.exists():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    if not report and proc.stdout.strip():
        brace = proc.stdout.rfind("{")
        if brace != -1:
            try:
                report = json.loads(proc.stdout[brace:])
            except Exception:
                report = {"ok": False, "stdout": proc.stdout[-400:]}
    if not report:
        report = {"ok": False, "error": proc.stderr[-500:] or f"Advisor exited with code {proc.returncode}"}
    return proc.returncode, report


def _run_meeting_stage(
    channel_slug: str,
    *,
    agenda: str | None = None,
    use_flow: bool = False,
    has_custom_hook: bool = False,
    pace_sec: float = 2.4,
    auto_produce: bool = True,
) -> dict[str, Any] | None:
    out_file = Path(load_studio_config()["output_dir"]).parent / "state" / "meetings" / "_ceo_last_meeting.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        str(AGENTS_DIR / "meeting_room.py"),
        "--channel",
        channel_slug,
        "--pace-sec",
        str(pace_sec),
        "--out",
        str(out_file),
    ]
    if agenda and agenda.strip():
        cmd += ["--agenda", agenda.strip()]
    if use_flow:
        cmd.append("--use-flow")
    if has_custom_hook:
        cmd.append("--has-custom-hook")
    if auto_produce:
        cmd.append("--auto-produce")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode == 0 and out_file.exists():
        try:
            return json.loads(out_file.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def dispatch_channel(
    channel_slug: str,
    *,
    custom_direction: str | None = None,
    custom_hook_path: str | None = None,
    manual_spec: dict[str, Any] | None = None,
    use_flow: bool = False,
    dry_run: bool = False,
    live_publish: bool = False,
    skip_publish: bool = False,
    resume_job_id: str | None = None,
    simulate_quota_at: str | None = None,
    auto_wait_refill_sec: int = 0,
    with_meeting: bool = False,
    meeting_pace_sec: float = 3.0,
) -> tuple[int, dict[str, Any]]:
    bus = StudioBus()
    bus.prune_legacy_agents(_allowed_agent_ids())
    ch = get_channel_config(channel_slug)

    today = date.today().isoformat()
    checkpoint = None
    meeting_res: dict[str, Any] | None = None
    approved_brief: dict[str, Any] | None = None

    if resume_job_id:
        job_row = bus.get_job(resume_job_id)
        if not job_row:
            raise KeyError(f"Job ID not found for resume: {resume_job_id}")
        job_id = resume_job_id
        checkpoint = json.loads(job_row["checkpoint_json"]) if job_row.get("checkpoint_json") else {}
        bus.emit("ceo", "hq", "ceo", "ceo_desk", "working", f"Resuming paused job {job_id} via Luke...", progress=0.1)
    else:
        if with_meeting:
            meeting_res = _run_meeting_stage(
                ch["slug"],
                agenda=custom_direction,
                use_flow=use_flow,
                has_custom_hook=bool(custom_hook_path and str(custom_hook_path).strip()),
                pace_sec=meeting_pace_sec,
                auto_produce=True,
            )
            if meeting_res and meeting_res.get("approved_brief"):
                approved_brief = meeting_res["approved_brief"]
        ts_tag = datetime.now().strftime("%H%M%S")
        job_id = f"{ch['slug']}-{today}-{ts_tag}" + ("-dry" if dry_run else "")
        bus.emit("ceo", "hq", "ceo", "ceo_desk", "working", f"Delegating {ch['display_name']} creative direction to Luke...", progress=0.1)

    ticket = {
        "job_id": job_id,
        "channel": ch["slug"],
        "run_date": today,
        "custom_direction": custom_direction,
        "custom_hook_path": custom_hook_path,
        "manual_spec": manual_spec,
        "approved_brief": approved_brief,
        "use_flow": use_flow,
        "dry_run": dry_run,
        "live_publish": live_publish,
        "skip_publish": skip_publish,
        "checkpoint": checkpoint,
        "simulate_quota_at": simulate_quota_at,
    }

    rc, report = _delegate_to_advisor(job_id, ticket)

    # Optional auto-wait-for-refill loop if user enabled `--auto-wait-refill`
    while rc == EXIT_QUOTA_PAUSED and auto_wait_refill_sec > 0:
        bus.emit("ceo", "hq", "ceo", "ceo_desk", "paused_quota", f"Game paused for {auto_wait_refill_sec}s waiting for quota refill...", progress=0.5)
        time.sleep(auto_wait_refill_sec)
        job_row = bus.get_job(job_id)
        ticket["checkpoint"] = json.loads(job_row["checkpoint_json"]) if job_row and job_row.get("checkpoint_json") else {}
        ticket["simulate_quota_at"] = None
        rc, report = _delegate_to_advisor(job_id, ticket)

    mode_label = "dry-run" if dry_run else ("live" if live_publish else "draft")
    report.setdefault("channel", ch["slug"])
    report.setdefault("job_id", job_id)
    report["mode"] = mode_label

    if rc == EXIT_QUOTA_PAUSED:
        # Pause state already emitted by Advisor/bus; preserve paused status cleanly
        append_obsidian_run_log(report)
        return EXIT_QUOTA_PAUSED, report

    bus.emit(
        "ceo",
        "hq",
        "ceo",
        "ceo_desk",
        "idle" if report.get("ok") else "warning",
        f"Advisor completed '{report.get('title', job_id)}' ({mode_label})",
        progress=1.0,
    )
    if meeting_res:
        report["meeting"] = {
            "meeting_id": meeting_res.get("meeting_id"),
            "approved_title": meeting_res.get("approved_title"),
            "obsidian_minutes": meeting_res.get("obsidian_minutes"),
            "turns_count": len(meeting_res.get("turns", [])),
        }
    log_path = append_obsidian_run_log(report)
    if log_path:
        report["obsidian_run_log"] = str(log_path)
    return (0 if report.get("ok") else 1), report


def main() -> int:
    parser = argparse.ArgumentParser(description="CEO Orchestrator (delegates strictly to Content Creator Advisor).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    from bus import get_default_channel_slug
    default_ch = get_default_channel_slug()

    p_run = sub.add_parser("run", help="Dispatch daily production through the Content Creator Advisor")
    p_run.add_argument("--channel", default=default_ch)
    p_run.add_argument("--direction", default=None, help="Optional custom topic direction (leave blank for Luke's creative choice)")
    p_run.add_argument("--custom-hook", default=None, help="Optional path to a user-provided Clip #1 hook .mp4 (blank = 5 real viral clips)")
    p_run.add_argument("--manual-json", type=Path, default=None, help="Optional JSON file for Manual Mode (owner-supplied links, hook, title, style)")
    p_run.add_argument("--use-flow", action="store_true")
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--live", action="store_true")
    p_run.add_argument("--skip-publish", action="store_true")
    p_run.add_argument("--simulate-quota-at", choices=["scraper", "flow"], default=None)
    p_run.add_argument("--auto-wait-refill-sec", type=int, default=0)
    p_run.add_argument("--with-meeting", action="store_true", help="Hold a live Meeting Room crew huddle first")
    p_run.add_argument("--meeting-pace", type=float, default=3.0, help="Seconds per turn during meeting")

    p_res = sub.add_parser("resume", help="Resume a quota-paused job from its exact SQLite checkpoint")
    p_res.add_argument("--job-id", required=True)
    p_res.add_argument("--channel", default=default_ch)
    p_res.add_argument("--dry-run", action="store_true")
    p_res.add_argument("--live", action="store_true")

    sub.add_parser("status", help="Print live SQLite snapshot of the strict org chart")

    args = parser.parse_args()
    if args.cmd == "status":
        bus = StudioBus()
        bus.prune_legacy_agents(_allowed_agent_ids())
        print(json.dumps(bus.get_snapshot(), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "resume":
        rc, res = dispatch_channel(args.channel, resume_job_id=args.job_id, dry_run=args.dry_run, live_publish=args.live)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return rc

    cfg = load_studio_config()
    channels = [c["slug"] for c in cfg["channels"] if c.get("enabled")] if args.channel == "all" else [args.channel]
    results = []
    worst_rc = 0
    manual_spec = json.loads(args.manual_json.read_text(encoding="utf-8")) if args.manual_json else None
    for slug in channels:
        rc, res = dispatch_channel(
            slug,
            custom_direction=args.direction,
            custom_hook_path=args.custom_hook,
            manual_spec=manual_spec,
            use_flow=args.use_flow,
            dry_run=args.dry_run,
            live_publish=args.live,
            skip_publish=args.skip_publish,
            simulate_quota_at=args.simulate_quota_at,
            auto_wait_refill_sec=args.auto_wait_refill_sec,
            with_meeting=args.with_meeting,
            meeting_pace_sec=args.meeting_pace,
        )
        results.append(res)
        if rc != 0:
            worst_rc = rc
    out = results[0] if len(results) == 1 else {"ok": all(r.get("ok") for r in results), "channels": results}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return worst_rc


if __name__ == "__main__":
    raise SystemExit(main())
