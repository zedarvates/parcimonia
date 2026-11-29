"""Import captured MCP tools/list results offline; never connect to a server."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tiberium_ai.mcp_catalog import (
    MAX_BYTES, MAX_PAGES, import_mcp_tool_responses, import_mcp_tools,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", nargs="+", type=Path, help="ordered result JSON files")
    parser.add_argument("--server-id", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--observed-at", required=True)
    parser.add_argument("--response-ids", help="JSON array of expected IDs for full JSON-RPC responses")
    parser.add_argument("--output", type=Path, required=True, help="new JSON file")
    args = parser.parse_args()
    try:
        if len(args.pages) > MAX_PAGES:
            raise ValueError("expected 1-16 captured pages")
        pages, total = [], 0
        for path in args.pages:
            with path.open("rb") as handle:
                page = handle.read(MAX_BYTES - total + 1)
            total += len(page)
            if total > MAX_BYTES:
                raise ValueError("capture exceeds total byte budget")
            pages.append(page)
        context = {"server_id": args.server_id, "revision": args.revision,
                   "observed_at": args.observed_at}
        if args.response_ids is None:
            report = import_mcp_tools(pages, **context)
        else:
            report = import_mcp_tool_responses(pages,
                request_ids=json.loads(args.response_ids), **context)
        payload = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        with args.output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"MCP import failed: {exc}\n")
    print(json.dumps({"tools": len(report["descriptors"]),
        "catalog_sha256": report["catalog_sha256"], "execution": "not_run"}))


if __name__ == "__main__":
    main()
