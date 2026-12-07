from __future__ import annotations

import math
from typing import Any


def _valid_state(value: Any) -> bool:
    return isinstance(value, str) and value in {"success", "failure"}


def _conditions_errors(conditions: Any, label: str, known_ids: set[str], earlier_ids: set[str] | None = None) -> list[str]:
    errors: list[str] = []
    if conditions is None:
        return errors
    if not isinstance(conditions, list):
        return [f"{label} must be a list of {{function_id, state}} conditions"]
    for index, condition in enumerate(conditions):
        if not isinstance(condition, dict):
            errors.append(f"{label}[{index}] must be an object")
            continue
        function_id = condition.get("function_id")
        if not isinstance(function_id, str) or function_id not in known_ids:
            errors.append(f"{label}[{index}] references unknown function id: {function_id}")
        elif earlier_ids is not None and function_id not in earlier_ids:
            errors.append(f"{label}[{index}] must reference an earlier safety function")
        if not _valid_state(condition.get("state")):
            errors.append(f"{label}[{index}].state must be 'success' or 'failure'")
    return errors


def validate_scenario(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    init = data.get("initiating_event")
    if not isinstance(init, dict):
        errors.append("initiating_event must be an object")
    else:
        frequency = init.get("frequency_per_year")
        if isinstance(frequency, bool) or not isinstance(frequency, (int, float)) or not math.isfinite(frequency) or frequency < 0:
            errors.append("initiating_event.frequency_per_year must be a finite non-negative number")

    functions = data.get("safety_functions")
    if not isinstance(functions, list) or not functions:
        errors.append("safety_functions must be a non-empty list")
        functions = []
    ids: set[str] = set()
    ordered_ids: list[str] = []
    for i, fn in enumerate(functions):
        if not isinstance(fn, dict):
            errors.append(f"safety_functions[{i}] must be an object")
            continue
        fid = fn.get("id")
        if not isinstance(fid, str) or not fid:
            errors.append(f"safety_functions[{i}].id must be a non-empty string")
            continue
        if fid in ids:
            errors.append(f"duplicate safety function id: {fid}")
        ids.add(fid)
        ordered_ids.append(fid)
        order = fn.get("order", i + 1)
        if isinstance(order, bool) or not isinstance(order, int):
            errors.append(f"safety_functions[{i}].order must be an integer")
        p = fn.get("failure_probability_on_demand")
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not math.isfinite(p) or not 0 <= p <= 1:
            errors.append(f"safety_functions[{i}].failure_probability_on_demand must be a finite number between 0 and 1")

    # A function can apply unconditionally (omit applies_when or use an empty list),
    # or apply when any one of its condition clauses is satisfied. Each clause is
    # an AND of earlier function outcomes.
    earlier: set[str] = set()
    for fn in sorted((item for item in functions if isinstance(item, dict)), key=lambda item: item.get("order", functions.index(item) + 1)):
        if not isinstance(fn, dict) or not isinstance(fn.get("id"), str):
            continue
        clauses = fn.get("applies_when")
        if clauses is not None:
            if not isinstance(clauses, list):
                errors.append(f"safety function {fn['id']}.applies_when must be a list of condition clauses")
            else:
                for clause_index, clause in enumerate(clauses):
                    errors.extend(_conditions_errors(clause, f"safety function {fn['id']}.applies_when[{clause_index}]", ids, earlier))
        earlier.add(fn["id"])

    outcomes = data.get("outcomes")
    if not isinstance(outcomes, list) or not outcomes:
        errors.append("outcomes must be a non-empty list")
    else:
        names: set[str] = set()
        for index, outcome in enumerate(outcomes):
            if not isinstance(outcome, dict) or not isinstance(outcome.get("name"), str) or not outcome["name"].strip():
                errors.append(f"outcomes[{index}].name must be a non-empty string")
                continue
            if outcome["name"] in names:
                errors.append(f"duplicate outcome name: {outcome['name']}")
            names.add(outcome["name"])
            if not isinstance(outcome.get("unsafe"), bool):
                errors.append(f"outcomes[{index}].unsafe must be a boolean")

    classification = data.get("classification")
    if not isinstance(classification, dict):
        errors.append("classification.unsafe_branch_rules is required")
    else:
        rules = classification.get("unsafe_branch_rules")
        if not isinstance(rules, list) or not rules:
            errors.append("classification.unsafe_branch_rules must contain at least one rule")
        else:
            outcome_names = {o.get("name") for o in outcomes if isinstance(o, dict)} if isinstance(outcomes, list) else set()
            for index, rule in enumerate(rules):
                label = f"classification.unsafe_branch_rules[{index}]"
                if not isinstance(rule, dict):
                    errors.append(f"{label} must be an object")
                    continue
                outcome = rule.get("outcome")
                if outcome not in outcome_names:
                    errors.append(f"{label}.outcome must match a defined outcome")
                failed = rule.get("all_failed_functions", [])
                succeeded = rule.get("all_succeeded_functions", [])
                if not isinstance(failed, list) or any(fid not in ids for fid in failed):
                    errors.append(f"{label}.all_failed_functions must contain known function ids")
                if not isinstance(succeeded, list) or any(fid not in ids for fid in succeeded):
                    errors.append(f"{label}.all_succeeded_functions must contain known function ids")
                conditions = rule.get("when", [])
                errors.extend(_conditions_errors(conditions, f"{label}.when", ids))
                if not failed and not succeeded and not conditions:
                    errors.append(f"{label} must define at least one branch condition")
    return errors
