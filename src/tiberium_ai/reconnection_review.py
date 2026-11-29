"""Compare client and server evidence for an action across reconnection."""

from __future__ import annotations

from .observation_review import _collection, _digest, _fields, _label


def _tristate(value):
    if value is not None and type(value) is not bool:
        raise ValueError("Expected a boolean observation or null.")


def review_reconnection(request: dict) -> dict:
    """Review a scoped trace supplied by a consumer without executing any action."""
    fields = ("run_id", "action_id", "client", "server")
    explicit_phase = isinstance(request, dict) and "action_phase" in request
    _fields(request, (*fields, "action_phase") if explicit_phase else fields)
    phase = request.get("action_phase", "after_rejoin")
    if phase not in ("after_rejoin", "before_interruption"):
        raise ValueError("Unsupported reconnection action phase.")
    client_action = "reconciled_action" if phase == "before_interruption" else "first_action"
    run_id = _label(request["run_id"])
    action_id = request["action_id"]
    if action_id is not None:
        _label(action_id)
    client, server = request["client"], request["server"]
    _fields(client, ("run_id", "revision_sha256", "source_sha256", "interrupted", "rejoined", client_action))
    _fields(server, ("run_id", "revision_sha256", "source_sha256", "action_id", "complete", "application_ids"))
    for side in (client, server):
        if side["run_id"] != run_id:
            raise ValueError("Client and server must reference the reviewed run.")
        _digest(side["revision_sha256"])
        _digest(side["source_sha256"])
    if server["action_id"] != action_id:
        raise ValueError("Server applications must reference the reviewed action.")
    for key in ("interrupted", "rejoined"):
        _tristate(client[key])
    if type(server["complete"]) is not bool:
        raise ValueError("Server coverage must be a boolean.")
    _collection(server["application_ids"], 256)
    applications = sorted({_label(ident) for ident in server["application_ids"]})
    observed = client[client_action]
    if action_id is None and (observed is not None or applications or server["complete"]):
        raise ValueError("Action evidence requires an explicit action ID.")
    if observed is not None:
        _fields(observed, ("id", "effect"))
        if observed["id"] != action_id or client["rejoined"] is not True:
            raise ValueError("The client effect must follow a rejoin and reference the reviewed action.")
        _tristate(observed["effect"])

    effect = None if observed is None else observed["effect"]
    count = len(applications)
    server_outcome = ("duplicate" if count > 1 else "unknown" if not server["complete"]
                      else "once" if count == 1 else "absent")
    reasons = []
    if client["interrupted"] is not True:
        reasons.append("interruption_failed" if client["interrupted"] is False else "interruption_unknown")
    if client["rejoined"] is not True:
        reasons.append("rejoin_failed" if client["rejoined"] is False else "rejoin_unknown")
    if effect is not True:
        reasons.append("client_effect_failed" if effect is False else "client_effect_unknown")
    if server_outcome != "once":
        reasons.append("server_application_" + server_outcome)

    if effect is True and server_outcome == "absent":
        status = "conflict"
    elif (client["interrupted"] is False or client["rejoined"] is False or effect is False
          or server_outcome in ("duplicate", "absent")):
        status = "failure"
    else:
        status = "observed_once" if not reasons else "unknown"
    return {
        "schema": "parcimonia.reconnection-review/v1",
        "run_id": run_id, "action_id": action_id, "status": status, "reasons": reasons,
        **({"action_phase": phase} if explicit_phase else {}),
        "client_effect": effect, "server_application": server_outcome, "application_ids": applications,
        "sources": {label: {key: side[key] for key in ("revision_sha256", "source_sha256")}
                    for label, side in (("client", client), ("server", server))},
        "auto_act_allowed": False,
    }
