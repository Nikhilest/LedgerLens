import json
import random
import subprocess
import sys
import unittest
from pathlib import Path

from PIL import Image

from benchmark import report
from ledgerlens import (Candidate, TEMPLATES, analyze, rank, render, sample_values, valid)

ROOT = Path(__file__).resolve().parent
TRUTH = {"Paper": 128, "Ink": 57, "Folders": 15, "Subtotal": 200,
         "Discount": -10, "Tax": 20, "Total": 210}


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.choices = {key: [Candidate(value, 0)] for key, value in TRUTH.items()}

    def test_corrects_one_digit(self):
        self.choices["Paper"] = [Candidate(123, 0), Candidate(128, 0.1)]
        result, status, _ = rank(self.choices)
        self.assertEqual(status, "accepted")
        self.assertEqual(result, TRUTH)

    def test_tied_solutions_require_review(self):
        self.choices["Paper"].append(Candidate(123, 0))
        self.choices["Subtotal"].append(Candidate(195, 0))
        self.choices["Total"].append(Candidate(205, 0))
        self.assertEqual(rank(self.choices), (None, "ambiguous", 0.0))

    def test_rejects_missing_and_inconsistent(self):
        self.choices["Total"] = [Candidate(209, 0)]
        self.assertEqual(rank(self.choices)[1], "no consistent reading")
        self.choices["Total"] = []
        self.assertEqual(rank(self.choices)[1], "unreadable")

    def test_sign_and_visual_limits(self):
        self.assertFalse(valid({**TRUTH, "Discount": 10, "Total": 230}))
        self.choices["Paper"] = [Candidate(123, 0), Candidate(128, 1)]
        self.assertEqual(rank(self.choices)[1], "weak visual evidence")

    def test_consistent_but_wrong_values_are_possible(self):
        self.choices["Paper"] = [Candidate(127, 0)]
        self.choices["Ink"] = [Candidate(58, 0)]
        result, status, _ = rank(self.choices)
        self.assertEqual(status, "accepted")
        self.assertNotEqual(result, TRUTH)


class ImageTests(unittest.TestCase):
    def test_clean_pixel_roundtrip(self):
        for name in ("dev", "compact", "wide"):
            template = TEMPLATES[name]
            rng = random.Random(84)
            truth = sample_values(rng)
            image = render(template, truth, rng, "clean")
            output = analyze(image, template)
            self.assertEqual(output["accepted"], truth)
            self.assertEqual(output["cells"]["Ink"]["box"], template.box("Ink"))

    def test_blank_image_abstains(self):
        output = analyze(Image.new("L", (600, 500), 255), TEMPLATES["dev"])
        self.assertEqual(output["status"], "unreadable")

    def test_cli_replays_saved_fixtures(self):
        directory = ROOT / "fixtures"
        examples = json.loads((directory / "examples.json").read_text(encoding="utf-8"))
        self.assertTrue({"clean", "review", "fixed"}.issubset(examples))
        for name, example in examples.items():
            result = subprocess.check_output([
                sys.executable, "-B", str(ROOT / "ledgerlens.py"), str(directory / (name + ".png")),
                "--template", example["template"]
            ])
            self.assertEqual(json.loads(result), example["output"])

    def test_metrics_count_false_corrections_and_reviews(self):
        cells = {key: {"candidates": [[v, 0]]} for key, v in TRUTH.items()}
        wrong = {**TRUTH, "Paper": 127, "Ink": 58}
        row = {"baseline": TRUTH, "accepted": wrong, "cells": cells, "status": "accepted"}
        stats = report([(TRUTH, row), (TRUTH, {**row, "accepted": None, "status": "ambiguous"})])
        self.assertEqual(stats["false_corrections"], 2)
        self.assertEqual(stats["review_rate_pct"], 50)
        self.assertEqual(stats["accepted_cells"], 7)


if __name__ == "__main__":
    unittest.main()
