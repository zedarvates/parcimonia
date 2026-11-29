"""Capture through an injected transport and decision-record files.

Split out of the decision_adapter monolith. One attempted capture is a
typed outcome, and a recorded response is written and read strictly.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from ..decision_clock import DecisionTiming
from ._shared import (
    DECISION_RECORD_KIND,
    _RECORD_RESPONSE_FIELDS,
    _is_trimmed_nonempty,
)
from .core import (
    DecisionRecord,
    DecisionReplay,
    DecisionRequest,
    replay_decision,
)


@dataclass(frozen=True)
class DecisionCapture:
    """Outcome of one attempted capture through a caller-supplied transport."""

    status: str
    detail_code: str
    request: DecisionRequest
    record: DecisionRecord | None = None
    replay: DecisionReplay | None = None

    def __post_init__(self) -> None:
        if self.status not in ("ok", "unavailable", "error"):
            raise ValueError("status must be ok, unavailable or error.")
        if self.status == "ok" and (self.record is None or self.replay is None):
            raise ValueError("an ok capture must carry a record and its replay.")
        if self.status != "ok" and self.record is not None:
            raise ValueError("only an ok capture may carry a record.")
        if not isinstance(self.detail_code, str) or not self.detail_code.strip():
            raise ValueError("detail_code must be a nonempty string.")

    @property
    def performed(self) -> bool:
        """Return whether a response was captured and replayed."""
        return self.status == "ok"

    @property
    def usable(self) -> bool:
        """Return whether the captured decision may be used as it stands."""
        return self.performed and self.replay is not None and self.replay.usable


def _record_from_response(
    payload: Any,
    *,
    request: DecisionRequest,
    backend_id: str,
    backend_version: str,
    latin_only: bool,
    captured_at_ms: float | None,
    data_origin: str,
) -> DecisionRecord:
    if not isinstance(payload, Mapping):
        raise TypeError("a transport must return a mapping.")
    unknown = sorted(
        str(key) for key in payload if str(key) not in _RECORD_RESPONSE_FIELDS
    )
    if unknown:
        raise ValueError(
            f"a captured response carries unsupported field(s) {unknown}; expected "
            f"any of {sorted(_RECORD_RESPONSE_FIELDS)}."
        )
    if "answers" not in payload:
        raise ValueError("a captured response must carry an answers mapping.")
    stamp = captured_at_ms
    if stamp is None:
        stamp = payload.get("captured_at_ms")
    return DecisionRecord(
        backend_id=backend_id,
        backend_version=backend_version,
        request_hash=request.fingerprint(),
        answers=payload["answers"],
        latin_only=latin_only,
        data_origin=data_origin,
        captured_at_ms=stamp,
        usage=payload.get("usage"),
    )


def capture_decision(
    request: DecisionRequest,
    *,
    backend_id: str,
    backend_version: str,
    transport: Callable[[Mapping[str, Any]], object] | None = None,
    latin_only: bool = False,
    captured_at_ms: float | None = None,
    timing: DecisionTiming | None = None,
    calibration: Any = None,
) -> DecisionCapture:
    """Capture one decision through an injected transport, then replay it.

    This function performs no network I/O of its own: the caller supplies the
    transport, and its absence is a typed unavailable capture. That transport is
    the only piece a real decision-model call still needs.
    """
    if not isinstance(request, DecisionRequest):
        raise TypeError("request must be a DecisionRequest instance.")
    for name, value in (
        ("backend_id", backend_id),
        ("backend_version", backend_version),
    ):
        if not _is_trimmed_nonempty(value):
            raise ValueError(f"{name} must be a nonempty, trimmed string.")
    if request.backend_id is not None and request.backend_id != backend_id:
        raise ValueError(
            f"this request pins backend {request.backend_id!r}; a capture from "
            f"{backend_id!r} would not be replayable against it."
        )
    if request.backend_version is not None and request.backend_version != backend_version:
        raise ValueError(
            f"this request pins backend version {request.backend_version!r}; a "
            f"capture from version {backend_version!r} would not be replayable."
        )
    if transport is None:
        return DecisionCapture("unavailable", "no_transport_configured", request)
    if not callable(transport):
        raise TypeError("transport must be callable.")

    payload = request.to_payload()
    try:
        response = transport(payload)
    except OSError:
        return DecisionCapture("unavailable", "transport_unavailable", request)
    except Exception as exc:  # noqa: BLE001 - reported as a typed error
        return DecisionCapture("error", f"transport_error:{type(exc).__name__}", request)
    try:
        record = _record_from_response(
            response,
            request=request,
            backend_id=backend_id,
            backend_version=backend_version,
            latin_only=latin_only,
            captured_at_ms=captured_at_ms,
            data_origin="recorded",
        )
    except (TypeError, ValueError):
        return DecisionCapture("error", "invalid_response", request)

    replay = replay_decision(record, request, calibration=calibration, timing=timing)
    if not replay.performed:
        return DecisionCapture("error", replay.detail_code, request)
    return DecisionCapture("ok", "captured", request, record=record, replay=replay)


def write_decision_record(path: str | Path, record: DecisionRecord) -> None:
    """Write one recorded response without overwriting an existing file."""
    if not isinstance(record, DecisionRecord):
        raise TypeError("record must be a DecisionRecord instance.")
    envelope = {"kind": DECISION_RECORD_KIND, "record": record.to_dict()}
    payload = json.dumps(envelope, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    with open(path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)


def read_decision_record(path: str | Path) -> DecisionRecord:
    """Read one recorded response, rejecting malformed or ambiguous JSON."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        envelope = json.loads(
            text,
            parse_constant=_reject_constant,
            object_pairs_hook=_reject_duplicate_keys,
        )
    except ValueError as exc:
        raise ValueError(f"Decision record file is not valid JSON: {exc}") from exc
    if not isinstance(envelope, Mapping) or set(envelope) != {"kind", "record"}:
        raise ValueError("a decision record file must contain exactly kind and record.")
    if envelope["kind"] != DECISION_RECORD_KIND:
        raise ValueError(f"kind must be {DECISION_RECORD_KIND!r}.")
    return DecisionRecord.from_dict(envelope["record"])


def _reject_constant(value: str) -> Any:
    raise ValueError(f"non-finite number {value!r} is not supported")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r} is not allowed")
        result[key] = value
    return result
