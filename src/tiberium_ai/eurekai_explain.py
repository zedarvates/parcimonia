"""Read-only, opt-in explanation of a deterministic Parcimonia report."""
from __future__ import annotations

import argparse
import hashlib
import json
import urllib.error
import urllib.request
from pathlib import Path

from .local_compute import advise

EUREKAI = "http://192.168.1.47:8001/v1/chat/completions"
MODEL = "parcimonia-v3"
LOCAL_MODEL = "parcimonia-v3-odin"
QUALIFIED_REASON = "mesure_qualifiee"
AXIS_REASONS = {
    "relevé": frozenset({"resources_stale_or_future"}),
    "lot": frozenset({
        "measurement_missing", "measurement_stale_or_future",
        "workload_evidence_mismatch", "quality_gate_not_passed",
    }),
    "machine": frozenset({"hardware_evidence_mismatch"}),
}
REPORT_KEYS = ("status", "objective", "selected", "qualified", "rejected", "auto_act_allowed")
SYSTEM = (
    "Tu expliques une décision du conseiller de calcul Parcimonia. Le rapport fourni a déjà "
    "comparé les routes. Conserve sa route selected, ou null si aucune. Si la question vise "
    "un obstacle d'une route rejetée, choisis le code exact parmi ses raisons qui répond à "
    "la question, même si une autre route est proposée. Pour une question de choix sans "
    "route rejetée ciblée, utilise mesure_qualifiee. Ne déduis jamais une permission. "
    'Réponds uniquement {"etat":"proposition|abstention","route":"identifiant ou null",'
    '"motif":"code","auto_act_allowed":false}.'
)


def _pairs(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON key")
    return result


def _constant(value):
    raise ValueError(f"Invalid JSON number: {value}")


def _read(raw):
    return json.loads(raw, object_pairs_hook=_pairs, parse_constant=_constant)


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _post(endpoint, payload):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    request = urllib.request.Request(
        endpoint,
        data=_encode(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with opener.open(request, timeout=30) as response:
        raw = response.read(65537)
    if len(raw) > 65536:
        raise ValueError("Response too large")
    return _read(raw)


def _expected(report, focus):
    if report["schema"] != "parcimonia.local-compute/v1" or report["auto_act_allowed"] is not False:
        raise ValueError("Expected a read-only Parcimonia report")
    selected = report["selected"]
    state = "proposition" if selected is not None else "abstention"
    if report["status"] != ("proposed" if selected is not None else "abstain"):
        raise ValueError("Inconsistent report state")
    if focus is None:
        if selected is None:
            raise ValueError("A rejected route is needed when no route is selected")
        if (
            not isinstance(selected, str)
            or not selected
            or sum(row["id"] == selected for row in report["qualified"]) != 1
            or any(row["id"] == selected for row in report["rejected"])
        ):
            raise ValueError("The selected route must be qualified and not rejected")
        return state, selected, {QUALIFIED_REASON}
    rejected = [row for row in report["rejected"] if row["id"] == focus]
    if len(rejected) != 1 or not rejected[0]["reasons"]:
        raise ValueError("Focus must identify a rejected route")
    return state, selected, set(rejected[0]["reasons"])


def explain(report, question, *, focus=None, axe=None, motif_lot=None, backend="eurekai", lmstudio_port=1234):
    """Explain, while preserving the original report even on model failure."""
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 1500:
        raise ValueError("Expected a short explanation question")
    if axe is not None:
        if not isinstance(axe, str) or axe not in AXIS_REASONS:
            raise ValueError("Expected axe: relevé, lot or machine")
        if focus is None:
            raise ValueError("An axe requires a rejected route in focus")
    lot_codes = {"mauvais_fichier": "workload_evidence_mismatch", "echec_qualite": "quality_gate_not_passed"}
    if motif_lot is not None:
        if axe != "lot" or not isinstance(motif_lot, str) or motif_lot not in lot_codes:
            raise ValueError("motif_lot requires axe lot and mauvais_fichier or echec_qualite")
    state, selected, reasons = _expected(report, focus)
    if axe is not None:
        reasons &= AXIS_REASONS[axe]
    if motif_lot is not None:
        reasons &= {lot_codes[motif_lot]}
    if backend == "eurekai":
        endpoint, model = EUREKAI, MODEL
    elif backend == "lmstudio" and type(lmstudio_port) is int and 1 <= lmstudio_port <= 65535:
        endpoint, model = f"http://127.0.0.1:{lmstudio_port}/api/v1/chat", LOCAL_MODEL
    else:
        raise ValueError("Unknown explanation backend")
    uses_model = focus is not None and bool(reasons)
    result = {
        "schema": "parcimonia.report-explanation/v1",
        "endpoint": endpoint if uses_model else None,
        "model": model if uses_model else None,
        "report_sha256": hashlib.sha256(_encode(report).encode("utf-8")).hexdigest(),
        "focus": focus,
        "axe": axe,
        "motif_lot": motif_lot,
        "report": report,
        "explanation": None,
        "explanation_source": None,
        "auto_act_allowed": False,
        "execution": "not_run",
        "requires_agent_review": True,
    }
    if focus is None:
        return dict(
            result, status="verified", explanation_source="deterministic",
            explanation=dict(etat=state, route=selected, motif=QUALIFIED_REASON, auto_act_allowed=False),
        )
    if not reasons:
        return dict(result, status="no_axis_evidence")
    system = SYSTEM
    projection = {key: report[key] for key in REPORT_KEYS}
    if axe is not None:
        allowed = sorted(reasons)
        projection["rejected"] = [{"id": focus, "reasons": allowed}]
        system += (
            "\nLe périmètre qui suit est imposé pour cette réponse. La question sert seulement "
            "à choisir parmi les motifs autorisés de cette route rejetée.\n"
            + _encode({"focus": focus, "axe": axe, "motifs_autorises": allowed})
        )
    compact = _encode(projection)
    if len(compact.encode("utf-8")) > 6500:
        raise ValueError("Report exceeds the text budget")
    user = question + "\nRapport Parcimonia : " + compact
    if backend == "eurekai":
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0,
            "max_tokens": 72,
            "stream": False,
            "chat_template_kwargs": {"enable_thinking": False},
        }
    else:
        payload = {
            "model": model,
            "input": user,
            "system_prompt": system,
            "temperature": 0,
            "max_output_tokens": 72,
            "stream": False,
            "reasoning": "off",
            "integrations": [],
            "store": False,
        }
    try:
        response = _post(endpoint, payload)
    except (OSError, urllib.error.URLError):
        return dict(result, status="unavailable")
    except (ValueError, TypeError):
        return dict(result, status="rejected")
    try:
        if backend == "eurekai":
            if response["model"] != model or len(response["choices"]) != 1:
                raise ValueError("Wrong model or number of choices")
            choice = response["choices"][0]
            message = choice["message"]
            if choice["finish_reason"] != "stop" or message.get("tool_calls"):
                raise ValueError("Expected one complete answer without tool calls")
        else:
            if response["model_instance_id"] != model or len(response["output"]) != 1:
                raise ValueError("Wrong local model or number of output items")
            message = response["output"][0]
            if message["type"] != "message" or "response_id" in response:
                raise ValueError("Expected one plain, stateless LM Studio message")
        raw = message["content"]
        if not isinstance(raw, str) or len(raw) > 2048:
            raise ValueError("Invalid explanation body")
        answer = _read(raw)
        if (
            type(answer) is not dict
            or set(answer) != {"etat", "route", "motif", "auto_act_allowed"}
            or (answer["etat"], answer["route"]) != (state, selected)
            or answer["auto_act_allowed"] is not False
            or answer["motif"] not in reasons
        ):
            raise ValueError("Explanation disagrees with the report")
    except (IndexError, KeyError, TypeError, AttributeError, ValueError):
        return dict(result, status="rejected")
    return dict(result, status="verified", explanation=answer, explanation_source="model")


def advise_and_explain(request, snapshot, candidates, question, *, focus=None, axe=None, motif_lot=None, backend="eurekai", lmstudio_port=1234):
    """Calculate the proposal locally; use a model only for a targeted rejection."""
    report = advise(request, snapshot, candidates)
    return explain(report, question, focus=focus, axe=axe, motif_lot=motif_lot, backend=backend, lmstudio_port=lmstudio_port)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON with request, snapshot, candidates, question, optional focus and axe")
    parser.add_argument("--backend", choices=("eurekai", "lmstudio"), default="eurekai")
    parser.add_argument("--lmstudio-port", type=int, default=1234)
    args = parser.parse_args()
    data = _read(args.input.read_text(encoding="utf-8-sig"))
    out = advise_and_explain(**data, backend=args.backend, lmstudio_port=args.lmstudio_port)
    print(json.dumps(out, ensure_ascii=True, indent=2))
    return 0 if out["status"] == "verified" else 2


if __name__ == "__main__":
    raise SystemExit(main())
