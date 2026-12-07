from fyp_eta.ollama_adapter import normalize_extraction
from fyp_eta.engine import calculate_event_tree


def test_explicit_probabilities_are_recovered_when_model_leaves_them_blank():
    text = (
        "Cooling fails once per year. The alarm fails on demand with probability 0.01. "
        "The operator fails to notice with probability 0.25. "
        "The operator fails to restore cooling with probability 0.25. "
        "The shutdown fails with probability 0.10."
    )
    result = normalize_extraction(
        {
            "initiating_event": {"name": "Cooling failure", "frequency_per_year": None},
            "safety_functions": [
                {"name": "Alarm", "failure_probability_on_demand": None},
                {"name": "Notice", "failure_probability_on_demand": None},
                {"name": "Restore", "failure_probability_on_demand": None},
                {"name": "Shutdown", "failure_probability_on_demand": None},
            ],
        },
        text,
    )
    assert [f["failure_probability_on_demand"] for f in result["safety_functions"]] == [0.01, 0.25, 0.25, 0.1]
    assert result["initiating_event"]["frequency_per_year"] == 1.0


def test_explicit_pfds_override_guesses_and_consequences_are_not_functions():
    text = (
        "Loss of cooling occurs once per year. The high-temperature alarm PFD is 0.01. "
        "If the alarm fails, the operator notices high temperature 3 out of 4 times (PFD 0.25). "
        "The operator restores cooling successfully 3 out of 4 times (PFD 0.25). "
        "If cooling is not restored, the operator shuts down the reactor successfully "
        "9 out of 10 times (PFD 0.10). Runaway occurs if restoring cooling and shutdown both fail."
    )
    result = normalize_extraction(
        {
            "initiating_event": {"name": "Loss of cooling", "frequency_per_year": 1},
            "safety_functions": [
                {"id": "alarm", "name": "High-temperature alarm", "failure_probability_on_demand": 0.01},
                {"id": "notice", "name": "Operator notice of high temperature", "failure_probability_on_demand": 0.75},
                {
                    "id": "restore",
                    "name": "Operator restoration of cooling",
                    "failure_probability_on_demand": 0.25,
                    "applies_when": [[{"function_id": "notice", "state": "success"}]],
                },
                {"id": "shutdown", "name": "Operator shutdown", "failure_probability_on_demand": 0.25},
                {"id": "runaway", "name": "Runaway", "failure_probability_on_demand": 0.10},
            ],
            "outcomes": [{"name": "Runaway", "unsafe": True}],
            "classification": {
                "unsafe_branch_rules": [{
                    "outcome": "Runaway",
                    "all_failed_functions": ["restore", "shutdown", "runaway"],
                }]
            },
            "uncertainties": ["High-temperature alarm PFD is unclear"],
        },
        text,
    )

    assert [fn["failure_probability_on_demand"] for fn in result["safety_functions"]] == [0.01, 0.25, 0.25, 0.10]
    assert [fn["name"] for fn in result["safety_functions"]][-1] == "Operator shutdown"
    assert result["uncertainties"] == []
    assert result["classification"]["unsafe_branch_rules"][0]["all_failed_functions"] == ["restore", "shutdown"]
    functions = {fn["id"]: fn for fn in result["safety_functions"]}
    assert functions["notice"]["applies_when"] == [[{"function_id": "alarm", "state": "failure"}]]
    assert functions["shutdown"]["applies_when"] == [[{"function_id": "restore", "state": "failure"}]]
    analysis = calculate_event_tree(result)
    assert analysis["unsafe_frequency_per_year"] == 0.025
    assert abs(analysis["probability_check"] - 1.0) < 1e-12


def test_pfds_recovered_when_model_mislabels_terminal_outcome_as_a_function():
    text = (
        "Loss of cooling occurs once per year. High-Temperature Alarm PFD for this layer is 0.01. "
        "If the alarm fails, Operator Notice of Alarm has a PFD of 0.25. "
        "The operator restores cooling successfully 3 of 4 times (PFD 0.25). "
        "If cooling is not restored, Shutdown Procedure PFD is 0.10. "
        "Runaway occurs if Cooling Restoration and Shutdown Procedure both fail."
    )
    result = normalize_extraction(
        {
            "initiating_event": {"name": "Loss of Cooling", "frequency_per_year": None},
            "safety_functions": [
                {
                    "id": "ALARM-1",
                    "name": "High-Temperature Alarm",
                    "failure_probability_on_demand": None,
                    # Mirror the impossible dependency shown in the screenshot:
                    # the first layer cannot depend on the later operator layer.
                    "applies_when": [[{"function_id": "OP-1", "state": "failure"}]],
                },
                {"id": "OP-1", "name": "Operator Notice of Alarm", "failure_probability_on_demand": None},
                {"id": "COOL-1", "name": "Cooling Restoration", "failure_probability_on_demand": None},
                {"id": "SHUT-1", "name": "Shutdown Procedure", "failure_probability_on_demand": None},
                {"id": "RUN-1", "name": "Runaway", "failure_probability_on_demand": None},
            ],
            "outcomes": [{"name": "Loss of Cooling", "unsafe": True}],
            "classification": {"unsafe_branch_rules": [{
                "outcome": "Loss of Cooling",
                "all_failed_functions": ["ALARM-1", "COOL-1", "SHUT-1", "RUN-1"],
            }]},
            "uncertainties": ["PFD values could not be extracted"],
        },
        text,
    )

    assert [fn["failure_probability_on_demand"] for fn in result["safety_functions"]] == [0.01, 0.25, 0.25, 0.10]
    assert [outcome["name"] for outcome in result["outcomes"]] == ["Runaway"]
    assert result["classification"]["unsafe_branch_rules"][0]["outcome"] == "Runaway"
    assert "RUN-1" not in result["classification"]["unsafe_branch_rules"][0]["all_failed_functions"]
    functions = {fn["id"]: fn for fn in result["safety_functions"]}
    assert functions["ALARM-1"]["applies_when"] == []
    assert any("first protection function" in item for item in result["assumptions"])
    assert result["uncertainties"] == []
