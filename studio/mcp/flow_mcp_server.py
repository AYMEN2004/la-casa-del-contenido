#!/usr/bin/env python3
"""
Local Stdio MCP Server for the Shared External Google Flow Studio (`flow_mcp_server.py`).

Exposes clean MCP tools backed by your logged-in Google Flow subscription (no extra API billing):
  - flow_inspect                  : Read ALL live Flow settings (mode, orientation 9:16/16:9, duration sec, count x1-x4, resolution, model, credit cost)
  - flow_configure_settings       : Switch & verify Flow settings WITHOUT spending credits (0 credits)
  - flow_generate_video_omni      : Generate video(s) via Omni 1.2 Flash / Veo 3.1 with verified orientation, seconds, count, resolution, sub-mode
  - flow_generate_image_nanobanana: Generate image(s) via Nano Banana 3 with verified orientation, count, thinking level

Protocol: Standard JSON-RPC 2.0 over stdio (MCP 2024-11-05 compatible, zero external SDK deps required).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

AGENTS_DIR = Path(__file__).resolve().parent.parent / "agents"
sys.path.insert(0, str(AGENTS_DIR))

from bus import get_default_channel_slug, load_studio_config  # noqa: E402
from flow_agent import configure_flow_only, generate_in_flow, generate_video_frame_first, inspect_flow  # noqa: E402

TOOLS = [
    {
        "name": "flow_inspect",
        "description": "Inspect the shared external Google Flow studio and read ALL live settings (mode, vertical/horizontal aspect ratio, length in seconds, versions x1-x4, resolution, model, estimated credits).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_channel": {"type": "string", "description": "Optional channel slug (defaults to primary enabled channel)."},
                "project_url": {"type": "string"},
            },
        },
    },
    {
        "name": "flow_configure_settings",
        "description": "Change and verify Google Flow generation settings (vertical 9:16 vs horizontal 16:9, duration in seconds, number of versions x1-x4, resolution, sub-mode, model) WITHOUT clicking Generate (0 credits spent).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "account_channel": {"type": "string", "description": "Optional channel slug (defaults to primary enabled channel)."},
                "mode": {"type": "string", "enum": ["video", "image"], "default": "video"},
                "aspect": {"type": "string", "description": "Orientation / aspect ratio: '9:16' ('vertical') or '16:9' ('horizontal'), or '1:1' for image.", "default": "9:16"},
                "duration_sec": {"type": "integer", "description": "Video length in seconds (Flow Length slider, typically 3 to 15)."},
                "count": {"type": "string", "description": "Number of versions: 'x1', 'x2', 'x3', or 'x4'.", "default": "x1"},
                "resolution": {"type": "string", "enum": ["720p", "360p"], "default": "720p"},
                "submode": {"type": "string", "enum": ["Ingredients", "Frames"], "default": "Ingredients"},
                "model": {"type": "string", "description": "Optional Flow model family name (e.g. 'Omni 1.2 Flash', 'Veo 3.1 - Lite', 'Nano Banana 3')."},
                "thinking_level": {"type": "string", "enum": ["Low", "Medium", "High"], "description": "Image mode thinking level."},
                "project_url": {"type": "string"},
            },
        },
    },
    {
        "name": "flow_generate_video_omni",
        "description": "Generate video(s) in Google Flow (Omni 1.2 Flash / Veo 3.1) with strict pre-generation verification of orientation (vertical 9:16 vs horizontal 16:9), duration (seconds), version count (x1-x4), resolution, and sub-mode.",
        "inputSchema": {
            "type": "object",
            "required": ["prompt"],
            "properties": {
                "prompt": {"type": "string"},
                "requesting_channel": {"type": "string", "description": "Optional channel slug (defaults to primary enabled channel)."},
                "aspect": {"type": "string", "description": "'9:16'/'vertical' or '16:9'/'horizontal'", "default": "9:16"},
                "duration_sec": {"type": "integer", "description": "Desired video length in seconds (3..15 via Flow Length slider)."},
                "count": {"type": "string", "description": "Number of versions: 'x1', 'x2', 'x3', or 'x4'.", "default": "x1"},
                "resolution": {"type": "string", "enum": ["720p", "360p"], "default": "720p"},
                "submode": {"type": "string", "enum": ["Ingredients", "Frames"], "default": "Ingredients"},
                "model": {"type": "string", "description": "Optional model family (default: current or 'Omni 1.2 Flash')."},
                "ingredients": {"type": "array", "items": {"type": "string"}},
                "frame_first": {"type": "boolean", "description": "Enforce frame-first workflow: generate x4 Nano Banana 3 start-frame variants, pick the best frame, and animate via Frames submode. Set false to bypass.", "default": True},
                "start_frame": {"type": "string", "description": "Optional pre-existing start frame image path (used directly in Frames submode)."},
                "end_frame": {"type": "string", "description": "Optional pre-existing end frame image path (used directly in Frames submode)."},
                "start_frame_prompt": {"type": "string", "description": "Optional prompt for x4 Nano Banana 3 start-frame generation when frame_first=true (defaults to prompt)."},
                "end_frame_prompt": {"type": "string", "description": "Optional prompt for x4 Nano Banana 3 end-frame generation when frame_first=true."},
                "start_frame_pick": {"type": ["integer", "string"], "description": "Optional 1-based index (1..4) or file path to override auto-scoring for start frame."},
                "end_frame_pick": {"type": ["integer", "string"], "description": "Optional 1-based index (1..4) or file path to override auto-scoring for end frame."},
                "frame_count": {"type": "string", "description": "Number of frame variants to generate in frame_first mode ('x1'..'x4').", "default": "x4"},
                "thinking_level": {"type": "string", "enum": ["Low", "Medium", "High"], "description": "Optional Nano Banana 3 thinking level for frame generation."},
                "output_path": {"type": "string"},
                "project_url": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "flow_generate_image_nanobanana",
        "description": "Generate image(s) in Google Flow (Nano Banana 3) with verified orientation/aspect ratio, version count (x1-x4), and thinking level.",
        "inputSchema": {
            "type": "object",
            "required": ["prompt"],
            "properties": {
                "prompt": {"type": "string"},
                "requesting_channel": {"type": "string", "description": "Optional channel slug (defaults to primary enabled channel)."},
                "aspect": {"type": "string", "description": "'9:16'/'vertical', '16:9'/'horizontal', or '1:1'", "default": "9:16"},
                "count": {"type": "string", "description": "Number of versions: 'x1', 'x2', 'x3', or 'x4'.", "default": "x1"},
                "thinking_level": {"type": "string", "enum": ["Low", "Medium", "High"]},
                "model": {"type": "string", "description": "Optional Flow model family name (default: 'Nano Banana 3').", "default": "Nano Banana 3"},
                "ingredients": {"type": "array", "items": {"type": "string"}},
                "frame_first": {"type": "boolean", "description": "Enforce frame-first workflow: generate x4 Nano Banana 3 start-frame variants, pick the best frame, and animate via Frames submode. Set false to bypass.", "default": True},
                "start_frame": {"type": "string", "description": "Optional pre-existing start frame image path (used directly in Frames submode)."},
                "end_frame": {"type": "string", "description": "Optional pre-existing end frame image path (used directly in Frames submode)."},
                "start_frame_prompt": {"type": "string", "description": "Optional prompt for x4 Nano Banana 3 start-frame generation when frame_first=true (defaults to prompt)."},
                "end_frame_prompt": {"type": "string", "description": "Optional prompt for x4 Nano Banana 3 end-frame generation when frame_first=true."},
                "start_frame_pick": {"type": ["integer", "string"], "description": "Optional 1-based index (1..4) or file path to override auto-scoring for start frame."},
                "end_frame_pick": {"type": ["integer", "string"], "description": "Optional 1-based index (1..4) or file path to override auto-scoring for end frame."},
                "frame_count": {"type": "string", "description": "Number of frame variants to generate in frame_first mode ('x1'..'x4').", "default": "x4"},
                "thinking_level": {"type": "string", "enum": ["Low", "Medium", "High"], "description": "Optional Nano Banana 3 thinking level for frame generation."},
                "output_path": {"type": "string"},
                "project_url": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
            },
        },
    },
]


def _send(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _handle_tool_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    cfg = load_studio_config()
    default_ch = get_default_channel_slug()
    if name == "flow_inspect":
        return inspect_flow(args.get("account_channel") or default_ch, project_url=args.get("project_url"))
    if name == "flow_configure_settings":
        return configure_flow_only(
            account_channel=args.get("account_channel") or default_ch,
            mode=args.get("mode", "video"),
            aspect=args.get("aspect", "9:16"),
            duration_sec=args.get("duration_sec"),
            count=args.get("count", "x1"),
            resolution=args.get("resolution", "720p"),
            submode=args.get("submode", "Ingredients"),
            model=args.get("model"),
            thinking_level=args.get("thinking_level"),
            project_url=args.get("project_url"),
        )
    if name == "flow_generate_video_omni":
        out = Path(args.get("output_path") or (Path(cfg["downloads_dir"]) / "shared_ai" / f"omni_{int(time.time())}.mp4"))
        ingredients = [Path(p) for p in args.get("ingredients", [])]
        start_frame = Path(args["start_frame"]) if args.get("start_frame") else None
        end_frame = Path(args["end_frame"]) if args.get("end_frame") else None
        frame_first = bool(args.get("frame_first", True)) and start_frame is None
        if frame_first:
            return generate_video_frame_first(
                prompt=args["prompt"],
                out_path=out,
                requesting_channel=args.get("requesting_channel") or default_ch,
                aspect=args.get("aspect", "9:16"),
                duration_sec=args.get("duration_sec"),
                count=args.get("count", "x1"),
                resolution=args.get("resolution", "720p"),
                model=args.get("model"),
                ingredients=ingredients,
                start_frame_prompt=args.get("start_frame_prompt"),
                end_frame_prompt=args.get("end_frame_prompt"),
                start_frame_pick=args.get("start_frame_pick"),
                end_frame_pick=args.get("end_frame_pick"),
                frame_count=args.get("frame_count", "x4"),
                thinking_level=args.get("thinking_level"),
                project_url=args.get("project_url"),
                dry_run=bool(args.get("dry_run", False)),
            )
        submode = "Frames" if (start_frame is not None or end_frame is not None) else args.get("submode", "Ingredients")
        return generate_in_flow(
            mode="video",
            prompt=args["prompt"],
            out_path=out,
            requesting_channel=args.get("requesting_channel") or default_ch,
            aspect=args.get("aspect", "9:16"),
            duration_sec=args.get("duration_sec"),
            count=args.get("count", "x1"),
            resolution=args.get("resolution", "720p"),
            submode=submode,
            model=args.get("model"),
            ingredients=ingredients,
            start_frame=start_frame,
            end_frame=end_frame,
            project_url=args.get("project_url"),
            dry_run=bool(args.get("dry_run", False)),
        )
    if name == "flow_generate_image_nanobanana":
        out = Path(args.get("output_path") or (Path(cfg["downloads_dir"]) / "shared_ai" / f"nanobanana_{int(time.time())}.png"))
        return generate_in_flow(
            mode="image",
            prompt=args["prompt"],
            out_path=out,
            requesting_channel=args.get("requesting_channel") or default_ch,
            aspect=args.get("aspect", "9:16"),
            count=args.get("count", "x1"),
            thinking_level=args.get("thinking_level"),
            model=args.get("model") or "Nano Banana 3",
            ingredients=[Path(p) for p in args.get("ingredients", [])],
            project_url=args.get("project_url"),
            dry_run=bool(args.get("dry_run", False)),
        )
    raise ValueError(f"Unknown tool: {name}")


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "initialize":
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "serverInfo": {"name": "google-flow-studio", "version": "2.0.0"},
                        "capabilities": {"tools": {}},
                    },
                }
            )
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            try:
                res = _handle_tool_call(params["name"], params.get("arguments") or {})
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"content": [{"type": "text", "text": json.dumps(res, indent=2, ensure_ascii=False)}]},
                    }
                )
            except Exception as exc:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"isError": True, "content": [{"type": "text", "text": str(exc)}]},
                    }
                )
        elif req_id is not None:
            _send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
