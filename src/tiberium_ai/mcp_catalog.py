"""Offline MCP tools/list capture import. Descriptors are data, never authority."""
from __future__ import annotations

from datetime import datetime
import json
import math
import re
from typing import Sequence

from .decision_json import canonical_json
from .execution_profiles import (
    ExecutionCatalog, FACETS, SCHEMA_VERSION, TAXONOMY_VERSION, content_digest,
)

MAX_BYTES = 2 * 1024 * 1024
MAX_PAGES = 16
MAX_TOOLS = 512
MAX_DEPTH = 64
MAX_NODES = 100_000
_NAME = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")
_SERVER = re.compile(r"[A-Za-z0-9_.-]{1,64}\Z")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _constant(value):
    raise ValueError("non-finite JSON number")


def _bounded_json(value):
    pending = [(value, 0)]
    nodes = 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            raise ValueError("JSON structure exceeds node/depth budget")
        if isinstance(item, dict):
            pending.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
        elif isinstance(item, float) and not math.isfinite(item):
            raise ValueError("non-finite JSON number")
        elif isinstance(item, str):
            # Reject lone surrogate escapes before canonical UTF-8 encoding.
            try:
                item.encode("utf-8")
            except UnicodeError as exc:
                raise ValueError("invalid Unicode in JSON string") from exc
        if isinstance(item, dict):
            for key in item:
                try:
                    key.encode("utf-8")
                except UnicodeError as exc:
                    raise ValueError("invalid Unicode in JSON key") from exc


def _parse(payload):
    try:
        result = json.loads(payload.decode("utf-8"), object_pairs_hook=_pairs,
                            parse_constant=_constant)
        _bounded_json(result)
    except (UnicodeError, RecursionError) as exc:
        raise ValueError("invalid UTF-8 or excessive JSON nesting") from exc
    return result


def _decode(payload):
    result = _parse(payload)
    if not isinstance(result, dict) or not {"tools"} <= result.keys():
        raise ValueError("expected tools/list result object, not JSON-RPC envelope")
    if result.keys() - {"tools", "nextCursor", "_meta"}:
        raise ValueError("unsupported tools/list result fields")
    if not isinstance(result["tools"], list):
        raise ValueError("tools must be a list")
    if "_meta" in result and not isinstance(result["_meta"], dict):
        raise ValueError("result _meta must be an object")
    if "nextCursor" in result and (
        not isinstance(result["nextCursor"], str) or not result["nextCursor"].strip()
    ):
        raise ValueError("nextCursor must be a nonempty string when present")
    return result


def _capture_budget(pages):
    if not isinstance(pages, (list, tuple)) or not 1 <= len(pages) <= MAX_PAGES:
        raise ValueError("expected 1-16 captured pages")
    if any(not isinstance(page, bytes) for page in pages):
        raise TypeError("captured pages must be bytes")
    if sum(map(len, pages)) > MAX_BYTES:
        raise ValueError("capture exceeds total byte budget")


def import_mcp_tool_responses(
    responses: Sequence[bytes], *, request_ids: Sequence[str | int],
    server_id: str, revision: str, observed_at: str,
) -> dict:
    """Import complete JSON-RPC response envelopes against caller-supplied IDs.

    No request is sent. ID agreement does not authenticate a server or prove a
    request was sent. Raw envelope hashes are retained separately from the
    canonical result bytes passed to the existing offline catalogue importer.
    """
    _capture_budget(responses)
    if not isinstance(request_ids, (list, tuple)) or len(request_ids) != len(responses):
        raise ValueError("one request id is required for every response")
    seen = set()
    for identifier in request_ids:
        if type(identifier) not in (str, int):
            raise ValueError("request id must be a string or integer, never null or boolean")
        try:
            encoded = str(identifier).encode("utf-8")
        except UnicodeError as exc:
            raise ValueError("request id must be valid UTF-8") from exc
        if not 1 <= len(encoded) <= 256:
            raise ValueError("request id must contain 1-256 UTF-8 bytes")
        key = (type(identifier), identifier)
        if key in seen:
            raise ValueError("duplicate request id")
        seen.add(key)

    pages, envelopes = [], []
    for index, (payload, expected_id) in enumerate(zip(responses, request_ids)):
        envelope = _parse(payload)
        if not isinstance(envelope, dict) or envelope.get("jsonrpc") != "2.0":
            raise ValueError("expected JSON-RPC 2.0 response object")
        if type(envelope.get("id")) is not type(expected_id) or envelope.get("id") != expected_id:
            raise ValueError("response id does not match expected request id")
        if "error" in envelope:
            raise ValueError("MCP error response cannot supply a catalogue")
        if set(envelope) != {"jsonrpc", "id", "result"}:
            raise ValueError("invalid JSON-RPC response fields")
        pages.append(canonical_json(envelope["result"]).encode("utf-8"))
        envelopes.append({"page": index, "request_id": expected_id,
                          "sha256": content_digest(payload), "bytes": len(payload)})
    report = import_mcp_tools(pages, server_id=server_id, revision=revision,
                              observed_at=observed_at)
    report.update(response_envelopes=envelopes, source_page_encoding="canonical_result_utf8",
                  request_response_binding="caller_supplied_expected_ids")
    return report


def _tool(tool):
    if not isinstance(tool, dict) or not isinstance(tool.get("name"), str):
        raise ValueError("tool must have a name")
    if not _NAME.fullmatch(tool["name"]):
        raise ValueError("unsupported tool name; expected 1-128 ASCII name characters")
    if not isinstance(tool.get("inputSchema"), dict):
        raise ValueError("inputSchema must be an object")
    for field in ("outputSchema", "annotations", "execution", "_meta"):
        if field in tool and not isinstance(tool[field], dict):
            raise ValueError(f"{field} must be an object")
    for field in ("title", "description"):
        if field in tool and not isinstance(tool[field], str):
            raise ValueError(f"{field} must be a string")
    annotations = tool.get("annotations", {})
    for field in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
        if field in annotations and type(annotations[field]) is not bool:
            raise ValueError(f"{field} must be boolean")
    if "title" in annotations and not isinstance(annotations["title"], str):
        raise ValueError("annotation title must be a string")
    # Unknown descriptor/annotation extensions are preserved and hashed, not trusted.


def import_mcp_tools(
    pages: Sequence[bytes], *, server_id: str, revision: str, observed_at: str,
) -> dict:
    """Import an ordered, complete set of captured tools/list *result* objects.

    No transport, schema resolution, model, tool, or host attestation is invoked.
    Completeness and page order are declarations, not authenticated observations.
    Source bytes and canonical descriptor bytes have separate hashes. A descriptor
    hash does not pin the server implementation or prove current availability.
    """
    if not isinstance(server_id, str) or not _SERVER.fullmatch(server_id):
        raise ValueError("server_id must be a 1-64 character ASCII label")
    if not isinstance(revision, str) or not revision or revision != revision.strip():
        raise ValueError("revision must be a nonempty trimmed string")
    if not isinstance(observed_at, str) or observed_at != observed_at.strip():
        raise ValueError("observed_at needs a timezone")
    try:
        stamp = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        if stamp.utcoffset() is None:
            raise ValueError("missing timezone")
    except ValueError as exc:
        raise ValueError("observed_at needs an ISO timestamp with timezone") from exc
    _capture_budget(pages)

    tools, sources, cursors, names = [], [], set(), set()
    for index, payload in enumerate(pages):
        result = _decode(payload)
        cursor = result.get("nextCursor")
        if index < len(pages) - 1 and cursor is None:
            raise ValueError("nonterminal page lacks nextCursor")
        if index == len(pages) - 1 and cursor is not None:
            raise ValueError("incomplete listing; final page has nextCursor")
        if cursor in cursors:
            raise ValueError("repeated pagination cursor")
        if cursor is not None:
            cursors.add(cursor)
        sources.append({"page": index, "sha256": content_digest(payload),
                        "bytes": len(payload)})
        if len(tools) + len(result["tools"]) > MAX_TOOLS:
            raise ValueError("listing exceeds 512 tools")
        for tool in result["tools"]:
            _tool(tool)
            if tool["name"] in names:
                raise ValueError("duplicate tool name within server")
            names.add(tool["name"])
            tools.append(tool)

    profiles, descriptors = [], []
    for tool in sorted(tools, key=lambda item: item["name"]):
        identifier = f"mcp:{server_id}:{tool['name']}"
        descriptor_hash = content_digest(canonical_json(tool).encode("utf-8"))
        profiles.append({
            "schema_version": SCHEMA_VERSION, "taxonomy_version": TAXONOMY_VERSION,
            "id": identifier, "kind": "tool", "revision": revision,
            "content_sha256": descriptor_hash,
            "facets": {facet: {"status": "unknown", "tags": None,
                "source": identifier, "observed_at": stamp.isoformat(), "evidence": None}
                for facet in sorted(FACETS)}, "dependencies": [],
        })
        descriptors.append({"id": identifier, "descriptor_sha256": descriptor_hash,
                            "untrusted_descriptor": tool})
    catalog = ExecutionCatalog(f"mcp:{server_id}:{revision}", profiles)
    return {"schema": "parcimonia.mcp-catalog-import/v1", "server_id": server_id,
            "revision": revision, "observed_at": stamp.isoformat(),
            "source_pages": sources, "page_order": "caller_supplied",
            "listing_completeness": "server_declared", "catalog": catalog.to_record(),
            "catalog_sha256": catalog.snapshot_hash, "descriptors": descriptors,
            "auto_act_allowed": False, "execution": "not_run", "model_calls": 0,
            "limits": ["descriptors_and_annotations_untrusted", "facets_unknown",
                       "implementation_and_availability_unverified",
                       "dependencies_unverified",
                       "json_schema_semantics_unvalidated", "pagination_chain_unverified"]}
