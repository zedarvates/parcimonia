"""The scored decision mode: per-option scores, then an explicit choice.

Split out of the decision_adapter monolith. Every option is scored by its
own boolean question, the highest-scoring options become finalists and
one explicit second-stage choice decides among them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..reflex import ReflexKind, ReflexQuestion
from ..router import is_nonnegative_number
from ._shared import (
    MAX_CHOICE_OPTIONS,
    OptionSetQuestion,
    SINGLE_STAGE_CHOICE_CAP,
    _is_trimmed_nonempty,
)


#: Policy knobs of the scored mode, declared rather than measured: how many
#: options the explicit second-stage choice is offered, and how many questions
#: one scoring call may carry.
DEFAULT_FINALISTS = 8
DEFAULT_QUESTIONS_PER_CALL = 64

DECIDED_SCORED = "scored_then_chosen"
UNDETERMINED_SCORES = "incomplete_scores"
UNDETERMINED_FINAL = "incomplete_final_choice"


def _rank_options(
    scores: Mapping[str, float], options: Sequence[str]
) -> tuple[str, ...]:
    """Rank options by score, breaking ties by declared order."""
    order = {option: index for index, option in enumerate(options)}
    return tuple(sorted(options, key=lambda option: (-scores[option], order[option])))


def _check_scores(scores: object, options: Sequence[str]) -> None:
    if not isinstance(scores, Mapping):
        raise TypeError("scores must be a mapping of option to score.")
    known = set(options)
    for option, value in scores.items():
        if option not in known:
            raise ValueError(
                f"a score for {option!r} refers to an option outside the declared set."
            )
        if not is_nonnegative_number(value) or value > 1.0:
            raise ValueError(
                f"the score for {option!r} must be a finite number in [0, 1]."
            )


@dataclass(frozen=True)
class ScoredPlan:
    """Independent per-option scoring, then one explicit choice.

    Every option gets its own boolean question, so a score is not conditioned on
    the other options of a batch and the resulting vector stays comparable
    across batches. The final choice is then asked over the highest-scoring
    options only, so the second stage never exceeds the choice cap.

    The second stage cannot be built before the scores exist, which is why a
    scored decision is two requests rather than one.
    """

    question_name: str
    options: tuple[str, ...]
    score_batches: tuple[tuple[str, ...], ...]
    finalists: int
    max_questions_per_call: int

    def __post_init__(self) -> None:
        if not _is_trimmed_nonempty(self.question_name):
            raise ValueError("question_name must be a nonempty, trimmed string.")
        if type(self.max_questions_per_call) is not int or not (
            1 <= self.max_questions_per_call <= MAX_CHOICE_OPTIONS
        ):
            raise ValueError(
                "max_questions_per_call must be an integer in "
                f"[1, {MAX_CHOICE_OPTIONS}]."
            )
        if not self.score_batches:
            raise ValueError("a scored plan needs at least one scoring batch.")
        flat = [option for batch in self.score_batches for option in batch]
        if sorted(flat) != sorted(self.options):
            raise ValueError(
                "score batches must partition the declared options exactly once."
            )
        for index, batch in enumerate(self.score_batches, start=1):
            if not 1 <= len(batch) <= self.max_questions_per_call:
                raise ValueError(
                    f"scoring batch {index} holds {len(batch)} option(s), above "
                    f"max_questions_per_call={self.max_questions_per_call}."
                )
        if type(self.finalists) is not int or not (
            2 <= self.finalists <= SINGLE_STAGE_CHOICE_CAP
        ):
            raise ValueError(
                f"finalists must be an integer in [2, {SINGLE_STAGE_CHOICE_CAP}]."
            )
        if self.finalists > len(self.options):
            raise ValueError(
                f"finalists={self.finalists} exceeds the {len(self.options)} "
                "declared options."
            )

    @property
    def total_options(self) -> int:
        return len(self.options)

    @property
    def score_calls(self) -> int:
        return len(self.score_batches)

    @property
    def stage_calls(self) -> int:
        """Return the scoring calls plus the explicit final choice."""
        return len(self.score_batches) + 1

    @property
    def batched_round_trips(self) -> int:
        """Return the round trips a batched transport needs.

        Every scoring batch shares one cached context, so all of them cost one
        round trip; the final question depends on their result and needs its own.
        A transport that cannot batch needs as many round trips as stage calls.
        """
        return 2

    @property
    def final_question_name(self) -> str:
        return f"{self.question_name}.final"

    def score_question_name(self, index: int) -> str:
        if type(index) is not int or not 1 <= index <= len(self.options):
            raise ValueError(
                f"option index must be an integer in [1, {len(self.options)}]."
            )
        return f"{self.question_name}.score.o{index}"

    def option_index(self, option: str) -> int:
        for index, candidate in enumerate(self.options, start=1):
            if candidate == option:
                return index
        raise ValueError(f"unknown option {option!r}.")

    def stage_question_names(self) -> tuple[str, ...]:
        """Return the scoring question names, then the final question name."""
        names = tuple(
            self.score_question_name(index)
            for index in range(1, len(self.options) + 1)
        )
        return names + (self.final_question_name,)

    def to_record(self) -> dict[str, Any]:
        return {
            "question_name": self.question_name,
            "total_options": self.total_options,
            "finalists": self.finalists,
            "score_calls": self.score_calls,
            "batched_round_trips": self.batched_round_trips,
        }


def plan_scored_stages(
    question: OptionSetQuestion,
    *,
    finalists: int = DEFAULT_FINALISTS,
    max_questions_per_call: int = DEFAULT_QUESTIONS_PER_CALL,
) -> ScoredPlan:
    """Plan independent scoring of every option, then one explicit choice."""
    if not isinstance(question, OptionSetQuestion):
        raise TypeError("question must be an OptionSetQuestion instance.")
    if type(finalists) is not int or not (2 <= finalists <= SINGLE_STAGE_CHOICE_CAP):
        raise ValueError(
            f"finalists must be an integer in [2, {SINGLE_STAGE_CHOICE_CAP}]."
        )
    if type(max_questions_per_call) is not int or not (
        1 <= max_questions_per_call <= MAX_CHOICE_OPTIONS
    ):
        raise ValueError(
            "max_questions_per_call must be an integer in "
            f"[1, {MAX_CHOICE_OPTIONS}]."
        )
    options = question.options
    if finalists > len(options):
        raise ValueError(
            f"finalists={finalists} exceeds the {len(options)} declared options."
        )
    size = min(max_questions_per_call, len(options))
    batches = tuple(
        options[start : start + size] for start in range(0, len(options), size)
    )
    return ScoredPlan(question.name, options, batches, finalists, size)


def scored_stage_questions(
    plan: ScoredPlan, question: OptionSetQuestion
) -> tuple[ReflexQuestion, ...]:
    """Build one boolean question per option, in declared order.

    These are the questions of the first request. The final choice is built from
    the scores by finalist_question, because its option set does not exist yet.
    """
    if not isinstance(question, OptionSetQuestion):
        raise TypeError("question must be an OptionSetQuestion instance.")
    if not isinstance(plan, ScoredPlan):
        raise TypeError("plan must be a ScoredPlan instance.")
    if plan.question_name != question.name or plan.options != question.options:
        raise ValueError("the plan was not built for this option set.")
    questions: list[ReflexQuestion] = []
    for option in question.options:
        index = plan.option_index(option)
        questions.append(
            ReflexQuestion(
                plan.score_question_name(index),
                ReflexKind.NOUL,
                f"{question.instructions} Does this option satisfy it: "
                f"{question.criteria.get(option, option)}?",
            )
        )
    return tuple(questions)


def finalist_question(
    question: OptionSetQuestion,
    plan: ScoredPlan,
    scores: Mapping[str, float],
) -> ReflexQuestion:
    """Build the explicit second-stage choice over the top-scoring options.

    An incomplete score vector is refused here rather than ranked with a missing
    value treated as zero.
    """
    if not isinstance(question, OptionSetQuestion):
        raise TypeError("question must be an OptionSetQuestion instance.")
    if not isinstance(plan, ScoredPlan):
        raise TypeError("plan must be a ScoredPlan instance.")
    if plan.question_name != question.name or plan.options != question.options:
        raise ValueError("the plan was not built for this option set.")
    _check_scores(scores, question.options)
    missing = [option for option in question.options if option not in scores]
    if missing:
        raise ValueError(
            f"the score vector is incomplete: {len(missing)} option(s) are not "
            "scored, and a missing score is never zero."
        )
    finalists = _rank_options(scores, question.options)[: plan.finalists]
    return ReflexQuestion(
        plan.final_question_name,
        ReflexKind.CHOICE,
        f"{question.instructions} Final choice among the {len(finalists)} "
        "highest-scoring options.",
        criteria={option: question.criteria.get(option, option) for option in finalists},
    )


@dataclass(frozen=True)
class ScoredDecision:
    """One decision taken by scoring every option, then choosing explicitly."""

    question_name: str
    determined: bool
    winner: str | None
    total_options: int
    score_calls: int
    scores: Mapping[str, float]
    finalists: tuple[str, ...]
    tie_at_cutoff: bool
    argmax_agrees: bool
    reason_code: str

    def __post_init__(self) -> None:
        if self.determined and self.winner is None:
            raise ValueError("a determined decision must name a winner.")
        if not self.determined and self.winner is not None:
            raise ValueError("an undetermined decision cannot name a winner.")

    def to_record(self) -> dict[str, Any]:
        return {
            "question_name": self.question_name,
            "determined": self.determined,
            "winner": self.winner,
            "total_options": self.total_options,
            "score_calls": self.score_calls,
            "scores": {str(key): value for key, value in self.scores.items()},
            "finalists": list(self.finalists),
            "tie_at_cutoff": self.tie_at_cutoff,
            "argmax_agrees": self.argmax_agrees,
            "reason_code": self.reason_code,
        }


def compose_scored(
    question: OptionSetQuestion,
    plan: ScoredPlan,
    scores: Mapping[str, float],
    final_choice: str | None = None,
) -> ScoredDecision:
    """Recombine a score vector and an explicit choice into one decision.

    A missing score makes the decision undetermined, and so does a missing
    explicit choice. A choice outside the declared options, or outside the
    recomputed finalists, raises: the second-stage question only offered the
    finalists, so a different answer is malformed rather than merely wrong.
    """
    if not isinstance(question, OptionSetQuestion):
        raise TypeError("question must be an OptionSetQuestion instance.")
    if not isinstance(plan, ScoredPlan):
        raise TypeError("plan must be a ScoredPlan instance.")
    if plan.question_name != question.name or plan.options != question.options:
        raise ValueError("the plan was not built for this option set.")
    _check_scores(scores, question.options)

    options = question.options
    missing = [option for option in options if option not in scores]
    ranked = (
        _rank_options({option: scores[option] for option in options}, options)
        if not missing
        else ()
    )
    finalists = ranked[: plan.finalists]
    scored = {str(key): float(value) for key, value in scores.items()}

    def undetermined(reason_code: str) -> ScoredDecision:
        return ScoredDecision(
            question_name=question.name,
            determined=False,
            winner=None,
            total_options=len(options),
            score_calls=plan.score_calls,
            scores=scored,
            finalists=tuple(finalists),
            tie_at_cutoff=False,
            argmax_agrees=False,
            reason_code=reason_code,
        )

    if missing:
        return undetermined(UNDETERMINED_SCORES)
    if final_choice is None:
        return undetermined(UNDETERMINED_FINAL)
    if final_choice not in options:
        raise ValueError(f"the chosen option {final_choice!r} was never declared.")
    if final_choice not in finalists:
        raise ValueError(
            f"the chosen option {final_choice!r} is not among the "
            f"{len(finalists)} scored finalists."
        )
    cutoff = scores[finalists[-1]]
    return ScoredDecision(
        question_name=question.name,
        determined=True,
        winner=final_choice,
        total_options=len(options),
        score_calls=plan.score_calls,
        scores=scored,
        finalists=tuple(finalists),
        tie_at_cutoff=any(
            scores[option] == cutoff for option in ranked[plan.finalists :]
        ),
        argmax_agrees=final_choice == finalists[0],
        reason_code=DECIDED_SCORED,
    )


def scored_payload(
    question: OptionSetQuestion,
    scores: Mapping[str, float],
    claimed_winner: str | None,
    *,
    finalists: int = DEFAULT_FINALISTS,
    max_questions_per_call: int = DEFAULT_QUESTIONS_PER_CALL,
) -> dict[str, Any]:
    """Build the payload the scored verifier expects."""
    if not isinstance(question, OptionSetQuestion):
        raise TypeError("question must be an OptionSetQuestion instance.")
    if not isinstance(scores, Mapping):
        raise TypeError("scores must be a mapping of option to score.")
    return {
        "question": question.to_record(),
        "finalists": finalists,
        "max_questions_per_call": max_questions_per_call,
        "scores": {str(option): value for option, value in scores.items()},
        "claimed_winner": claimed_winner,
    }
