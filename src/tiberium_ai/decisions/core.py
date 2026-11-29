"""The request, record and replay envelope of one typed decision.

Split out of the decision_adapter monolith. A request is built before
anything is called, a recorded response plus its provenance replays it
offline, and a route manifest entry declares the capability.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..decision_clock import (
    DecisionBudget,
    DecisionTiming,
    TimingVerdict,
    assess_decision_timing,
)
from ..reflex import (
    InjectedReflexBackend,
    ReflexBatch,
    ReflexEngine,
    ReflexQuestion,
)
from ..router import is_nonnegative_number
from ..verification import hash_input
from ._shared import (
    DATA_ORIGINS,
    DECISION_CAPABILITY,
    DECISION_VERIFIER_ID,
    DECISION_VERIFIER_VERSION,
    RECORD_SCHEMA_VERSION,
    REQUEST_SCHEMA_VERSION,
    _RECORD_FIELDS,
    _check_answers,
    _check_usage,
    _is_trimmed_nonempty,
    _question_payload,
)


@dataclass(frozen=True)
class DecisionRequest:
    """One typed-decision request, built before anything is called.

    The state age and the budget are part of the request because a decision is
    only meaningful against a snapshot and a deadline: both are inputs, not
    context a caller may add later.
    """

    request_id: str
    state: str
    questions: tuple[ReflexQuestion, ...]
    state_age_ms: float | None = None
    budget: DecisionBudget | None = None
    backend_id: str | None = None
    backend_version: str | None = None

    def __post_init__(self) -> None:
        if not _is_trimmed_nonempty(self.request_id):
            raise ValueError("request_id must be a nonempty, trimmed string.")
        if not isinstance(self.state, str):
            raise TypeError("state must be a string.")
        if isinstance(self.questions, (str, bytes)) or not isinstance(
            self.questions, Sequence
        ):
            raise TypeError("questions must be a sequence of ReflexQuestion.")
        questions = tuple(self.questions)
        object.__setattr__(self, "questions", questions)
        if not questions:
            raise ValueError("a request needs at least one question.")
        if not all(isinstance(question, ReflexQuestion) for question in questions):
            raise TypeError("questions must contain ReflexQuestion instances.")
        names = [question.name for question in questions]
        if len(set(names)) != len(names):
            raise ValueError("question names must be unique within a request.")
        if self.state_age_ms is not None and not is_nonnegative_number(
            self.state_age_ms
        ):
            raise ValueError(
                "state_age_ms must be null or a finite nonnegative number."
            )
        if self.budget is not None and not isinstance(self.budget, DecisionBudget):
            raise TypeError("budget must be a DecisionBudget instance or null.")
        pinned = (self.backend_id, self.backend_version)
        if any(value is not None for value in pinned):
            if not all(_is_trimmed_nonempty(value) for value in pinned):
                raise ValueError(
                    "a pinned backend needs both backend_id and backend_version; a "
                    "name without a version is not provenance."
                )

    def to_payload(self) -> dict[str, Any]:
        """Return the JSON-serialisable envelope a transport would send."""
        backend = None
        if self.backend_id is not None:
            backend = {
                "backend_id": self.backend_id,
                "backend_version": self.backend_version,
            }
        return {
            "schema_version": REQUEST_SCHEMA_VERSION,
            "request_id": self.request_id,
            "state": self.state,
            "state_age_ms": self.state_age_ms,
            "questions": [_question_payload(question) for question in self.questions],
            "backend": backend,
        }

    def fingerprint(self) -> str:
        """Return the hash a recorded response must carry to be replayed.

        The budget belongs to the identity even though it is not sent to the
        backend: a decision taken under a different deadline is a different
        commitment, and a record captured under another deadline must not be
        replayed as if it answered this request.
        """
        identity = self.to_payload()
        identity["budget"] = (
            None
            if self.budget is None
            else {
                "budget_ms": self.budget.budget_ms,
                "max_state_age_ms": self.budget.max_state_age_ms,
                "fallback_route_id": self.budget.fallback_route_id,
            }
        )
        return hash_input(identity)


@dataclass(frozen=True)
class DecisionRecord:
    """One captured decision response plus the provenance that replays it.

    latin_only is recorded because it changes the outcome: it is a property of
    the backend that produced the answer, not of the replay.
    """

    backend_id: str
    backend_version: str
    request_hash: str
    answers: Mapping[str, Mapping[str, Any]]
    latin_only: bool = False
    data_origin: str = "recorded"
    captured_at_ms: float | None = None
    usage: Mapping[str, Any] | None = None
    schema_version: int = RECORD_SCHEMA_VERSION

    def __post_init__(self) -> None:
        for name in ("backend_id", "backend_version"):
            if not _is_trimmed_nonempty(getattr(self, name)):
                raise ValueError(f"{name} must be a nonempty, trimmed string.")
        if (
            type(self.schema_version) is not int
            or self.schema_version != RECORD_SCHEMA_VERSION
        ):
            raise ValueError(
                f"Unsupported record schema_version; expected {RECORD_SCHEMA_VERSION}."
            )
        if (
            not isinstance(self.request_hash, str)
            or len(self.request_hash) != 64
            or any(
                character not in "0123456789abcdef" for character in self.request_hash
            )
        ):
            raise ValueError("request_hash must be 64 lowercase hexadecimal characters.")
        _check_answers(self.answers)
        if type(self.latin_only) is not bool:
            raise TypeError("latin_only must be a boolean.")
        if self.data_origin not in DATA_ORIGINS:
            raise ValueError(f"data_origin must be one of {list(DATA_ORIGINS)}.")
        if self.captured_at_ms is not None and not is_nonnegative_number(
            self.captured_at_ms
        ):
            raise ValueError("captured_at_ms must be null or a finite nonnegative number.")
        _check_usage(self.usage)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "backend_id": self.backend_id,
            "backend_version": self.backend_version,
            "latin_only": self.latin_only,
            "data_origin": self.data_origin,
            "request_hash": self.request_hash,
            "answers": {
                str(name): dict(answer) for name, answer in self.answers.items()
            },
            "captured_at_ms": self.captured_at_ms,
            "usage": None if self.usage is None else dict(self.usage),
        }

    @classmethod
    def from_dict(cls, record: Mapping[str, Any]) -> "DecisionRecord":
        """Read a record strictly: an unknown or missing field is refused."""
        if not isinstance(record, Mapping) or set(record) != _RECORD_FIELDS:
            raise ValueError(
                f"a decision record must contain exactly {sorted(_RECORD_FIELDS)}."
            )
        return cls(
            backend_id=record["backend_id"],
            backend_version=record["backend_version"],
            request_hash=record["request_hash"],
            answers=record["answers"],
            latin_only=record["latin_only"],
            data_origin=record["data_origin"],
            captured_at_ms=record["captured_at_ms"],
            usage=record["usage"],
            schema_version=record["schema_version"],
        )


@dataclass(frozen=True)
class DecisionReplay:
    """Outcome of replaying one recorded response, plus its timing verdict."""

    status: str
    detail_code: str
    record: DecisionRecord
    batch: ReflexBatch | None = None
    timing: TimingVerdict | None = None

    def __post_init__(self) -> None:
        if self.status not in (
            "ok",
            "request_mismatch",
            "backend_mismatch",
            "incomplete",
        ):
            raise ValueError(
                "status must be ok, request_mismatch, backend_mismatch or incomplete."
            )
        if self.status == "ok" and self.batch is None:
            raise ValueError("an ok replay must carry the evaluated batch.")
        if self.status != "ok" and self.batch is not None:
            raise ValueError("only an ok replay may carry a batch.")

    @property
    def performed(self) -> bool:
        """Return whether the record matched the request and yielded answers."""
        return self.status == "ok"

    @property
    def usable(self) -> bool:
        """Return whether the consumer may use the replayed decision."""
        if not self.performed:
            return False
        return self.timing is None or self.timing.usable


def replay_decision(
    record: DecisionRecord,
    request: DecisionRequest,
    *,
    calibration: Any = None,
    timing: DecisionTiming | None = None,
) -> DecisionReplay:
    """Replay a recorded response offline, refusing a record that does not fit.

    No model is called. A record that answers a different request, or came from
    a different backend version than the one the request pinned, is refused
    rather than reinterpreted.
    """
    if not isinstance(record, DecisionRecord):
        raise TypeError("record must be a DecisionRecord instance.")
    if not isinstance(request, DecisionRequest):
        raise TypeError("request must be a DecisionRequest instance.")
    if timing is not None:
        if not isinstance(timing, DecisionTiming):
            raise TypeError("timing must be a DecisionTiming instance or null.")
        if request.budget is None:
            raise ValueError("a timing verdict needs a declared budget on the request.")

    if record.request_hash != request.fingerprint():
        return DecisionReplay("request_mismatch", "request_hash_mismatch", record)
    if request.backend_id is not None and record.backend_id != request.backend_id:
        return DecisionReplay("backend_mismatch", "backend_id_mismatch", record)
    if (
        request.backend_version is not None
        and record.backend_version != request.backend_version
    ):
        return DecisionReplay("backend_mismatch", "backend_version_mismatch", record)

    engine = ReflexEngine(
        InjectedReflexBackend(
            answers={
                str(name): dict(answer) for name, answer in record.answers.items()
            },
            latin_only=record.latin_only,
        ), backend_id=record.backend_id, backend_version=record.backend_version,
    )
    try:
        batch = engine.evaluate(
            request.state, list(request.questions), calibration=calibration
        )
    except KeyError:
        return DecisionReplay("incomplete", "missing_answer", record)

    verdict = None
    if timing is not None and request.budget is not None:
        verdict = assess_decision_timing(request.budget, timing)
    return DecisionReplay("ok", "replayed", record, batch=batch, timing=verdict)


def decision_route_entry(
    *,
    estimated_cost: float | None,
    route_id: str = "route.decision.typed",
    estimated_latency_ms: float | None = None,
    confidence: float | None = None,
    risk_classes: Sequence[str] = ("low",),
    evidence_levels: Sequence[str] = ("normal",),
    localities: Sequence[str] = ("any", "local"),
    verifier_id: str = DECISION_VERIFIER_ID,
    verifier_version: str = DECISION_VERIFIER_VERSION,
) -> dict[str, Any]:
    """Build the manifest entry for this route, without inventing its estimates.

    estimated_cost has no default on purpose: a route's cost is a measured
    value or a declared estimate, never a guess made here. confidence stays None
    until the decision is calibrated on this repository's tasks.
    """
    return {
        "route_id": route_id,
        "capability_ids": [DECISION_CAPABILITY],
        "estimated_cost": estimated_cost,
        "estimated_latency_ms": estimated_latency_ms,
        "confidence": confidence,
        "constraints": {
            "risk_classes": list(risk_classes),
            "evidence_levels": list(evidence_levels),
            "localities": list(localities),
        },
        "verifier": {"verifier_id": verifier_id, "verifier_version": verifier_version},
    }
