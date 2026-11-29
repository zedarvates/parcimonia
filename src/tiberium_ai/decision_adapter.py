"""Typed-decision routes: how one is asked, decomposed, replayed and verified.

Parcimonia's reflex contract already fixes the shape of a decision: a state
plus typed questions yields choice, score or noul values with probabilities.
A route built on a decision model still needs three pieces before a real call
is worth making, and this module supplies them without making that call:

* an option set whose cardinality may exceed one call's option cap, split into
  balanced stages that respect the cap and recomposed deterministically
* a request envelope, a recorded response and the provenance that replays it,
  so one authorized call becomes evidence instead of a demonstration
* a route manifest entry and a deterministic verifier that recomputes the
  composed decision rather than trusting the caller's claim

No decision-model code is vendored, no weights are loaded and no network call
is made: the transport is injected, as in the WebBrain adapter, and its absence
is a typed unavailable capture rather than an exception.

Non-goals, stated because they bound what a result here can mean: no training,
no calibration, and no claim that a decomposed decision equals one wide call.
The composition chooses within each declared group and then among the winning
groups, so a group's winner can still be wrong; per-option independent scoring
is left unimplemented on purpose.
"""

from __future__ import annotations

# Compatibility facade: the implementation lives in the decisions
# sub-package. Every name the monolithic module exposed -- public and
# private -- is re-exported below so no existing import breaks.

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .decision_clock import (
    DecisionBudget,
    DecisionTiming,
    TimingVerdict,
    assess_decision_timing,
)
from .reflex import (
    InjectedReflexBackend,
    ReflexBatch,
    ReflexEngine,
    ReflexKind,
    ReflexQuestion,
)
from .router import is_nonnegative_number
from .verification import VerifierRegistry, hash_input
from .decisions._shared import (
    DATA_ORIGINS,
    DECIDED_SINGLE_STAGE,
    DECIDED_TWO_STAGE,
    DECISION_CAPABILITY,
    DECISION_RECORD_KIND,
    DECISION_VERIFIER_ID,
    DECISION_VERIFIER_VERSION,
    MAX_CHOICE_OPTIONS,
    RECORD_SCHEMA_VERSION,
    REQUEST_SCHEMA_VERSION,
    SCHEMA_VERIFIER_ID,
    SCHEMA_VERIFIER_VERSION,
    SCORED_VERIFIER_ID,
    SCORED_VERIFIER_VERSION,
    SINGLE_STAGE_CHOICE_CAP,
    UNDETERMINED_INCOMPLETE,
    OptionSetQuestion,
    _QUESTION_RECORD_FIELDS,
    _RECORD_FIELDS,
    _RECORD_RESPONSE_FIELDS,
    _USAGE_FIELDS,
    _USAGE_INTEGER_FIELDS,
    _check_answers,
    _check_choice_labels,
    _check_usage,
    _is_trimmed_nonempty,
    _question_from_record,
    _question_payload,
)
from .decisions.core import (
    DecisionRecord,
    DecisionReplay,
    DecisionRequest,
    decision_route_entry,
    replay_decision,
)
from .decisions.io import (
    DecisionCapture,
    _record_from_response,
    _reject_constant,
    _reject_duplicate_keys,
    capture_decision,
    read_decision_record,
    write_decision_record,
)
from .decisions.scored import (
    DECIDED_SCORED,
    DEFAULT_FINALISTS,
    DEFAULT_QUESTIONS_PER_CALL,
    UNDETERMINED_FINAL,
    UNDETERMINED_SCORES,
    ScoredDecision,
    ScoredPlan,
    _check_scores,
    _rank_options,
    compose_scored,
    finalist_question,
    plan_scored_stages,
    scored_payload,
    scored_stage_questions,
)
from .decisions.two_stage import (
    TwoStageDecision,
    TwoStagePlan,
    _stage_criteria,
    compose_two_stage,
    plan_two_stage,
    stage_questions,
    two_stage_payload,
)
from .decisions.verifiers import (
    _REQUEST_PAYLOAD_FIELDS,
    _reflex_question_from_payload,
    _request_from_payload,
    register_decision_verifiers,
    schema_payload,
    schema_verifier,
    scored_verifier,
    two_stage_verifier,
)

__all__ = [
    "DECISION_CAPABILITY",
    "DECISION_VERIFIER_ID",
    "DECISION_VERIFIER_VERSION",
    "MAX_CHOICE_OPTIONS",
    "SCHEMA_VERIFIER_ID",
    "SCHEMA_VERIFIER_VERSION",
    "SCORED_VERIFIER_ID",
    "SCORED_VERIFIER_VERSION",
    "SINGLE_STAGE_CHOICE_CAP",
    "DecisionCapture",
    "DecisionRecord",
    "DecisionReplay",
    "DecisionRequest",
    "OptionSetQuestion",
    "ScoredDecision",
    "ScoredPlan",
    "TwoStageDecision",
    "TwoStagePlan",
    "capture_decision",
    "compose_two_stage",
    "compose_scored",
    "decision_route_entry",
    "plan_scored_stages",
    "plan_two_stage",
    "read_decision_record",
    "register_decision_verifiers",
    "replay_decision",
    "schema_payload",
    "schema_verifier",
    "scored_payload",
    "scored_verifier",
    "scored_stage_questions",
    "stage_questions",
    "two_stage_payload",
    "two_stage_verifier",
    "write_decision_record",
]
