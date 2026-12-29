"""Reproducible synthetic evaluation. Ground truth is used only for scoring."""
import argparse
import json
import random
from collections import Counter
from pathlib import Path

from ledgerlens import FIELDS, SEED, TEMPLATES, analyze, render, sample_values


def score(rows):
    counts = Counter()
    for truth, output in rows:
        baseline = output["baseline"]
        accepted = output["accepted"]
        counts["invoices"] += 1
        counts["reviewed"] += accepted is None
        counts["baseline_exact_invoices"] += truth == baseline
        counts["accepted_exact_invoices"] += truth == accepted
        counts["accepted_wrong_invoices"] += accepted is not None and accepted != truth
        for key, expected in truth.items():
            before = baseline[key]
            counts["cells"] += 1
            counts["baseline_correct"] += before == expected
            counts["candidate_hits"] += any(v == expected for v, _ in output["cells"][key]["candidates"])
            if accepted is None:
                continue
            after = accepted[key]
            counts["accepted_cells"] += 1
            counts["baseline_correct_on_accepted"] += before == expected
            counts["accepted_correct"] += after == expected
            counts["edits"] += after != before
            counts["fixes"] += after == expected and before != expected
            counts["false_corrections"] += before == expected and after != expected
            counts["wrong_edits"] += before != after and after != expected
    return counts


def report(rows):
    counts = score(rows)
    def pct(num, denom):
        return round(100 * num / denom, 2) if denom else None

    n = counts["cells"]
    a = counts["accepted_cells"]
    before = counts["baseline_correct_on_accepted"]
    after = counts["accepted_correct"]
    return {**counts,
            "baseline_accuracy_pct": pct(counts["baseline_correct"], n),
            "candidate_recall_pct": pct(counts["candidate_hits"], n),
            "coverage_pct": pct(a, n),
            "review_rate_pct": pct(counts["reviewed"], counts["invoices"]),
            "matched_baseline_accuracy_pct": pct(before, a),
            "accepted_accuracy_pct": pct(after, a),
            "relative_error_reduction_pct": pct(after - before, a - before),
            "false_corrections_per_edit_pct": pct(counts["false_corrections"], counts["edits"]),
            "correct_and_accepted_pct": pct(after, n),
            "outcomes": dict(Counter(out["status"] for _, out in rows))}


def benchmark(seed, size, save=None, templates=("compact", "wide")):
    runs = {}
    all_rows = []
    examples = {}
    for index, name in enumerate(templates):
        template = TEMPLATES[name]
        for level, severity in enumerate(("clean", "light", "heavy")):
            rng = random.Random(seed + 10000 * index + 1000 * level)
            rows = []
            for _ in range(size):
                truth = sample_values(rng)
                image = render(template, truth, rng, severity)
                output = analyze(image, template)
                rows.append((truth, output))
                if save:
                    kind = ("review" if output["accepted"] is None else
                            "fixed" if output["accepted"] == truth and output["baseline"] != truth else
                            "wrong" if output["accepted"] != truth else "clean")
                    if kind not in examples:
                        image.save(save / (kind + ".png"))
                        examples[kind] = {"template": name, "severity": severity,
                                          "truth": truth, "output": output}
            runs[name + "/" + severity] = report(rows)
            all_rows.extend(rows)
    result = {"seed": seed, "per_group": size, "overall": report(all_rows), "groups": runs}
    if save:
        (save / "examples.json").write_text(json.dumps(examples, indent=2), encoding="utf-8")
        (save / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--size", type=int, default=40, help="invoices per template and noise level")
    parser.add_argument("--save", type=Path, help="new output directory for examples and results")
    parser.add_argument("--holdout", action="store_true", help="use the untouched ledger and receipt layouts")
    args = parser.parse_args()
    if args.size < 1:
        parser.error("size must be positive")
    if args.save:
        args.save.mkdir()
    layouts = ("ledger", "receipt") if args.holdout else ("compact", "wide")
    print(json.dumps(benchmark(args.seed, args.size, args.save, layouts), indent=2))
