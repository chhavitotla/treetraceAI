"""Transparent validation references based on Chapter 11 of Crowl and Louvar."""

from __future__ import annotations

from .engine import calculate_event_tree


TEXTBOOK_CASES = [
    {
        "name": "Chapter 11 Figure 11-9 - loss of cooling",
        "reference": "Worked event-tree example; unsafe frequency 0.025 occurrences/year.",
        "scenario": {
            "initiating_event": {"name": "Loss of cooling", "frequency_per_year": 1.0},
            "safety_functions": [
                {"id": "alarm", "name": "High-temperature alarm", "failure_probability_on_demand": 0.01},
                {"id": "notice", "name": "Operator notices high temperature", "failure_probability_on_demand": 0.25, "applies_when": [[{"function_id": "alarm", "state": "failure"}]]},
                {"id": "restart", "name": "Operator reestablishes cooling", "failure_probability_on_demand": 0.25},
                {"id": "shutdown", "name": "Operator shuts down reactor", "failure_probability_on_demand": 0.10},
            ],
            "outcomes": [{"name": "safe branch", "unsafe": False}, {"name": "runaway", "unsafe": True}],
            "classification": {"unsafe_branch_rules": [{"outcome": "runaway", "all_failed_functions": ["restart", "shutdown"]}]},
            "assumptions": ["Independent safety-function demands."],
        },
        "expected": 0.025,
        "tolerance": 0.000000000001,
    },
    {
        "name": "Chapter 11 Figure 11-11 - added automatic shutdown",
        "reference": "Worked event-tree example; unsafe frequency 0.00025 occurrences/year.",
        "scenario": {
            "initiating_event": {"name": "Loss of cooling", "frequency_per_year": 1.0},
            "safety_functions": [
                {"id": "alarm", "name": "High-temperature alarm", "failure_probability_on_demand": 0.01},
                {"id": "notice", "name": "Operator notices high temperature", "failure_probability_on_demand": 0.25, "applies_when": [[{"function_id": "alarm", "state": "failure"}]]},
                {"id": "restart", "name": "Operator reestablishes cooling", "failure_probability_on_demand": 0.25},
                {"id": "automatic_shutdown", "name": "High-temperature automatic shutdown", "failure_probability_on_demand": 0.01},
                {"id": "shutdown", "name": "Operator shuts down reactor", "failure_probability_on_demand": 0.10},
            ],
            "outcomes": [{"name": "safe branch", "unsafe": False}, {"name": "runaway", "unsafe": True}],
            "classification": {"unsafe_branch_rules": [{"outcome": "runaway", "all_failed_functions": ["restart", "automatic_shutdown", "shutdown"]}]},
            "assumptions": ["Safety functions and PFDs follow Figure 11-11; the routine operator-notice branch is bypassed when the alarm succeeds."],
        },
        "expected": 0.00025,
        "tolerance": 0.000001,
    },
    {
        "name": "Chapter 11 Problem 11-2(a) - storage tank overflow (derived reference)",
        "reference": "Exercise provides 4/year initiating frequency and PFDs 0.01, 0.1, and 0.01; 0.00004/year is derived from their product, not printed as a worked answer.",
        "scenario": {
            "initiating_event": {"name": "Failure of level indicator", "frequency_per_year": 4.0},
            "safety_functions": [
                {"id": "alarm", "name": "High-level alarm", "failure_probability_on_demand": 0.01},
                {"id": "operator", "name": "Operator stops flow", "failure_probability_on_demand": 0.10},
                {"id": "shutdown", "name": "High-level switch shutdown system", "failure_probability_on_demand": 0.01},
            ],
            "outcomes": [{"name": "no overflow", "unsafe": False}, {"name": "storage tank overflow", "unsafe": True}],
            "classification": {"unsafe_branch_rules": [{"outcome": "storage tank overflow", "all_failed_functions": ["alarm", "operator", "shutdown"]}]},
            "assumptions": ["Independent protection failures."],
        },
        "expected": 0.00004,
        "tolerance": 0.000001,
    },
]

TEXTBOOK_SCENARIO = TEXTBOOK_CASES[0]["scenario"]


def run_all_textbook_validations() -> dict[str, object]:
    results = []
    for case in TEXTBOOK_CASES:
        calculated = calculate_event_tree(case["scenario"])["unsafe_frequency_per_year"]
        difference = calculated - case["expected"]
        results.append({
            "case": case["name"],
            "reference": case["reference"],
            "expected": case["expected"],
            "calculated": calculated,
            "difference": difference,
            "passes": abs(difference) <= case["tolerance"],
        })
    return {"validation_type": "regression only; no cases are sent to Ollama", "cases": results, "all_pass": all(item["passes"] for item in results)}


def run_textbook_validation() -> dict[str, object]:
    """Backward-compatible single-case validation entry point."""
    return run_all_textbook_validations()
