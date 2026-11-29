"""Typed-decision routes, split by responsibility.

This sub-package holds what the decision_adapter monolith held:
the two-stage and scored decision modes, the request/record envelope,
capture and record files, and the deterministic verifiers. The
decision_adapter module remains the compatibility facade.
"""

from __future__ import annotations

from ._shared import (
    DECISION_CAPABILITY,
    DECISION_VERIFIER_ID,
    DECISION_VERIFIER_VERSION,
    MAX_CHOICE_OPTIONS,
    SCHEMA_VERIFIER_ID,
    SCHEMA_VERIFIER_VERSION,
    SCORED_VERIFIER_ID,
    SCORED_VERIFIER_VERSION,
    SINGLE_STAGE_CHOICE_CAP,
    OptionSetQuestion,
)
from .core import (
    DecisionRecord,
    DecisionReplay,
    DecisionRequest,
    decision_route_entry,
    replay_decision,
)
from .io import (
    DecisionCapture,
    capture_decision,
    read_decision_record,
    write_decision_record,
)
from .scored import (
    ScoredDecision,
    ScoredPlan,
    compose_scored,
    finalist_question,
    plan_scored_stages,
    scored_payload,
    scored_stage_questions,
)
from .two_stage import (
    TwoStageDecision,
    TwoStagePlan,
    compose_two_stage,
    plan_two_stage,
    stage_questions,
    two_stage_payload,
)
from .verifiers import (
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
