"""The two-stage decision mode: balanced option groups, then a final.

Split out of the decision_adapter monolith. One wide option set is cut
into model-sized groups, answered stage by stage and recomposed
deterministically into a single decision or an explicit abstention.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..reflex import ReflexKind, ReflexQuestion
from ._shared import (
    DECIDED_SINGLE_STAGE,
    DECIDED_TWO_STAGE,
    OptionSetQuestion,
    SINGLE_STAGE_CHOICE_CAP,
    UNDETERMINED_INCOMPLETE,
    _check_choice_labels,
    _is_trimmed_nonempty,
)


@dataclass(frozen=True)
class TwoStagePlan:
    """A deterministic cut of one option set into model-sized stages."""

    question_name: str
    options: tuple[str, ...]
    groups: tuple[tuple[str, ...], ...]
    max_stage_options: int

    def __post_init__(self) -> None:
        if not _is_trimmed_nonempty(self.question_name):
            raise ValueError("question_name must be a nonempty, trimmed string.")
        if type(self.max_stage_options) is not int or not (
            2 <= self.max_stage_options <= SINGLE_STAGE_CHOICE_CAP
        ):
            raise ValueError(
                f"max_stage_options must be an integer in [2, {SINGLE_STAGE_CHOICE_CAP}]."
            )
        if not self.groups:
            raise ValueError("a plan needs at least one group.")
        flat = [option for group in self.groups for option in group]
        if sorted(flat) != sorted(self.options):
            raise ValueError("groups must partition the declared options exactly once.")
        for index, group in enumerate(self.groups, start=1):
            if len(group) < 2:
                raise ValueError(
                    f"group {index} holds {len(group)} option(s); a stage question "
                    "needs at least two."
                )
            if len(group) > self.max_stage_options:
                raise ValueError(
                    f"group {index} holds {len(group)} option(s), above "
                    f"max_stage_options={self.max_stage_options}."
                )
        if len(self.groups) > 1 and len(self.groups) > SINGLE_STAGE_CHOICE_CAP:
            raise ValueError(
                f"{len(self.groups)} groups would need a second stage above the "
                f"cap of {SINGLE_STAGE_CHOICE_CAP} candidates."
            )

    @property
    def decomposed(self) -> bool:
        """Return whether this plan needs a second stage."""
        return len(self.groups) > 1

    @property
    def stages(self) -> int:
        return 2 if self.decomposed else 1

    @property
    def total_options(self) -> int:
        return len(self.options)

    @property
    def final_question_name(self) -> str:
        return f"{self.question_name}.stage2"

    @property
    def final_stage_options(self) -> tuple[str, ...]:
        return tuple(f"g{index}" for index in range(1, len(self.groups) + 1))

    def group_question_name(self, index: int) -> str:
        if type(index) is not int or not 1 <= index <= len(self.groups):
            raise ValueError(
                f"group index must be an integer in [1, {len(self.groups)}]."
            )
        return f"{self.question_name}.stage1.g{index}"

    def stage_question_names(self) -> tuple[str, ...]:
        """Return the stage question names in evaluation order."""
        if not self.decomposed:
            return (self.question_name,)
        names = tuple(
            self.group_question_name(index)
            for index in range(1, len(self.groups) + 1)
        )
        return names + (self.final_question_name,)

    @property
    def stage_calls(self) -> int:
        """Return how many stage questions one decision needs."""
        return len(self.stage_question_names())

    @property
    def batched_round_trips(self) -> int:
        """Return the round trips a batched transport needs.

        Group questions share the state, so a transport that scores them from
        one cached context answers all of them in a single round trip; only the
        final question needs another. A transport that cannot batch needs as
        many round trips as there are stage calls.
        """
        return 2 if self.decomposed else 1

    def to_record(self) -> dict[str, Any]:
        return {
            "question_name": self.question_name,
            "total_options": self.total_options,
            "stages": self.stages,
            "groups": [list(group) for group in self.groups],
        }


def plan_two_stage(
    question: OptionSetQuestion,
    *,
    max_stage_options: int = SINGLE_STAGE_CHOICE_CAP,
) -> TwoStagePlan:
    """Cut one option set into balanced groups that respect the per-call cap.

    Groups are balanced rather than filled to the cap, so a remainder never
    produces a one-option group, which is not a valid choice question.
    """
    if not isinstance(question, OptionSetQuestion):
        raise TypeError("question must be an OptionSetQuestion instance.")
    if type(max_stage_options) is not int or not (
        2 <= max_stage_options <= SINGLE_STAGE_CHOICE_CAP
    ):
        raise ValueError(
            f"max_stage_options must be an integer in [2, {SINGLE_STAGE_CHOICE_CAP}]."
        )
    options = question.options
    if len(options) <= max_stage_options:
        return TwoStagePlan(question.name, options, (options,), max_stage_options)

    count = -(-len(options) // max_stage_options)
    if count > SINGLE_STAGE_CHOICE_CAP:
        raise ValueError(
            f"{len(options)} options in stages of at most {max_stage_options} need "
            f"{count} second-stage candidates, above the cap of "
            f"{SINGLE_STAGE_CHOICE_CAP}: raise max_stage_options or shorten the "
            "option set."
        )
    base, extra = divmod(len(options), count)
    groups: list[tuple[str, ...]] = []
    cursor = 0
    for index in range(count):
        size = base + (1 if index < extra else 0)
        groups.append(options[cursor : cursor + size])
        cursor += size
    return TwoStagePlan(question.name, options, tuple(groups), max_stage_options)


def _stage_criteria(
    question: OptionSetQuestion, options: Sequence[str]
) -> dict[str, str]:
    return {option: question.criteria.get(option, option) for option in options}


def stage_questions(
    plan: TwoStagePlan, question: OptionSetQuestion
) -> tuple[ReflexQuestion, ...]:
    """Build the reflex questions one plan implies, each within the cap."""
    if not isinstance(question, OptionSetQuestion):
        raise TypeError("question must be an OptionSetQuestion instance.")
    if not isinstance(plan, TwoStagePlan):
        raise TypeError("plan must be a TwoStagePlan instance.")
    if plan.question_name != question.name or plan.options != question.options:
        raise ValueError("the plan was not built for this option set.")
    if not plan.decomposed:
        return (
            ReflexQuestion(
                question.name,
                ReflexKind.CHOICE,
                question.instructions,
                criteria=_stage_criteria(question, question.options),
            ),
        )
    questions: list[ReflexQuestion] = []
    for index, group in enumerate(plan.groups, start=1):
        questions.append(
            ReflexQuestion(
                plan.group_question_name(index),
                ReflexKind.CHOICE,
                f"{question.instructions} Group {index} of {len(plan.groups)}: "
                "pick the best option in this group.",
                criteria=_stage_criteria(question, group),
            )
        )
    questions.append(
        ReflexQuestion(
            plan.final_question_name,
            ReflexKind.CHOICE,
            f"{question.instructions} Final choice among {len(plan.groups)} "
            "group winners.",
            criteria={
                f"g{index}": f"winner of group {index}: " + ", ".join(group)
                for index, group in enumerate(plan.groups, start=1)
            },
        )
    )
    return tuple(questions)


@dataclass(frozen=True)
class TwoStageDecision:
    """One recomposed decision, or an explicit abstention."""

    question_name: str
    determined: bool
    winner: str | None
    total_options: int
    stages: int
    group_choices: Mapping[str, str]
    final_choice: str | None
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
            "stages": self.stages,
            "group_choices": dict(self.group_choices),
            "final_choice": self.final_choice,
            "reason_code": self.reason_code,
        }


def compose_two_stage(
    question: OptionSetQuestion,
    plan: TwoStagePlan,
    choices: Mapping[str, str],
) -> TwoStageDecision:
    """Recombine stage answers into one decision, or abstain.

    A missing stage answer makes the decision undetermined: an unanswered
    question is not a zero score and not a default option. An answer outside
    the declared option set raises, because that is a malformed answer rather
    than an incomplete one.
    """
    if not isinstance(question, OptionSetQuestion):
        raise TypeError("question must be an OptionSetQuestion instance.")
    if not isinstance(plan, TwoStagePlan):
        raise TypeError("plan must be a TwoStagePlan instance.")
    if not isinstance(choices, Mapping):
        raise TypeError("choices must be a mapping of stage question name to option.")
    if plan.question_name != question.name or plan.options != question.options:
        raise ValueError("the plan was not built for this option set.")
    _check_choice_labels(choices)

    def undetermined(group_choices: Mapping[str, str]) -> TwoStageDecision:
        return TwoStageDecision(
            question_name=question.name,
            determined=False,
            winner=None,
            total_options=len(question.options),
            stages=plan.stages,
            group_choices=dict(group_choices),
            final_choice=None,
            reason_code=UNDETERMINED_INCOMPLETE,
        )

    if not plan.decomposed:
        chosen = choices.get(question.name)
        if chosen is None:
            return undetermined({})
        if chosen not in question.options:
            raise ValueError(
                f"stage answer {chosen!r} is not in the declared option set."
            )
        return TwoStageDecision(
            question_name=question.name,
            determined=True,
            winner=chosen,
            total_options=len(question.options),
            stages=1,
            group_choices={"g1": chosen},
            final_choice=None,
            reason_code=DECIDED_SINGLE_STAGE,
        )

    group_choices: dict[str, str] = {}
    for index, group in enumerate(plan.groups, start=1):
        chosen = choices.get(plan.group_question_name(index))
        if chosen is None:
            return undetermined(group_choices)
        if chosen not in group:
            raise ValueError(f"stage answer {chosen!r} is not in group g{index}.")
        group_choices[f"g{index}"] = chosen

    final_choice = choices.get(plan.final_question_name)
    if final_choice is None:
        return undetermined(group_choices)
    if final_choice not in plan.final_stage_options:
        raise ValueError(
            f"final answer {final_choice!r} is not one of "
            f"{list(plan.final_stage_options)}."
        )
    return TwoStageDecision(
        question_name=question.name,
        determined=True,
        winner=group_choices[final_choice],
        total_options=len(question.options),
        stages=2,
        group_choices=group_choices,
        final_choice=final_choice,
        reason_code=DECIDED_TWO_STAGE,
    )


def two_stage_payload(
    question: OptionSetQuestion,
    choices: Mapping[str, str],
    claimed_winner: str | None,
    *,
    max_stage_options: int = SINGLE_STAGE_CHOICE_CAP,
) -> dict[str, Any]:
    """Build the payload the two-stage verifier expects."""
    if not isinstance(question, OptionSetQuestion):
        raise TypeError("question must be an OptionSetQuestion instance.")
    if not isinstance(choices, Mapping):
        raise TypeError("choices must be a mapping of stage question name to option.")
    return {
        "question": question.to_record(),
        "max_stage_options": max_stage_options,
        "choices": {str(name): str(choice) for name, choice in choices.items()},
        "claimed_winner": claimed_winner,
    }
