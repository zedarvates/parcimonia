"""Shared constants, validation helpers and the option-set declaration.

Split out of the decision_adapter monolith: every decision mode and the
request/record envelope builds on these pieces, so they live here once.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from ..reflex import ReflexQuestion
from ..router import is_nonnegative_number


#: Options one call may offer, matching the reflex contract's cap.
SINGLE_STAGE_CHOICE_CAP = 20

#: Ceiling of the decision-model class this contract targets. Above it a
#: decision is refused instead of approximated by a third stage.
MAX_CHOICE_OPTIONS = 255

#: Capability this route provides. A consumer asks for a typed decision; it
#: never asks for "the Jev route".
DECISION_CAPABILITY = "decision.typed@1"

DECISION_VERIFIER_ID = "decision.two_stage"
DECISION_VERIFIER_VERSION = "1"

SCORED_VERIFIER_ID = "decision.scored"
SCORED_VERIFIER_VERSION = "1"

#: Schema conformance of one recorded response against the request it answers.
#: It says the answer is well formed, never that it is right.
SCHEMA_VERIFIER_ID = "decision.schema"
SCHEMA_VERIFIER_VERSION = "1"

REQUEST_SCHEMA_VERSION = 1
RECORD_SCHEMA_VERSION = 1

DECISION_RECORD_KIND = "decision_record"

DECIDED_SINGLE_STAGE = "single_stage_choice"
DECIDED_TWO_STAGE = "two_stage_composed"
UNDETERMINED_INCOMPLETE = "incomplete_stage"

DATA_ORIGINS = ("recorded", "fixture")
_USAGE_FIELDS = (
    "input_tokens_total",
    "output_tokens_total",
    "n_retries",
    "latency_ms",
)
_USAGE_INTEGER_FIELDS = ("input_tokens_total", "output_tokens_total", "n_retries")
_RECORD_FIELDS = frozenset(
    {
        "schema_version",
        "backend_id",
        "backend_version",
        "latin_only",
        "data_origin",
        "request_hash",
        "answers",
        "captured_at_ms",
        "usage",
    }
)
_QUESTION_RECORD_FIELDS = frozenset({"name", "instructions", "options", "criteria"})
_RECORD_RESPONSE_FIELDS = frozenset({"answers", "usage", "captured_at_ms"})


def _is_trimmed_nonempty(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip()


def _check_choice_labels(choices: Mapping[str, Any]) -> None:
    for name, chosen in choices.items():
        if not _is_trimmed_nonempty(name):
            raise ValueError("stage answer names must be nonempty, trimmed strings.")
        if not _is_trimmed_nonempty(chosen):
            raise ValueError(
                f"stage answer {name!r} must be a nonempty, trimmed option label."
            )


def _check_usage(usage: object) -> None:
    if usage is None:
        return
    if not isinstance(usage, Mapping):
        raise TypeError("usage must be a mapping or null.")
    unknown = sorted(str(key) for key in usage if str(key) not in _USAGE_FIELDS)
    if unknown:
        raise ValueError(
            f"usage carries unsupported field(s) {unknown}; expected any of "
            f"{list(_USAGE_FIELDS)}."
        )
    for key, value in usage.items():
        name = str(key)
        if name in _USAGE_INTEGER_FIELDS:
            if type(value) is not int or value < 0:
                raise ValueError(f"usage.{name} must be a nonnegative integer.")
        elif not is_nonnegative_number(value):
            raise ValueError("usage.latency_ms must be a finite nonnegative number.")


def _check_answers(answers: object) -> None:
    if not isinstance(answers, Mapping) or not answers:
        raise ValueError("answers must be a non-empty mapping of question to answer.")
    for name, answer in answers.items():
        if not _is_trimmed_nonempty(name):
            raise ValueError("answer keys must be nonempty, trimmed question names.")
        if not isinstance(answer, Mapping):
            raise TypeError(f"the answer for {name!r} must be a mapping.")


@dataclass(frozen=True)
class OptionSetQuestion:
    """A closed option set, which may be wider than one call can offer.

    This is not a second question type: it is the declaration a caller makes
    before the option set is cut into stages that the reflex contract accepts.
    """

    name: str
    instructions: str
    options: tuple[str, ...]
    criteria: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not _is_trimmed_nonempty(self.name):
            raise ValueError("name must be a nonempty, trimmed string.")
        if not _is_trimmed_nonempty(self.instructions):
            raise ValueError("instructions must be a nonempty, trimmed string.")
        if isinstance(self.options, (str, bytes)) or not isinstance(
            self.options, Sequence
        ):
            raise TypeError("options must be a sequence of option labels.")
        options = tuple(self.options)
        # Normalised so equality and hashing do not depend on the caller's
        # container, which matters when a fixture is compared to a plan.
        object.__setattr__(self, "options", options)
        if len(options) < 2:
            raise ValueError("an option set needs at least two options.")
        if len(options) > MAX_CHOICE_OPTIONS:
            raise ValueError(
                f"an option set is capped at {MAX_CHOICE_OPTIONS} options; above "
                "that the decision is refused instead of approximated."
            )
        seen: set[str] = set()
        for option in options:
            if not _is_trimmed_nonempty(option):
                raise ValueError("options must be nonempty, trimmed strings.")
            if option in seen:
                raise ValueError(f"options must not repeat {option!r}.")
            seen.add(option)
        if not isinstance(self.criteria, Mapping):
            raise TypeError("criteria must be a mapping of option to description.")
        unknown = sorted(str(key) for key in self.criteria if str(key) not in seen)
        if unknown:
            raise ValueError(f"criteria describe option(s) outside the set: {unknown}.")
        for key, value in self.criteria.items():
            if not _is_trimmed_nonempty(value):
                raise ValueError(
                    f"criteria[{key!r}] must be a nonempty, trimmed description."
                )

    @property
    def single_stage(self) -> bool:
        """Return whether one call can offer this whole option set."""
        return len(self.options) <= SINGLE_STAGE_CHOICE_CAP

    def to_record(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "instructions": self.instructions,
            "options": list(self.options),
            "criteria": {str(key): str(value) for key, value in self.criteria.items()},
        }


def _question_from_record(record: Any) -> OptionSetQuestion:
    if not isinstance(record, Mapping) or set(record) != _QUESTION_RECORD_FIELDS:
        raise ValueError(
            f"question must contain exactly {sorted(_QUESTION_RECORD_FIELDS)}."
        )
    options = record["options"]
    if not isinstance(options, list):
        raise ValueError("question.options must be a list.")
    criteria = record["criteria"]
    if criteria is None:
        criteria = {}
    if not isinstance(criteria, Mapping):
        raise ValueError("question.criteria must be a mapping or null.")
    return OptionSetQuestion(
        name=record["name"],
        instructions=record["instructions"],
        options=tuple(options),
        criteria={str(key): str(value) for key, value in criteria.items()},
    )


def _question_payload(question: ReflexQuestion) -> dict[str, Any]:
    criteria: Any
    if isinstance(question.criteria, Mapping):
        criteria = {str(key): str(value) for key, value in question.criteria.items()}
    elif isinstance(question.criteria, Sequence) and not isinstance(
        question.criteria, (str, bytes)
    ):
        criteria = [str(level) for level in question.criteria]
    else:
        criteria = None
    return {
        "name": question.name,
        "kind": question.kind.value,
        "instructions": question.instructions,
        "criteria": criteria,
    }
