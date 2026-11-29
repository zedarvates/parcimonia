"""Distinguish caller errors from local failures without reflecting secrets."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

import tiberium_ai.context_selection as context

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/parcimonia-local"
SECRET = "private-token-and-path-SENTINEL"


def runtime():
    spec = importlib.util.spec_from_file_location("diagnostic_runtime", PLUGIN / "_vendor/mcp_runtime.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def request(identifier, method, params):
    return {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params}


def initialized(module, handler, protocol="2025-11-25"):
    server = module.Server("fixture", [], {"fixture": handler})
    server.handle(request(1, "initialize", {"protocolVersion": protocol,
        "capabilities": {}, "clientInfo": {"name": "fixture", "version": "1"}}))
    server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
    return server


def test_document_hash_mismatch_has_a_typed_value_error():
    row = {"id": "doc", "path": "doc.txt", "text": SECRET, "content_sha256": "0" * 64}
    with pytest.raises(context.DocumentHashMismatch):
        context.select_context("document", [row])
    assert issubclass(context.DocumentHashMismatch, ValueError)


def test_real_stdio_hash_error_is_actionable_and_cache_validation_stays_fresh():
    text = "catalogue MCP"
    row = {"id": "fixture", "path": "fixture.txt", "text": text,
           "content_sha256": sha256(text.encode("utf-8")).hexdigest()}
    args = {"query": "catalogue MCP", "documents": [row], "top_k": 1}
    bad = {**args, "documents": [{**row, "text": SECRET}]}
    messages = [request(1, "initialize", {"protocolVersion": "2025-11-25",
        "capabilities": {}, "clientInfo": {"name": "fixture", "version": "1"}}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        request(2, "tools/list", {"cursor": None, "_meta": {}})]
    for identifier, arguments in [(3, args), (4, bad), (5, args), (6, {**args, "top_k": 0})]:
        messages.append(request(identifier, "tools/call", {
            "name": "parcimonia_local_context", "arguments": arguments}))
    wire = "".join(json.dumps(m) + "\n" for m in messages).encode("utf-8")
    run = subprocess.run([sys.executable, "-I", "-B", str(PLUGIN / "server.py")],
        input=wire, capture_output=True, timeout=10, cwd=PLUGIN)
    assert run.returncode == 0, run.stderr
    replies = {r["id"]: r for r in map(json.loads, run.stdout.splitlines())}
    error = replies[4]["result"]
    assert error["isError"] is True
    assert error["structuredContent"]["code"] == "document_hash_mismatch"
    assert error["structuredContent"]["status"] == "invalid_input"
    assert error["structuredContent"]["action"] == "reread_document_and_recompute_sha256"
    assert error["structuredContent"]["retryable"] is False
    assert "document_hash_mismatch" in error["content"][0]["text"]
    assert SECRET not in run.stdout.decode("utf-8") and SECRET not in run.stderr.decode("utf-8")
    assert replies[3]["result"]["isError"] is False
    fresh = replies[5]["result"]["structuredContent"]
    assert fresh["metrics"]["derived_cache_hits"] == 1
    assert fresh["auto_act_allowed"] is False and fresh["requires_agent_review"] is True
    assert replies[6]["result"]["structuredContent"]["code"] == "invalid_arguments"


@pytest.mark.parametrize("exc,status,code", [
    (ValueError(SECRET), "invalid_input", "invalid_arguments"),
    (FileNotFoundError(SECRET), "unavailable", "local_resource_unavailable"),
    (PermissionError(SECRET), "unavailable", "local_resource_unavailable"),
    (OSError(SECRET), "unavailable", "local_resource_unavailable"),
    (TypeError(SECRET), "failed", "tool_execution_failed"),
    (KeyError(SECRET), "failed", "tool_execution_failed"),
    (OverflowError(SECRET), "failed", "tool_execution_failed"),
    (RecursionError(SECRET), "failed", "tool_execution_failed"),
])
def test_exception_categories_do_not_leak_original_messages(exc, status, code):
    module = runtime()
    def handler(args):
        raise exc
    server = initialized(module, handler)
    envelope = server.handle(request(2, "tools/call", {"name": "fixture", "arguments": {}}))
    result = envelope["result"]
    assert result["isError"] is True
    assert result["structuredContent"]["status"] == status
    assert result["structuredContent"]["code"] == code
    assert result["structuredContent"]["retryable"] is False
    assert result["structuredContent"]["auto_act_allowed"] is False
    assert SECRET not in json.dumps(envelope)


@pytest.mark.parametrize("protocol", ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"])
def test_typed_error_has_a_stable_code_even_without_structured_results(protocol):
    module = runtime()
    def handler(args):
        raise module.ToolInputError("document_hash_mismatch")
    server = initialized(module, handler, protocol)
    result = server.handle(request(2, "tools/call", {"name": "fixture", "arguments": {}}))["result"]
    assert result["isError"] is True and "document_hash_mismatch" in result["content"][0]["text"]
    assert ("structuredContent" in result) == (protocol in module.PROTOCOLS[:2])


def test_error_codes_are_allowlisted():
    module = runtime()
    with pytest.raises(ValueError):
        module.ToolInputError(SECRET)


@pytest.mark.parametrize("value", [{"bad": b"private-token-and-path-SENTINEL"},
    {"bad": float("nan")}, {"bad": float("inf")}, {"bad": {SECRET}}, {"bad": "\ud800"}])
def test_invalid_tool_output_is_not_blame_assigned_to_caller(value):
    module = runtime()
    server = initialized(module, lambda args: value)
    envelope = server.handle(request(2, "tools/call", {"name": "fixture", "arguments": {}}))
    result = envelope["result"]
    assert result["isError"] is True
    assert result["structuredContent"]["code"] == "tool_execution_failed"
    assert result["structuredContent"]["status"] == "failed"
    assert SECRET not in json.dumps(envelope)


def test_circular_tool_output_does_not_look_like_invalid_input():
    module = runtime()
    value = []
    value.append(value)
    server = initialized(module, lambda args: value)
    result = server.handle(request(2, "tools/call", {"name": "fixture", "arguments": {}}))["result"]
    assert result["isError"] is True
    assert result["structuredContent"]["code"] == "tool_execution_failed"


def test_invalid_argument_shape_does_not_execute_handler():
    module = runtime()
    server = initialized(module, lambda args: pytest.fail("unexpected execution"))
    result = server.handle(request(2, "tools/call", {"name": "fixture", "arguments": []}))["result"]
    assert result["isError"] is True
    assert result["structuredContent"]["code"] == "invalid_arguments"


def test_unknown_tool_remains_a_protocol_error():
    module = runtime()
    server = initialized(module, lambda args: pytest.fail("unexpected execution"))
    response = server.handle(request(2, "tools/call", {"name": "unknown", "arguments": {}}))
    assert response["error"]["code"] == -32602


def test_plugin_inventory_and_vendored_context_match_updated_sources():
    inventory = json.loads((PLUGIN / "FILES.json").read_text(encoding="utf-8"))["files"]
    for name, expected in inventory.items():
        assert sha256((PLUGIN / name).read_bytes()).hexdigest() == expected, name
    source = ROOT / "src/tiberium_ai/context_selection.py"
    vendor = PLUGIN / "_vendor/context_selection.py"
    assert source.read_bytes() == vendor.read_bytes()
    provenance = json.loads((PLUGIN / "SOURCES.json").read_text(encoding="utf-8"))
    for name, record in provenance.items():
        assert sha256((PLUGIN / name).read_bytes()).hexdigest() == record["sha256"], name
    adapted = provenance["_vendor/mcp_runtime.py"]
    assert adapted["upstream_sha256"] != adapted["sha256"]
    assert adapted["local_modifications"]
