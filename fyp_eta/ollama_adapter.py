from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any


SYSTEM_PROMPT = (
    "You are a chemical process safety analyst. Extract a quantitative "
    "Event Tree Analysis from any scenario prose; do not rely on memorized examples. "
    "Return JSON only. First identify the initiating event and its occurrence frequency. "
    "Then identify every safety function or human action that can change the outcome, "
    "in chronological order from the initiating event toward the consequences. For each "
    "function, extract its probability of failure on demand and preserve its units and "
    "basis. Distinguish failure probability on demand from initiating-event frequency. "
    "Scan every explicit numeric phrase before responding: phrases such as 'fails on demand "
    "with probability 0.01', 'fails 1 out of 100 times', and 'occurs once per year' must be "
    "converted to numeric fields. Do not return null for a value that is explicitly stated. "
    "When the text says a protection action succeeds x out of n times, its PFD is (n-x)/n; "
    "an explicitly stated PFD always takes precedence. Do not list a consequence such as "
    "runaway, fire, or release as a safety function. Consequences belong in outcomes. "
    "Identify the possible safe and unsafe outcomes and state which combinations of "
    "failed safety functions produce each unsafe outcome. If a function is conditional, "
    "not applicable on a branch, dependent on another function, or unclear, record that "
    "using applies_when condition clauses that refer only to earlier function ids. "
    "Use an empty applies_when list for a function that always applies. If the text "
    "does not say whether a function is bypassed on some branches, record an uncertainty "
    "instead of guessing. Never silently invent a "
    "branch rule. Do not build a fault tree unless the user explicitly asks for one. "
    "Do not calculate the final probability: the deterministic engine does that. Never "
    "invent missing numbers."
)


def extract_with_ollama(text: str, model: str = "llama3.2", base_url: str = "http://127.0.0.1:11434") -> dict[str, Any]:
    schema = {
        "initiating_event": {"name": "string", "frequency_per_year": "number or null"},
        "safety_functions": [{
            "id": "short unique id",
            "name": "string",
            "order": "integer",
            "failure_probability_on_demand": "number or null",
            "probability_basis": "per demand or other stated basis",
            "applicability_notes": "short explanation",
            "applies_when": [[{"function_id": "earlier function id", "state": "success or failure"}]],
            "pfd_evidence": "short exact quote or null"
        }],
        "outcomes": [{"name": "string", "unsafe": "boolean"}],
        "classification": {
            "unsafe_branch_rules": [{"outcome": "outcome name", "all_failed_functions": ["ids"], "all_succeeded_functions": ["ids"], "when": [{"function_id": "id", "state": "success or failure"}]}]
        },
        "assumptions": ["explicit assumptions"],
        "uncertainties": ["missing or ambiguous facts"],
    }
    prompt = f"Schema:\n{json.dumps(schema, indent=2)}\n\nScenario:\n{text}"
    body = json.dumps({"model": model, "system": SYSTEM_PROMPT, "prompt": prompt, "stream": False, "format": "json"}).encode()
    request = urllib.request.Request(base_url.rstrip("/") + "/api/generate", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = json.loads(response.read().decode())
    except urllib.error.URLError as exc:
        raise RuntimeError("Ollama is not reachable. Start it with `ollama serve` and retry.") from exc
    try:
        return normalize_extraction(json.loads(payload["response"]), text)
    except (KeyError, json.JSONDecodeError) as exc:
        raise RuntimeError("Ollama returned a response that was not valid JSON.") from exc


_NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "twenty": 20, "twenty-five": 25,
    "fifty": 50, "hundred": 100,
}


def _numeric(token: str) -> float | None:
    token = token.strip().lower().replace(",", "")
    if token in _NUMBER_WORDS:
        return float(_NUMBER_WORDS[token])
    try:
        return float(token)
    except ValueError:
        return None


def _explicit_pfds(text: str) -> list[float]:
    """Read common explicit PFD expressions; the LLM maps them to functions."""
    matches: list[tuple[int, float]] = []
    explicit_positions: list[int] = []
    patterns = [
        r"(?:pfd|failure\s+probability(?:\s+on\s+demand)?|probability\s+of\s+failure(?:\s+on\s+demand)?|probability)\s*(?:is|=|of|:)?\s*(0?\.\d+|1(?:\.0+)?)",
        r"(?:pfd|failure\s+probability|probability\s+of\s+failure)\s*(?:is|=|of|:)?\s*(\d+(?:\.\d+)?)\s*(?:%|percent)",
        r"(?:fails?|failure)\s+(\d+(?:\.\d+)?)\s*(?:%|percent)(?:\s+of\s+(?:the\s+)?demands?)?",
        r"(?:fails?|failure|pfd|probability(?:\s+of\s+failure)?(?:\s+on\s+demand)?)[^\n.!?]{0,50}?(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten)\s+out\s+of\s+(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|twenty|twenty-five|fifty|hundred)",
        r"(?:fails?|failure|pfd|probability(?:\s+of\s+failure)?(?:\s+on\s+demand)?)[^\n.!?]{0,50}?(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten)\s+in\s+(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|twenty|twenty-five|fifty|hundred)",
    ]
    for match in re.finditer(patterns[0], text, re.IGNORECASE):
        value = _numeric(match.group(1))
        if value is not None and 0 <= value <= 1:
            matches.append((match.start(), value))
            explicit_positions.append(match.start())
    for match in re.finditer(patterns[1], text, re.IGNORECASE):
        value = _numeric(match.group(1))
        if value is not None and 0 <= value <= 100:
            matches.append((match.start(), value / 100))
            explicit_positions.append(match.start())
    for match in re.finditer(patterns[2], text, re.IGNORECASE):
        value = _numeric(match.group(1))
        if value is not None and 0 <= value <= 100:
            matches.append((match.start(), value / 100))
            explicit_positions.append(match.start())
    # Also handle common forms such as "PFD for the alarm is 0.01" and
    # "probability of failure on demand: 1%" where words intervene.
    label = r"(?:pfd|failure\s+probability(?:\s+on\s+demand)?|probability\s+of\s+failure(?:\s+on\s+demand)?)"
    for match in re.finditer(rf"\b{label}\b[^\d\n;.!?]{{0,60}}?(\d+(?:\.\d+)?)\s*(%|percent)?\b", text, re.IGNORECASE):
        value = _numeric(match.group(1))
        if value is None:
            continue
        if match.group(2):
            value /= 100
        if 0 <= value <= 1:
            matches.append((match.start(), value))
            explicit_positions.append(match.start())
    # Accept a value written after a function description as "0.25 PFD" too.
    for match in re.finditer(r"\b(0?\.\d+|1(?:\.0+)?)\s*(?:pfd|failure\s+probability(?:\s+on\s+demand)?)\b", text, re.IGNORECASE):
        value = _numeric(match.group(1))
        if value is not None:
            matches.append((match.start(), value))
            explicit_positions.append(match.start())
    for pattern in patterns[3:]:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            sentence_start = max(text.rfind(mark, 0, match.start()) for mark in ".!?\n") + 1
            sentence_ends = [position for mark in ".!?\n" if (position := text.find(mark, match.end())) >= 0]
            sentence_end = min(sentence_ends) if sentence_ends else len(text)
            # A broad "failure ... x out of n" match can cross from one action
            # to its numeric PFD. In the same sentence, prefer the explicit PFD.
            if any(sentence_start <= position < sentence_end for position in explicit_positions):
                continue
            numerator, denominator = _numeric(match.group(1)), _numeric(match.group(2))
            if numerator is not None and denominator and 0 <= numerator <= denominator:
                matches.append((match.start(), numerator / denominator))
    success_ratio = r"(?:succeed(?:s|ed)?|successfully|notices?|noticed|restores?|restored)[^\n.!?]{0,50}?(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:out\s+of|of)\s+(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|twenty|twenty-five|fifty|hundred)"
    for match in re.finditer(success_ratio, text, re.IGNORECASE):
        sentence_start = max(text.rfind(mark, 0, match.start()) for mark in ".!?\n") + 1
        sentence_ends = [position for mark in ".!?\n" if (position := text.find(mark, match.end())) >= 0]
        sentence_end = min(sentence_ends) if sentence_ends else len(text)
        if any(sentence_start <= position < sentence_end for position in explicit_positions):
            continue
        numerator, denominator = _numeric(match.group(1)), _numeric(match.group(2))
        if numerator is not None and denominator and 0 <= numerator <= denominator:
            matches.append((match.start(), 1 - numerator / denominator))
    unique = {(position, value) for position, value in matches}
    return [value for _, value in sorted(unique)]


def _condition_tokens(text: str) -> set[str]:
    text = re.sub(r"\bshuts?\s+down\b", "shutdown", text.lower())
    words = re.findall(r"[a-z]+", text)
    aliases = {
        "restored": "restore", "restores": "restore", "restoration": "restore",
        "reestablish": "restore", "reestablishes": "restore", "reestablished": "restore", "restoring": "restore",
        "noticed": "notice", "notices": "notice", "noticing": "notice",
        "notification": "notice", "notifications": "notice", "awareness": "notice", "aware": "notice",
        "action": "stop", "stops": "stop", "stopping": "stop",
        "fails": "fail", "failed": "fail", "failure": "fail",
        "succeeds": "succeed", "succeeded": "succeed", "successfully": "succeed",
    }
    return {aliases.get(word, word) for word in words}


def _apply_explicit_if_clauses(functions: list[dict[str, Any]], source_text: str) -> None:
    """Use unambiguous written if/when clauses to correct model dependencies."""
    stop_words = {"a", "an", "the", "is", "are", "was", "were", "be", "been", "being", "of", "to", "and", "or", "both", "not", "if", "then", "per", "out"}
    clauses = re.finditer(r"\b(?:if|when)\s+([^,;.!?]+),\s*([^.!?]+)", source_text, re.IGNORECASE)
    for clause in clauses:
        condition_text, action_text = clause.group(1), clause.group(2)
        condition_tokens = _condition_tokens(condition_text) - stop_words
        action_tokens = _condition_tokens(action_text) - stop_words
        state = "failure" if re.search(r"\b(?:not|fail(?:s|ed|ure)?|unable|cannot)\b", condition_text, re.IGNORECASE) else "success" if re.search(r"\b(?:succeed(?:s|ed)?|success|works?|notice|notices|recognize|recognizes|restore|restores)\b", condition_text, re.IGNORECASE) else None
        if not condition_tokens or not action_tokens or state is None:
            continue

        def score(function: dict[str, Any], tokens: set[str]) -> int:
            name_tokens = _condition_tokens(str(function.get("name", ""))) - stop_words
            return len((name_tokens & tokens) - {"operator", "function", "system", "high", "temperature", "level", "pressure"})

        target_scores = [(score(function, action_tokens), function) for function in functions]
        target_scores.sort(key=lambda item: item[0], reverse=True)
        if not target_scores or target_scores[0][0] == 0 or (len(target_scores) > 1 and target_scores[0][0] == target_scores[1][0]):
            continue
        target = target_scores[0][1]
        subject_scores = [(score(function, condition_tokens), function) for function in functions if function is not target]
        subject_scores.sort(key=lambda item: item[0], reverse=True)
        if not subject_scores or subject_scores[0][0] == 0 or (len(subject_scores) > 1 and subject_scores[0][0] == subject_scores[1][0]):
            continue
        subject = subject_scores[0][1]
        target["applies_when"] = [[{"function_id": subject["id"], "state": state}]]


def _clean_duplicate_function_rows(result: dict[str, Any], functions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop model-created success/failure rows that duplicate a safety layer."""
    canonical_by_key: dict[str, dict[str, Any]] = {}
    id_map: dict[str, str] = {}
    cleaned: list[dict[str, Any]] = []
    for function in functions:
        name = str(function.get("name", "")).strip()
        key = re.sub(r"\s*\((?:success|failure|failed|succeeded)\)\s*$", "", name, flags=re.IGNORECASE)
        key = re.sub(r"[^a-z0-9]+", "", key.lower())
        if key in canonical_by_key:
            id_map[str(function.get("id"))] = str(canonical_by_key[key].get("id"))
            continue
        function["name"] = re.sub(r"\s*\((?:success|failure|failed|succeeded)\)\s*$", "", name, flags=re.IGNORECASE).strip()
        canonical_by_key[key] = function
        cleaned.append(function)
    if not id_map:
        return cleaned
    for function in cleaned:
        for clause in function.get("applies_when", []) if isinstance(function.get("applies_when"), list) else []:
            for condition in clause if isinstance(clause, list) else []:
                if isinstance(condition, dict):
                    condition["function_id"] = id_map.get(str(condition.get("function_id")), condition.get("function_id"))
    classification = result.get("classification")
    rules = classification.get("unsafe_branch_rules", []) if isinstance(classification, dict) else []
    for rule in rules if isinstance(rules, list) else []:
        if not isinstance(rule, dict):
            continue
        for key in ("all_failed_functions", "all_succeeded_functions"):
            if isinstance(rule.get(key), list):
                rule[key] = list(dict.fromkeys(id_map.get(str(fid), fid) for fid in rule[key]))
        if isinstance(rule.get("when"), list):
            for condition in rule["when"]:
                if isinstance(condition, dict):
                    condition["function_id"] = id_map.get(str(condition.get("function_id")), condition.get("function_id"))
    return cleaned


def _add_explicit_operator_notice(functions: list[dict[str, Any]], source_text: str) -> None:
    """Restore a numeric operator-notice layer omitted by a local model."""
    represented = any(
        {"notice", "notification", "awareness", "recognition"} & _condition_tokens(str(function.get("name", "")))
        for function in functions
    )
    if represented:
        return
    for sentence in re.split(r"(?<=[.!?])\s+", source_text):
        tokens = _condition_tokens(sentence)
        if "operator" not in tokens or "notice" not in tokens:
            continue
        values = _explicit_pfds(sentence)
        if not values:
            continue
        name = "Operator notices high temperature"
        # Position this layer at the point its explicit PFD appears in the prose.
        sentence_start = source_text.find(sentence)
        value_index = len(_explicit_pfds(source_text[:sentence_start]))
        functions.insert(min(value_index, len(functions)), {
            "id": "operator_notice_from_text",
            "name": name,
            "failure_probability_on_demand": values[-1],
            "pfd_evidence": sentence.strip(),
            "applies_when": [],
        })
        return


def _repair_terminal_rules(result: dict[str, Any], functions: list[dict[str, Any]], source_text: str) -> None:
    """Make branch rules agree with explicitly stated terminal conditions."""
    classification = result.get("classification")
    outcomes = result.get("outcomes", [])
    if not isinstance(classification, dict):
        return
    rules = classification.get("unsafe_branch_rules", [])
    if not isinstance(rules, list):
        return
    outcome_names = [str(item.get("name", "")) for item in outcomes if isinstance(item, dict) and item.get("unsafe") is True]
    all_outcome_names = [str(item.get("name", "")) for item in outcomes if isinstance(item, dict)]
    sentence_list = re.split(r"(?<=[.!?])\s+", source_text)
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        existing = str(rule.get("outcome", "")).casefold()
        canonical = next((name for name in all_outcome_names if name.casefold() == existing), None)
        if canonical:
            rule["outcome"] = canonical
        if rule.get("outcome") not in outcome_names:
            continue
        terminal_clause = None
        for sentence in sentence_list:
            has_outcome = bool(re.search(r"\b(?:unsafe\s+outcome|runaway|overflow|reactor\s+damage|damage|release|fire)\b", sentence, re.IGNORECASE))
            if not has_outcome:
                has_outcome = any(name and re.search(rf"\b{re.escape(name)}\b", sentence, re.IGNORECASE) for name in outcome_names)
            trigger = re.search(r"\b(?:if|when|only\s+when)\b\s+(.+)$", sentence, re.IGNORECASE)
            if has_outcome and trigger:
                terminal_clause = trigger.group(1)
        if not terminal_clause:
            continue
        clause_tokens = _condition_tokens(terminal_clause)
        matched: list[str] = []
        for function in functions:
            name_tokens = _condition_tokens(str(function.get("name", "")))
            meaningful = name_tokens - {"operator", "system", "function", "high", "temperature", "level", "the", "a", "an"}
            if meaningful and meaningful & clause_tokens:
                matched.append(str(function.get("id")))
        if matched and re.search(r"\b(?:fail|fails|failed|failure|not|unable|cannot)\b", terminal_clause, re.IGNORECASE):
            rule["all_failed_functions"] = list(dict.fromkeys(matched))
            rule["all_succeeded_functions"] = []
            # Do not keep model-generated branch restrictions absent from the
            # explicitly stated terminal condition.
            rule["when"] = []
            # Drop model-invented prerequisites outside the terminal condition.
            # A protection function named in the explicit unsafe combination
            # must still be evaluated even if the model made it conditional on
            # an unrelated upstream success state.
            matched_set = set(matched)
            for function in functions:
                if function.get("id") not in matched_set:
                    continue
                clauses = function.get("applies_when", [])
                prerequisites = {
                    condition.get("function_id")
                    for clause in clauses if isinstance(clause, list)
                    for condition in clause if isinstance(condition, dict)
                } if isinstance(clauses, list) else set()
                if prerequisites - matched_set:
                    function["applies_when"] = []


def normalize_extraction(result: dict[str, Any], source_text: str) -> dict[str, Any]:
    """Repair schema variation and recover explicitly stated rates without guessing."""
    initiating = result.get("initiating_event")
    if not isinstance(initiating, dict):
        initiating = {}
        result["initiating_event"] = initiating
    if initiating.get("frequency_per_year") is None:
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:occurrences?|times?|failures?)\s*(?:per|/|a)\s*(?:yr|year)", source_text, re.IGNORECASE)
        if match:
            initiating["frequency_per_year"] = float(match.group(1))
        elif re.search(r"\b(?:once|one)\s+(?:per|a)\s+year\b", source_text, re.IGNORECASE):
            initiating["frequency_per_year"] = 1.0
        else:
            periodic = re.search(r"\b(?:once|one)\s+(?:every|in)\s+(\d+(?:\.\d+)?)\s*(month|months|yr|year|years)\b", source_text, re.IGNORECASE)
            if periodic:
                interval = float(periodic.group(1))
                initiating["frequency_per_year"] = (12.0 / interval) if periodic.group(2).lower().startswith("month") else (1.0 / interval)
        if initiating.get("frequency_per_year") is None and re.search(r"\bone\s+(?:dangerous\s+)?(?:high[- ]pressure\s+)?demand\s+(?:for|to)\s+(?:the\s+)?(?:purpose|purposes)\s+of\s+(?:this\s+)?calculation\b", source_text, re.IGNORECASE):
            initiating["frequency_per_year"] = 1.0
            initiating["frequency_basis"] = "single_demand"
            if not isinstance(result.get("assumptions"), list):
                result["assumptions"] = []
            result["assumptions"].append("A single initiating demand is used; report the result as probability per demand, not an annual frequency.")

    functions = result.get("safety_functions")
    if not isinstance(functions, list):
        functions = []
        result["safety_functions"] = functions
    functions = [function for function in functions if isinstance(function, dict)]
    for index, function in enumerate(functions, start=1):
        function.setdefault("id", f"function_{index}")
        function.setdefault("order", index)
    result["safety_functions"] = functions
    functions = _clean_duplicate_function_rows(result, functions)
    _add_explicit_operator_notice(functions, source_text)
    for index, function in enumerate(functions, start=1):
        function["order"] = index
    result["safety_functions"] = functions
    if not isinstance(result.get("assumptions"), list):
        result["assumptions"] = []
    result["assumptions"] = [item for item in result["assumptions"] if isinstance(item, str) and item.strip()]
    if not isinstance(result.get("uncertainties"), list):
        result["uncertainties"] = []
    outcomes = result.get("outcomes") if isinstance(result.get("outcomes"), list) else []
    result["outcomes"] = outcomes
    # Local models sometimes repeat an unsafe consequence (for example, Runaway)
    # as the final "safety function". It is a terminal outcome, not another layer.
    outcome_keys = {
        re.sub(r"[^a-z0-9]+", "", str(outcome.get("name", "")).lower())
        for outcome in outcomes if isinstance(outcome, dict) and outcome.get("unsafe") is True
    }
    initiating_key = re.sub(r"[^a-z0-9]+", "", str(initiating.get("name", "")).lower())
    # Recover a consequence that the model placed in safety_functions when
    # the prose explicitly says that consequence occurs after a condition.
    consequence_names = set()
    for function in functions:
        name = str(function.get("name", "")).strip()
        key = re.sub(r"[^a-z0-9]+", "", name.lower())
        if not name or key == initiating_key:
            continue
        name_pattern = re.escape(name).replace(r"\ ", r"\s+")
        if re.search(rf"\b{name_pattern}\b\s+(?:occurs?|happens?|develops?|results?)\s+(?:if|when|after|from)\b", source_text, re.IGNORECASE):
            consequence_names.add(name)
    removed_ids = {
        function.get("id") for function in functions
        if re.sub(r"[^a-z0-9]+", "", str(function.get("name", "")).lower()) in outcome_keys
        or function.get("name") in consequence_names
    }
    if removed_ids:
        functions = [function for function in functions if function.get("id") not in removed_ids]
        result["safety_functions"] = functions
    if consequence_names:
        consequence = sorted(consequence_names)[0]
        matching_outcomes = [outcome for outcome in outcomes if isinstance(outcome, dict) and re.sub(r"[^a-z0-9]+", "", str(outcome.get("name", "")).lower()) == initiating_key]
        if matching_outcomes:
            for outcome in matching_outcomes:
                outcome["name"] = consequence
                outcome["unsafe"] = True
        elif not any(isinstance(outcome, dict) and re.sub(r"[^a-z0-9]+", "", str(outcome.get("name", "")).lower()) == re.sub(r"[^a-z0-9]+", "", consequence.lower()) for outcome in outcomes):
            outcomes.append({"name": consequence, "unsafe": True})
        if isinstance(result.get("classification"), dict):
            rules = result["classification"].get("unsafe_branch_rules", [])
            for rule in rules if isinstance(rules, list) else []:
                if isinstance(rule, dict) and re.sub(r"[^a-z0-9]+", "", str(rule.get("outcome", "")).lower()) == initiating_key:
                    rule["outcome"] = consequence

    _apply_explicit_if_clauses(functions, source_text)
    _repair_terminal_rules(result, functions, source_text)

    alternate_keys = ("pfd", "failure_probability", "failure_probability_per_demand", "probability_of_failure_on_demand", "failure_rate_on_demand")
    for function in functions:
        if function.get("failure_probability_on_demand") is None:
            for key in alternate_keys:
                if function.get(key) is not None:
                    try:
                        value = float(function[key])
                        if 0 <= value <= 1:
                            function["failure_probability_on_demand"] = value
                    except (TypeError, ValueError):
                        pass
                    break

    explicit_values = _explicit_pfds(source_text)
    if explicit_values and len(explicit_values) == len(functions):
        for function, value in zip(functions, explicit_values):
            # Explicit PFDs in the source are authoritative over model guesses.
            function["failure_probability_on_demand"] = value
            function["pfd_evidence"] = "Matched to an explicit PFD value in the source text."
        result["assumptions"].append("Explicit PFD values were matched to safety functions in the order stated in the source text; review the values and evidence before calculation.")

    if removed_ids and isinstance(result.get("classification"), dict):
        rules = result["classification"].get("unsafe_branch_rules", [])
        for rule in rules if isinstance(rules, list) else []:
            if not isinstance(rule, dict):
                continue
            for key in ("all_failed_functions", "all_succeeded_functions"):
                if isinstance(rule.get(key), list):
                    rule[key] = [function_id for function_id in rule[key] if function_id not in removed_ids]
            if isinstance(rule.get("when"), list):
                rule["when"] = [condition for condition in rule["when"] if not isinstance(condition, dict) or condition.get("function_id") not in removed_ids]

    # Do not block calculation on model-generated probability/ability warnings
    # when every protection function has an explicit numeric PFD in the source.
    if explicit_values and len(explicit_values) == len(functions):
        result["uncertainties"] = [
            item for item in result["uncertainties"]
            if not (isinstance(item, str) and re.search(r"\bpfd\b|probability of failure|missing data.*(?:probability|ability)|(?:ability|capability) to (?:notice|recognize|restore|reestablish|shut down)", item, re.IGNORECASE))
        ]

    for index, function in enumerate(functions, start=1):
        function.setdefault("id", f"function_{index}")
        function.setdefault("order", index)
        function.setdefault("applicability_notes", "")
        function.setdefault("probability_basis", "per demand")

    # Small local models sometimes flatten the requested list-of-clauses shape
    # and return a single list of condition objects. Treat that as one AND clause.
    # Malformed conditions stay visible for user review instead of crashing React.
    for function in functions:
        raw_conditions = function.get("applies_when", [])
        if raw_conditions is None:
            raw_conditions = []
        if not isinstance(raw_conditions, list):
            result["uncertainties"].append(f"Could not read branch applicability for {function['name']}; review whether this function always applies.")
            function["applies_when"] = []
        elif not raw_conditions:
            function["applies_when"] = []
        elif all(isinstance(item, dict) for item in raw_conditions):
            function["applies_when"] = [raw_conditions]
        elif all(isinstance(clause, list) and all(isinstance(item, dict) for item in clause) for clause in raw_conditions):
            function["applies_when"] = raw_conditions
        else:
            result["uncertainties"].append(f"Could not read branch applicability for {function['name']}; review whether this function always applies.")
            function["applies_when"] = []

    # Enforce event-tree order in model-generated dependencies. The first
    # protection layer follows the initiating event and cannot depend on a
    # later function; clear such impossible references. Later invalid links
    # remain reviewable uncertainties.
    ordered_functions = sorted(functions, key=lambda item: item.get("order", 0))
    earlier_ids: set[str] = set()
    stale_branch_warnings: set[str] = set()
    for index, function in enumerate(ordered_functions):
        clauses = function.get("applies_when", [])
        if not clauses:
            earlier_ids.add(function["id"])
            continue
        valid_clauses = []
        invalid_reference = False
        for clause in clauses:
            if all(isinstance(condition, dict) and condition.get("function_id") in earlier_ids for condition in clause):
                valid_clauses.append(clause)
            else:
                invalid_reference = True
        if invalid_reference and index == 0:
            function["applies_when"] = []
            result["assumptions"].append("The first protection function is treated as applicable after the initiating event.")
        else:
            function["applies_when"] = valid_clauses
            if invalid_reference:
                result["uncertainties"].append(f"Review branch applicability for {function['name']}; one or more conditions did not reference an earlier function.")
            elif valid_clauses:
                stale_branch_warnings.add(function["name"].casefold())
        earlier_ids.add(function["id"])

    if stale_branch_warnings:
        result["uncertainties"] = [
            item for item in result["uncertainties"]
            if not (isinstance(item, str) and "branch applicability" in item.casefold() and any(name in item.casefold() for name in stale_branch_warnings))
        ]

    # If a model made a terminal failure depend on an earlier layer's success,
    # the stated unsafe combination could never occur. Such an unstated bypass
    # is a common local-model mistake (for example, a backup shutdown skipped
    # whenever the operator fails). The explicit terminal rule takes priority.
    classification = result.get("classification")
    rules = classification.get("unsafe_branch_rules", []) if isinstance(classification, dict) else []
    for rule in rules if isinstance(rules, list) else []:
        if not isinstance(rule, dict):
            continue
        required_failures = set(rule.get("all_failed_functions", []))
        for function in functions:
            if function.get("id") not in required_failures:
                continue
            clauses = function.get("applies_when", [])
            conflicts = any(
                condition.get("function_id") in required_failures and condition.get("state") == "success"
                for clause in clauses for condition in clause
                if isinstance(condition, dict)
            ) if isinstance(clauses, list) else False
            if conflicts:
                function["applies_when"] = []
                result["assumptions"].append(f"{function['name']} is treated as applicable on the explicitly stated unsafe failure branch.")
    if not isinstance(result.get("classification"), dict):
        result["classification"] = {}
    result["classification"].setdefault("unsafe_branch_rules", [])
    if not isinstance(result.get("outcomes"), list):
        result["outcomes"] = []
    result.setdefault("outcomes", [])
    return result
