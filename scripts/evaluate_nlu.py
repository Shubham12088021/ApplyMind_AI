"""Score literal slot/value pairs and intents at a fixed Kolkata reference date."""
import argparse
import json
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import mean
import sys

from backend.ai.intent_schemas import Draft, validate_result
from backend.ai.llm_service import LLMService
from backend.ai.message_parser import MessageParser

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "examples" / "nlu_evaluation.jsonl"
REFERENCE = date(2026, 12, 20)


def corpus():
    return [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]


def scored_slots(result):
    fields = result.model_dump(mode="json", exclude_none=True)
    slots = {f"{group}.{k}": v for group in ("entities", "filters", "updates") for k, v in fields.get(group, {}).items()}
    for key in ("requested_field", "company_candidates", "context_reference"):
        if fields.get(key):
            slots[key] = fields[key]
    return slots


def pairs(slots):
    return {(key, str(value)) for key, values in slots.items() for value in (values if isinstance(values, list) else [values])}


def main():
    command = argparse.ArgumentParser(description=__doc__)
    command.add_argument("--mode", choices=("rules", "live", "force-model"), default="rules")
    command.add_argument("--per-group", type=int, help="Take evenly spaced examples from each language group")
    command.add_argument("--report", type=Path)
    args = command.parse_args()
    rows = corpus()
    if args.per_group is not None:
        if args.per_group < 1:
            command.error("--per-group must be positive")
        selected = []
        for group in dict.fromkeys(r["group"] for r in rows):
            subset = [r for r in rows if r["group"] == group]
            n = min(args.per_group, len(subset))
            selected.extend(subset[round(i * (len(subset)-1)/max(1,n-1))] for i in range(n))
        rows = selected
    service = LLMService.local() if args.mode != "rules" else None
    if service:
        print("Local Ollama", service.provider.check_connection(), service.settings.ollama_model, flush=True)
    parser = MessageParser(service.provider if service else None)
    correct = valid = tp = fp = fn = raw_valid = raw_correct = 0
    model_calls = valid_drafts = 0
    methods, durations, failures = Counter(), [], []
    for row in rows:
        analysis = parser.analyze(row["text"], REFERENCE, force_model=args.mode == "force-model")
        r = analysis.result
        if service:
            print(f"{row['id']} | {analysis.method} | {analysis.seconds:.2f}s", flush=True)
        methods[analysis.method] += 1
        model_calls += analysis.model_calls
        valid_drafts += analysis.valid_drafts
        durations.append(analysis.seconds)
        valid += validate_result.validate_json(r.model_dump_json()) == r
        correct += r.intent == row["intent"]
        if analysis.raw:
            try:
                draft = Draft.model_validate_json(analysis.raw, strict=True)
                raw_valid += 1
                raw_correct += draft.intent == row["intent"]
            except ValueError:
                pass
        expected, actual = pairs(row["slots"]), pairs(scored_slots(r))
        tp += len(actual & expected)
        fp += len(actual - expected)
        fn += len(expected - actual)
        if expected != actual or r.intent != row["intent"] or row["clarify"] != r.requires_clarification:
            failures.append(dict(id=row["id"], text=row["text"], expected_intent=row["intent"], actual_intent=r.intent,
                                 missing=sorted(expected-actual), extra=sorted(actual-expected),
                                 expected_clarification=row["clarify"], actual_clarification=r.requires_clarification))
    precision = tp / (tp+fp) if tp+fp else 0
    recall = tp / (tp+fn) if tp+fn else 0
    report = dict(mode=args.mode, model=service.settings.ollama_model if service else None, reference=str(REFERENCE),
                  count=len(rows), intent_accuracy=correct/len(rows), slot_precision=precision, slot_recall=recall,
                  slot_f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0, tp=tp, fp=fp, fn=fn,
                  final_json_validity=valid/len(rows), mean_seconds=mean(durations), methods=dict(methods),
                  model_calls=model_calls, model_draft_validity=valid_drafts/model_calls if model_calls else None,
                  valid_final_model_drafts=raw_valid, correct_raw_model_intents=raw_correct, failures=failures)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.report:
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
