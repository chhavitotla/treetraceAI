from fyp_eta.engine import calculate_event_tree
from fyp_eta.textbook_validation import TEXTBOOK_SCENARIO


def test_branch_probabilities_sum_to_one():
    result = calculate_event_tree(TEXTBOOK_SCENARIO)
    assert result["branch_count"] == 12
    assert abs(result["probability_check"] - 1.0) < 1e-12


def test_textbook_frequency_matches_rounded_result():
    result = calculate_event_tree(TEXTBOOK_SCENARIO)
    assert abs(result["unsafe_frequency_per_year"] - 0.025) <= 0.0003


def test_invalid_probability_is_rejected():
    scenario = {**TEXTBOOK_SCENARIO, "safety_functions": [dict(TEXTBOOK_SCENARIO["safety_functions"][0], failure_probability_on_demand=1.2)]}
    try:
        calculate_event_tree(scenario)
    except ValueError as exc:
        assert "between 0 and 1" in str(exc)
    else:
        raise AssertionError("invalid probability was accepted")
