from __future__ import annotations

import argparse
import json
from pathlib import Path

from .engine import calculate_event_tree
from .ollama_adapter import extract_with_ollama


def main() -> int:
    parser = argparse.ArgumentParser(description="Auditable local-LLM event tree analysis")
    sub = parser.add_subparsers(dest="command", required=True)
    calc = sub.add_parser("calculate")
    calc.add_argument("scenario", type=Path)
    ext = sub.add_parser("extract")
    ext.add_argument("text", type=Path)
    ext.add_argument("--model", default="llama3.2")
    sub.add_parser("validate-textbook")
    args = parser.parse_args()
    if args.command == "calculate":
        print(json.dumps(calculate_event_tree(json.loads(args.scenario.read_text())), indent=2))
    elif args.command == "extract":
        print(json.dumps(extract_with_ollama(args.text.read_text(), args.model), indent=2))
    else:
        from .textbook_validation import run_all_textbook_validations
        print(json.dumps(run_all_textbook_validations(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
