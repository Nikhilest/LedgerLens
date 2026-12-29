"""Synthetic invoice OCR and exact, bounded arithmetic search."""
from __future__ import annotations

import argparse
import json
import os
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SEED = 20261230
ITEMS = ("Paper", "Ink", "Folders")
FIELDS = (*ITEMS, "Subtotal", "Discount", "Tax", "Total")
SLOT_W, SLOT_H = 24, 36
SLOTS = 6  # sign + five decimal digits
K = 5
MARGIN = 0.04
MAX_EXTRA_COST = 0.65


@dataclass(frozen=True)
class Template:
    font: str
    size: int
    x: int
    y: int
    step: int
    rows: tuple[str, ...]

    def box(self, name):
        top = self.y + self.rows.index(name) * self.step
        return (self.x, top, self.x + SLOT_W * SLOTS, top + SLOT_H)


TEMPLATES = {
    "dev": Template("arial", 28, 350, 85, 46, FIELDS),
    "compact": Template("calibri", 27, 295, 70, 41,
                        ("Ink", "Paper", "Folders", "Subtotal", "Tax", "Discount", "Total")),
    "wide": Template("tahoma", 29, 430, 105, 53,
                     ("Folders", "Ink", "Paper", "Subtotal", "Discount", "Tax", "Total")),
    "ledger": Template("georgia", 26, 385, 94, 48,
                       ("Paper", "Folders", "Ink", "Subtotal", "Tax", "Discount", "Total")),
    "receipt": Template("trebuc", 30, 242, 76, 43,
                        ("Folders", "Paper", "Ink", "Subtotal", "Discount", "Tax", "Total")),
}


@lru_cache
def font(name, size):
    directory = Path(os.environ.get("LEDGERLENS_FONT_DIR", Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"))
    return ImageFont.truetype(str(directory / (name + ".ttf")), size)


def glyph(name, size, symbol):
    tile = Image.new("L", (SLOT_W, SLOT_H), 255)
    ImageDraw.Draw(tile).text((SLOT_W // 2, SLOT_H // 2), symbol,
                              font=font(name, size), anchor="mm", fill=0)
    return tile


def sample_values(rng):
    values = {key: rng.randint(100, 9800) for key in ITEMS}
    subtotal = sum(values.values())
    discount = -rng.randint(10, 900)
    tax = rng.randint(10, 1600)
    return {**values, "Subtotal": subtotal, "Discount": discount,
            "Tax": tax, "Total": subtotal + discount + tax}


def render(template, values, rng, severity):
    """Draw a synthetic invoice. Only the resulting grayscale image enters OCR."""
    image = Image.new("L", (template.x + 180, template.y + 7 * template.step + 20), 255)
    draw = ImageDraw.Draw(image)
    draw.text((24, 15), "SYNTHETIC INVOICE", font=font("arial", 22), fill=0)
    draw.text((24, 46), "Line item", font=font("arial", 16), fill=0)
    draw.text((template.x, 46), "Amount (units)", font=font("arial", 16), fill=0)
    for key in template.rows:
        x, y, right, bottom = template.box(key)
        draw.text((24, y + 7), key, font=font("arial", 19), fill=0)
        draw.line((24, bottom + 1, right, bottom + 1), fill=185)
        value = values[key]
        symbols = ("-" if value < 0 else " ") + str(abs(value)).rjust(5)
        for slot, symbol in enumerate(symbols):
            if symbol != " ":
                tile = glyph(template.font, template.size, symbol)
                image.paste(tile, (x + SLOT_W * slot, y))
    if severity == "clean":
        return image
    # Randomly damage rectangular patches inside the amount column, independently of text.
    for _ in range(3 if severity == "light" else 9):
        row = rng.randrange(len(FIELDS))
        x = template.x + rng.randrange(SLOTS) * SLOT_W + rng.randint(3, 10)
        y = template.y + row * template.step + rng.randint(5, 21)
        draw.rectangle((x, y, x + rng.randint(5, 12), y + rng.randint(4, 11)), fill=255)
    image = image.filter(ImageFilter.GaussianBlur(0.7 if severity == "light" else 1.1))
    noise = np.random.default_rng(rng.getrandbits(64)).normal(
        0, 9 if severity == "light" else 17, (image.height, image.width))
    return Image.fromarray(np.clip(np.asarray(image) + noise, 0, 255).astype(np.uint8))


def features(tile):
    # Normalize the ink bounding box to reduce font-size and alignment sensitivity.
    ink = 1 - np.asarray(tile, dtype=np.float32) / 255
    ys, xs = np.where(ink > 0.4)
    if not len(xs):
        return None
    cropped = ink[ys.min():ys.max()+1, xs.min():xs.max()+1]
    return np.asarray(Image.fromarray(cropped).resize((16, 24), Image.Resampling.BILINEAR))


@lru_cache
def prototypes():
    # Neither test font appears in this reference bank.
    references = []
    for face in ("arial", "segoeui", "consola", "verdana", "times"):
        for blur in (0, 0.9):
            references.append(np.stack([
                features(glyph(face, 28, str(i)).filter(ImageFilter.GaussianBlur(blur)))
                for i in range(10)
            ]))
    return np.stack(references)


@dataclass(frozen=True)
class Candidate:
    value: int
    cost: float


def read_cell(image, box):
    """Return up to K numeric readings with additive pixel mismatch costs."""
    left, top, _, bottom = box
    tiles = [image.crop((left + i * SLOT_W, top, left + (i + 1) * SLOT_W, bottom))
             for i in range(SLOTS)]
    sign_ink = np.count_nonzero(np.asarray(tiles[0]) < 145)
    sign_costs = [(1, sign_ink / 20), (-1, max(0, 20 - sign_ink) / 20)]
    digits = []
    for tile in tiles[1:]:
        feature = features(tile)
        if feature is None:
            if digits:
                return []  # missing interior digit, cannot assign a magnitude safely
            continue
        distances = np.mean((prototypes() - feature) ** 2, axis=(2, 3)).min(axis=0)
        digits.append(sorted(enumerate(distances.tolist()), key=lambda pair: pair[1]))
    if not digits:
        return []
    # Keep the K cheapest prefixes after each slot. Cost is independent per glyph.
    prefixes = [(0, 0.0)]
    for options in digits:
        prefixes = sorted(((10 * prefix + digit, cost + extra)
                           for prefix, cost in prefixes for digit, extra in options),
                          key=lambda pair: pair[1])[:K]
    readings = [Candidate(sign * value, cost + penalty)
                for value, cost in prefixes for sign, penalty in sign_costs]
    return sorted(readings, key=lambda c: c.cost)[:K]


def extract(image, template):
    return {key: read_cell(image, template.box(key)) for key in FIELDS}


def valid(values):
    return ((values["Paper"] >= 0) & (values["Ink"] >= 0) & (values["Folders"] >= 0)
            & (values["Tax"] >= 0)
            & (values["Discount"] < 0)
            & (values["Subtotal"] == sum(values[key] for key in ITEMS))
            & (values["Total"] == values["Subtotal"] + values["Discount"] + values["Tax"]))


def rank(candidates):
    """Exhaustive search over the bounded candidate lists, never inventing amounts."""
    if any(not candidates[key] for key in FIELDS):
        return None, "unreadable", None
    arrays = [np.asarray([c.value for c in candidates[key]]) for key in FIELDS]
    grid = dict(zip(FIELDS, np.ix_(*arrays)))
    feasible = np.nonzero(valid(grid))
    if not len(feasible[0]):
        return None, "no consistent reading", None
    costs = sum(np.array([c.cost for c in candidates[key]])[indices]
                for key, indices in zip(FIELDS, feasible))
    order = np.argsort(costs)
    best = order[0]
    gap = float(costs[order[1]] - costs[best]) if len(order) > 1 else None
    baseline_cost = sum(candidates[key][0].cost for key in FIELDS)
    if costs[best] - baseline_cost > MAX_EXTRA_COST:
        return None, "weak visual evidence", gap
    if gap is not None and gap < MARGIN:
        return None, "ambiguous", gap
    result = {key: int(array[indices[best]]) for key, array, indices in zip(FIELDS, arrays, feasible)}
    return result, "accepted", gap


def analyze(image, template):
    candidates = extract(image, template)
    baseline = {key: choices[0].value if choices else None for key, choices in candidates.items()}
    result, status, gap = rank(candidates)
    return {"status": status, "score_gap": gap, "baseline": baseline, "accepted": result,
            "cells": {key: {"box": template.box(key),
                            "candidates": [[c.value, round(c.cost, 5)] for c in choices]}
                      for key, choices in candidates.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--template", required=True, choices=TEMPLATES)
    args = parser.parse_args()
    template = TEMPLATES[args.template]
    with Image.open(args.image) as source:
        image = source.convert("L")
    if image.width < template.x + SLOT_W * SLOTS or image.height < template.box("Total")[3]:
        parser.error("image too small for the supplied template")
    print(json.dumps(analyze(image, template), indent=2))


if __name__ == "__main__":
    main()
