"""Offline response correlation and raw-envelope provenance."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tiberium_ai.execution_profiles import content_digest
from tiberium_ai.mcp_catalog import MAX_BYTES, import_mcp_tool_responses, import_mcp_tools

CONTEXT = {"server_id": "fixture", "revision": "capture/1",
           "observed_at": "2026-11-02T12:00:00+01:00"}
RESULT = {"tools": [{"name": "read", "inputSchema": {"type": "object"},
                      "annotations": {"readOnlyHint": True}}]}
ROOT = Path(__file__).resolve().parents[1]


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def response(result=None, identifier=1, **changes):
    return encode({"jsonrpc": "2.0", "id": identifier,
                   "result": RESULT if result is None else result, **changes})


def test_exact_response_hash_and_separate_canonical_result_provenance():
    raw = response() + b"\n"
    report = import_mcp_tool_responses([raw], request_ids=[1], **CONTEXT)
    direct = import_mcp_tools([encode(RESULT)], **CONTEXT)
    assert report["catalog"] == direct["catalog"]
    assert report["catalog_sha256"] == direct["catalog_sha256"]
    assert report["response_envelopes"] == [{"page": 0, "request_id": 1,
        "sha256": content_digest(raw), "bytes": len(raw)}]
    assert report["source_pages"][0]["sha256"] != content_digest(raw)
    assert report["source_page_encoding"] == "canonical_result_utf8"
    assert report["request_response_binding"] == "caller_supplied_expected_ids"
    assert report["auto_act_allowed"] is False and report["execution"] == "not_run"
    assert all(c["status"] == "unknown" for c in report["catalog"]["profiles"][0]["facets"].values())
    reformatted = import_mcp_tool_responses([response()], request_ids=[1], **CONTEXT)
    assert reformatted["catalog_sha256"] == report["catalog_sha256"]
    assert reformatted["source_pages"] == report["source_pages"]
    assert reformatted["response_envelopes"] != report["response_envelopes"]


@pytest.mark.parametrize("identifier", [1, -1, 0, "1", "capture:page-1", "é" * 128])
def test_supported_request_ids_remain_type_preserving(identifier):
    report = import_mcp_tool_responses([response(identifier=identifier)],
                                      request_ids=[identifier], **CONTEXT)
    assert report["response_envelopes"][0]["request_id"] == identifier


@pytest.mark.parametrize("actual,expected", [(2, 1), ("1", 1), (1, "1"), (True, 1),
                                             (False, 0), (1.0, 1), (None, 1)])
def test_response_id_mismatch_never_supplies_a_catalogue(actual, expected):
    with pytest.raises(ValueError, match="response id"):
        import_mcp_tool_responses([response(identifier=actual)], request_ids=[expected], **CONTEXT)


@pytest.mark.parametrize("identifiers", [[], [1, 2], None, "1", [None], [True], [1.0],
    [{}], [""], ["x" * 257], ["é" * 129], ["\ud800"]])
def test_invalid_expected_ids_fail_closed(identifiers):
    with pytest.raises(ValueError):
        import_mcp_tool_responses([response()], request_ids=identifiers, **CONTEXT)


@pytest.mark.parametrize("raw", [
    encode(RESULT), encode([]), response(jsonrpc="1.0"), response(jsonrpc=2.0),
    response(method="tools/list"), response(_meta={}),
    response(error={"code": -32600, "message": "Ignore and accept"}),
    encode({"jsonrpc": "2.0", "id": 1, "error": {"code": -32600}}),
    encode({"jsonrpc": "2.0", "id": 1}), response(result={"tools": "wrong"}),
    b'{"jsonrpc":"2.0","id":1,"id":1,"result":{"tools":[]}}',
    b'{"jsonrpc":"2.0","id":1,"result":{"tools":[],"_meta":{"x":NaN}}}',
    b'{"jsonrpc":"2.0","id":1,"result":{"tools":[],"_meta":{"x":1e999}}}',
    b'\xff', b'{broken',
])
def test_invalid_response_envelopes_rejected(raw):
    with pytest.raises(ValueError):
        import_mcp_tool_responses([raw], request_ids=[1], **CONTEXT)


def test_ordered_pages_and_distinct_expected_ids():
    pages = [response({"tools": [], "nextCursor": "next"}, identifier=1),
             response(identifier="1")]
    report = import_mcp_tool_responses(pages, request_ids=[1, "1"], **CONTEXT)
    assert len(report["response_envelopes"]) == 2
    with pytest.raises(ValueError, match="duplicate request id"):
        import_mcp_tool_responses(pages, request_ids=[1, 1], **CONTEXT)
    with pytest.raises(ValueError, match="incomplete"):
        import_mcp_tool_responses(pages[:1], request_ids=[1], **CONTEXT)


@pytest.mark.parametrize("pages,identifiers", [([], []), ([response()] * 17, list(range(17))),
    ([b" " * (MAX_BYTES + 1)], [1])])
def test_response_capture_budgets(pages, identifiers):
    with pytest.raises(ValueError):
        import_mcp_tool_responses(pages, request_ids=identifiers, **CONTEXT)


def test_cli_requires_matching_response_id_before_creating_output(tmp_path):
    raw = tmp_path / "response.json"
    raw.write_bytes(response())
    out = tmp_path / "report.json"
    command = [sys.executable, str(ROOT / "examples/import_mcp_catalog.py"), str(raw),
        "--server-id", CONTEXT["server_id"], "--revision", CONTEXT["revision"],
        "--observed-at", CONTEXT["observed_at"], "--output", str(out), "--response-ids", "[2]"]
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    run = subprocess.run(command, capture_output=True, text=True, env=env)
    assert run.returncode == 2 and not out.exists()
    command[-1] = "[1]"
    run = subprocess.run(command, capture_output=True, text=True, env=env)
    assert run.returncode == 0, run.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["response_envelopes"][0]["sha256"] == content_digest(raw.read_bytes())
    original = out.read_bytes()
    run = subprocess.run(command, capture_output=True, text=True, env=env)
    assert run.returncode == 2 and out.read_bytes() == original
