from __future__ import annotations

from typing import Any

from .schema import validate_scenario


def _matches(conditions: list[dict[str, str]], states: dict[str, str]) -> bool:
    return all(states.get(item["function_id"]) == item["state"] for item in conditions)


def _applies(function: dict[str, Any], states: dict[str, str]) -> bool:
    clauses = function.get("applies_when")
    if clauses is None or clauses == []:
        return True
    return any(_matches(clause, states) for clause in clauses)


def _rule_matches(rule: dict[str, Any], states: dict[str, str]) -> bool:
    if not all(states.get(fid) == "failure" for fid in rule.get("all_failed_functions", [])):
        return False
    if not all(states.get(fid) == "success" for fid in rule.get("all_succeeded_functions", [])):
        return False
    return _matches(rule.get("when", []), states)


def calculate_event_tree(scenario: dict[str, Any]) -> dict[str, Any]:
    errors = validate_scenario(scenario)
    if errors:
        raise ValueError("Invalid scenario:\n- " + "\n- ".join(errors))

    frequency = float(scenario["initiating_event"]["frequency_per_year"])
    functions = sorted(scenario["safety_functions"], key=lambda fn: fn.get("order", 0))
    outcomes = scenario["outcomes"]
    outcome_by_name = {item["name"]: item for item in outcomes}
    rules = scenario["classification"]["unsafe_branch_rules"]

    # Each state carries only decisions that were actually reached. Functions
    # whose applicability condition is false are recorded as skipped and do not
    # split probability mass.
    partial_paths: list[dict[str, Any]] = [{"states": {}, "events": [], "probability": 1.0}]
    steps: list[dict[str, Any]] = []
    for step_number, function in enumerate(functions, start=1):
        next_paths: list[dict[str, Any]] = []
        p_fail = float(function["failure_probability_on_demand"])
        for path in partial_paths:
            if _applies(function, path["states"]):
                for state, conditional_probability in (("success", 1.0 - p_fail), ("failure", p_fail)):
                    states = {**path["states"], function["id"]: state}
                    next_paths.append({
                        "states": states,
                        "events": [*path["events"], {"function_id": function["id"], "function": function["name"], "state": state}],
                        "probability": path["probability"] * conditional_probability,
                    })
            else:
                next_paths.append({
                    "states": path["states"],
                    "events": [*path["events"], {"function_id": function["id"], "function": function["name"], "state": "not_applicable"}],
                    "probability": path["probability"],
                })
        partial_paths = next_paths
        steps.append({
            "step": step_number,
            "function": function["name"],
            "function_id": function["id"],
            "branches": [
                {
                    "events": path["events"],
                    "probability": path["probability"],
                    "frequency_per_year": path["probability"] * frequency,
                }
                for path in partial_paths
            ],
        })

    branches: list[dict[str, Any]] = []
    for path in partial_paths:
        matching_rules = [rule for rule in rules if _rule_matches(rule, path["states"])]
        matched_outcomes = list(dict.fromkeys(rule["outcome"] for rule in matching_rules))
        if len(matched_outcomes) > 1:
            raise ValueError("A terminal branch matches conflicting outcomes: " + ", ".join(matched_outcomes))
        if matched_outcomes:
            outcome_name = matched_outcomes[0]
        else:
            safe = next((item["name"] for item in outcomes if not item["unsafe"]), None)
            outcome_name = safe or "Unclassified"
        outcome = outcome_by_name.get(outcome_name, {"unsafe": False})
        branches.append({
            "events": path["events"],
            "states": path["states"],
            "outcome": outcome_name,
            "unsafe": bool(outcome["unsafe"]),
            "probability": path["probability"],
            "frequency_per_year": path["probability"] * frequency,
        })

    unsafe_frequency = sum(branch["frequency_per_year"] for branch in branches if branch["unsafe"])
    unsafe_probability = sum(branch["probability"] for branch in branches if branch["unsafe"])
    safe_frequency = sum(branch["frequency_per_year"] for branch in branches if not branch["unsafe"])
    return {
        "initiating_event": scenario["initiating_event"],
        "branch_count": len(branches),
        "steps": steps,
        "branches": branches,
        "unsafe_frequency_per_year": unsafe_frequency,
        "unsafe_probability_per_demand": unsafe_probability,
        "frequency_basis": scenario["initiating_event"].get("frequency_basis", "per_year"),
        "safe_frequency_per_year": safe_frequency,
        "probability_check": sum(branch["probability"] for branch in branches),
        "assumptions": scenario.get("assumptions", []),
    }
