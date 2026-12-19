"""Answer-key-only evaluation module."""

import json
import re
from pathlib import Path

from .pipeline import run as run_pipeline


UNIT_ALIASES = {
    "BOX": "BX", "BOXES": "BX", "BX": "BX",
    "CASE": "CS", "CASES": "CS", "CS": "CS",
    "EA": "EA", "EACH": "EA",
    "PR": "PR", "PAIR": "PR", "PAIRS": "PR",
    "PAIL": "EA",
}


def _unit(value):
    if value is None:
        return None
    return UNIT_ALIASES.get(str(value).upper(), str(value).upper())


def _normalized(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def extraction_accuracy(generated: dict, answer: dict) -> tuple[int, int]:
    checks = 0
    matches = 0
    for key in ("customer_id", "customer_name"):
        checks += 1
        matches += generated.get(key) == answer.get(key)

    generated_lines = generated.get("lines", [])
    answer_lines = answer.get("lines", [])
    for index, expected in enumerate(answer_lines):
        actual = generated_lines[index] if index < len(generated_lines) else None
        for key in ("as_written", "quantity", "unit"):
            checks += 1
            if actual is None:
                continue
            if key == "unit":
                matches += _unit(actual.get(key)) == _unit(expected.get(key))
            elif key == "quantity":
                matches += actual.get(key) == expected.get(key)
            else:
                expected_text = _normalized(expected.get("as_written"))
                actual_text = _normalized(actual.get("as_written"))
                matches += bool(expected_text) and (expected_text == actual_text or expected_text in actual_text)

    checks += 1
    matches += len(generated_lines) == len(answer_lines)
    return matches, checks


def matching_metrics(generated: dict, answer: dict, post_generation_threshold: float | None = None):
    expected = {
        line["line"]: line["expected_part_number"]
        for line in answer.get("lines", [])
        if line.get("expected_part_number")
    }
    predicted = {}
    for line in generated.get("lines", []):
        confidence = line.get("confidence")
        qualifies = post_generation_threshold is None or (
            confidence is not None and confidence >= post_generation_threshold
        )
        if qualifies and line.get("ridgeline_part_number"):
            predicted[line["line"]] = line["ridgeline_part_number"]

    true_positives = sum(part == expected.get(number) for number, part in predicted.items())
    false_positives = sum(part != expected.get(number) for number, part in predicted.items())
    false_negatives = sum(number not in predicted for number in expected)
    unmatched = sum(line.get("ridgeline_part_number") is None for line in generated.get("lines", []))
    return {
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "predicted": len(predicted),
        "unmatched": unmatched,
    }


def aggregate_matching(pairs, post_generation_threshold: float | None = None):
    totals = {key: 0 for key in ("true_positives", "false_positives", "false_negatives", "predicted", "unmatched")}
    total_lines = 0
    expected_count = 0
    for generated, answer in pairs:
        metrics = matching_metrics(generated, answer, post_generation_threshold)
        for key in totals:
            totals[key] += metrics[key]
        total_lines += len(generated.get("lines", []))
        expected_count += sum(bool(line.get("expected_part_number")) for line in answer.get("lines", []))

    tp, fp, fn = totals["true_positives"], totals["false_positives"], totals["false_negatives"]
    totals["precision"] = tp / (tp + fp) if tp + fp else 0.0
    totals["recall"] = tp / (tp + fn) if tp + fn else 0.0
    totals["coverage"] = totals["predicted"] / total_lines if total_lines else 0.0
    totals["expected_matches"] = expected_count
    totals["total_generated_lines"] = total_lines
    return totals


def load_pairs(root: Path):
    pairs = []
    for answer_path in sorted((root / "answer_key").glob("rfq_*.json")):
        answer = json.loads(answer_path.read_text(encoding="utf-8"))
        generated = json.loads((root / "outputs" / answer_path.name).read_text(encoding="utf-8"))
        pairs.append((generated, answer))
    return pairs


def evaluate(root: Path):
    pairs = load_pairs(root)
    extraction_matches = 0
    extraction_checks = 0
    for generated, answer in pairs:
        matches, checks = extraction_accuracy(generated, answer)
        extraction_matches += matches
        extraction_checks += checks

    thresholds = (0.70, 0.80, 0.90)
    post_generation = {
        f"{threshold:.2f}": aggregate_matching(pairs, threshold)
        for threshold in thresholds
    }

    # Actual matching-threshold reruns. This is separate from post-generation filtering.
    rerun = {}
    for threshold in thresholds:
        run_pipeline(root, threshold=threshold)
        rerun_pairs = load_pairs(root)
        rerun[f"{threshold:.2f}"] = aggregate_matching(rerun_pairs)

    # Preserve the existing 0.80 cutoff unless rerun evidence supports changing it.
    baseline = rerun["0.80"]
    candidates = [rerun[name] for name in ("0.70", "0.80", "0.90")]
    better = [
        item for item in candidates
        if item["precision"] > baseline["precision"]
        or (item["precision"] == baseline["precision"] and item["recall"] > baseline["recall"])
    ]
    selected = "0.80"
    if better:
        selected_metrics = max(better, key=lambda item: (item["precision"], item["recall"], item["coverage"]))
        selected = next(name for name, metrics in rerun.items() if metrics is selected_metrics)

    # Leave the repository outputs consistent with the selected evaluated cutoff.
    run_pipeline(root, threshold=float(selected))

    return {
        "threshold": float(selected),
        "extraction_accuracy": extraction_matches / extraction_checks if extraction_checks else 0.0,
        "match_precision": rerun[selected]["precision"],
        "match_recall": rerun[selected]["recall"],
        "additional_metrics": {
            "matching_coverage": rerun[selected]["coverage"],
            "true_positives": rerun[selected]["true_positives"],
            "false_positives": rerun[selected]["false_positives"],
            "false_negatives": rerun[selected]["false_negatives"],
            "extraction_correct_checks": extraction_matches,
            "extraction_total_checks": extraction_checks,
            "post_generation_threshold_filtering": post_generation,
            "actual_matching_threshold_reruns": rerun,
            "calculation_methods": {
                "extraction_accuracy": f"Aggregate correct checks / total checks ({extraction_matches}/{extraction_checks}); checks include customer_id, customer_name, each answer line's as_written, quantity and unit, and RFQ line-count.",
                "precision": "true_positives / (true_positives + false_positives)",
                "recall": "true_positives / (true_positives + false_negatives)",
                "coverage": "predicted part matches / total generated lines",
                "post_generation": "Filters confidence in already-generated 0.80 pipeline outputs; it does not rerun matching.",
                "actual_reruns": "Pipeline rerun at each candidate threshold; 0.80 remains selected unless rerun evidence improves precision or recall.",
            },
            "limitations": [
                "Post-generation threshold filtering cannot recover matches removed by the pipeline cutoff.",
                "Small answer-key coverage (three RFQs) limits statistical confidence.",
                "Extraction text comparison is positional and tolerant only for substring inclusion.",
            ],
        },
    }


def main():
    root = Path(__file__).resolve().parents[1]
    results = evaluate(root)
    evaluation_dir = root / "evaluation"
    evaluation_dir.mkdir(parents=True, exist_ok=True)
    (evaluation_dir / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
