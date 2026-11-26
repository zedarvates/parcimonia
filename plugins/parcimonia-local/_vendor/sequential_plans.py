"""Consultative validation of declared sequential plans and resource limits."""

from __future__ import annotations

from .observation_review import _collection, _fields, _label
from .resources import DIMENSIONS, ResourceVector, pareto_front


SCHEMA = "parcimonia.sequential-plans/v1"
_RESOURCES = ("tokens", "vram_mb", "energy_joules")
_TIME_SCALE = {"ms": 1, "s": 1000, "min": 60_000}


def _amount(value, *, optional=False):
    if value is None and optional:
        return None
    if type(value) is not int or not 0 <= value <= 10**12:
        raise ValueError("Expected a bounded nonnegative integer quantity.")
    return value


def _duration(value):
    if value is None:
        return None
    _fields(value, ("amount", "unit"))
    unit = value["unit"]
    if not isinstance(unit, str) or unit not in _TIME_SCALE:
        raise ValueError("Duration unit must be ms, s or min.")
    return _amount(value["amount"]) * _TIME_SCALE[unit]


def _facts(value, *, observed=False):
    if not isinstance(value, dict) or len(value) > 128:
        raise ValueError("Expected a bounded object of conditions.")
    for key, state in value.items():
        _label(key)
        if type(state) is not bool and not (observed and state is None):
            raise ValueError("Conditions must be booleans or explicitly unknown observations.")
    return value


def _labels(values, maximum, *, nonempty=False):
    _collection(values, maximum, nonempty=nonempty)
    labels = [_label(value) for value in values]
    if len(labels) != len(set(labels)):
        raise ValueError("Duplicate identifier.")
    return labels


def _resources(value, *, duration):
    _fields(value, (*_RESOURCES, "duration") if duration else _RESOURCES)
    result = {key: _amount(value[key], optional=True) for key in _RESOURCES}
    if duration:
        result["latency_ms"] = _duration(value["duration"])
    return result


def _compare_conditions(required, state):
    return ([key for key, value in sorted(required.items()) if state.get(key) is not None and state[key] != value],
            [key for key in sorted(required) if state.get(key) is None])


def _assess(alternative, initial, goal, limits):
    _fields(alternative, ("id", "steps"))
    ident = _label(alternative["id"])
    steps = alternative["steps"]
    _collection(steps, 64, nonempty=True)
    for step in steps:
        _fields(step, ("id", "after", "requires", "effects", "duration", "resources"))
    identifiers = set(_labels([step["id"] for step in steps], 64))
    state, statuses, results = dict(initial), {}, []
    lower = dict.fromkeys(DIMENSIONS, 0)
    partial = set()
    for step in steps:
        step_id = step["id"]
        parents = _labels(step["after"], 64)
        if set(parents) - identifiers:
            raise ValueError("Dependency must reference a step in the same alternative.")
        resources = _resources(step["resources"], duration=False)
        resources["latency_ms"] = _duration(step["duration"])
        for key, value in resources.items():
            if value is None:
                partial.add(key)
            elif key == "vram_mb":
                lower[key] = max(lower[key], value)
            else:
                lower[key] += value

        effects = _facts(step["effects"])
        wrong, missing = _compare_conditions(_facts(step["requires"]), state)
        blocked_parents = [parent for parent in parents if statuses.get(parent) in (None, "blocked")]
        pending_parents = [parent for parent in parents if statuses.get(parent) == "unknown"]
        status = ("blocked" if wrong or blocked_parents else
                  "unknown" if missing or pending_parents else "consistent")
        if status == "consistent":
            state.update(effects)
        elif status == "unknown":
            state.update({key: None for key, value in effects.items() if state.get(key) is not value})
        statuses[step_id] = status
        results.append({"id": step_id, "status": status, "false_conditions": wrong,
                        "unknown_conditions": missing, "blocked_dependencies": blocked_parents,
                        "unknown_dependencies": pending_parents})

    estimates = {key: None if key in partial else value for key, value in lower.items()}
    exceeded = [key for key in DIMENSIONS if limits[key] is not None and lower[key] > limits[key]]
    unknown_limits = [key for key in DIMENSIONS if limits[key] is not None and key in partial and key not in exceeded]
    wrong, missing = _compare_conditions(goal, state)
    blocked = exceeded or wrong or "blocked" in statuses.values()
    unknown = unknown_limits or missing or "unknown" in statuses.values()
    return {"id": ident, "status": "blocked" if blocked else "unknown" if unknown else "consistent",
            "steps": results, "estimates": estimates, "known_lower_bounds": lower,
            "exceeded_limits": exceeded, "unknown_limits": unknown_limits,
            "false_goals": wrong, "unknown_goals": missing}


def review_sequential_plans(request: dict) -> dict:
    """Check fixed sequences, then compare only eligible fully declared estimates."""
    _fields(request, ("schema", "task_id", "initial", "goal", "limits", "compare_on", "preferences", "alternatives"))
    if request["schema"] != SCHEMA:
        raise ValueError("Unsupported sequential plan schema.")
    task = _label(request["task_id"])
    initial = _facts(request["initial"], observed=True)
    goal = _facts(request["goal"])
    if not goal:
        raise ValueError("A shared goal is required.")
    limits = _resources(request["limits"], duration=True)
    axes = _labels(request["compare_on"], len(DIMENSIONS), nonempty=True)
    preferences = _labels(request["preferences"], len(DIMENSIONS))
    if set(axes) - set(DIMENSIONS) or set(preferences) - set(axes):
        raise ValueError("Comparison and preference dimensions do not match the selected resource axes.")
    alternatives = request["alternatives"]
    _collection(alternatives, 32, nonempty=True)
    reports = [_assess(item, initial, goal, limits) for item in alternatives]
    _labels([row["id"] for row in reports], 32)

    vectors = {}
    incomparable = []
    for row in reports:
        if row["status"] == "consistent":
            values = {key: row["estimates"][key] for key in axes}
            if any(value is None for value in values.values()):
                incomparable.append(row["id"])
            else:
                vectors[row["id"]] = ResourceVector(**values)
    front = pareto_front(vectors)
    ordered = sorted(front, key=lambda ident: tuple(getattr(vectors[ident], key) for key in preferences))
    return {"schema": "parcimonia.sequential-plan-review/v1", "task_id": task,
            "alternatives": reports, "compare_on": axes, "preferences": preferences,
            "front": list(front), "preference_order": ordered if preferences else [],
            "incomparable": sorted(incomparable), "auto_act_allowed": False}
