# Constraint-Guided Financial Document Extraction

*Repository identifier: LedgerLens · Version 1*

LedgerLens reads seven integer amounts from a synthetic invoice image. It ranks OCR alternatives using two accounting equations and sends the entire invoice to review if the evidence is unresolved. The image reader uses fixed positions for each named template. The project is a local experiment in numeric OCR and constrained search.

This AI-assisted V1 is a synthetic-data prototype. It uses a custom digit recognizer and known invoice geometry.

## Run locally

Run these commands from the repository root with Python 3.14.2. The tested environment uses Windows with Arial, Segoe UI, Consolas, Verdana, Times New Roman, Calibri, Tahoma, Georgia and Trebuchet MS installed. On other systems, set the LEDGERLENS_FONT_DIR environment variable to a folder containing the corresponding font files. Different font versions can change the results.

```powershell
python -m pip install -r requirements.txt
python -B ledgerlens.py fixtures/fixed.png --template compact
python -B ledgerlens.py fixtures/review.png --template compact
python -B ledgerlens.py fixtures/wrong.png --template compact
python -B -m unittest -v
python -B benchmark.py --seed 20261230 --size 40
python -B ledgerlens.py holdout/fixed.png --template ledger
python -B benchmark.py --holdout --seed 20261231 --size 40
```

The benchmark prints JSON. To save a new run, add `--save run2` with a fresh directory name. Existing directories are refused. The original results and four PNG examples are in `fixtures/`. The file `examples.json` stores ground truth and expected output for replay. The extraction command reads only the image and the supplied template.

## How the reader works

1. Each template specifies the row order and the coordinates of the amount column. A cell contains a sign slot and five right-aligned digit slots. Each output box is in image pixels with left and top inclusive and right and bottom exclusive.
2. The recognizer crops each digit to its ink bounds and resizes to 16 × 24. It scores each digit by the minimum mean squared pixel difference across five reference fonts at two blur levels. The sign cost uses dark pixel count. These costs are heuristic distances.
3. For each digit position, the reader keeps the five cheapest partial numbers. Since each prefix has the same possible suffixes and costs add, a discarded prefix cannot beat the five retained prefixes with the same suffix. The baseline takes the cheapest reading independently in each cell.
4. The ranker checks up to 5⁷ = 78,125 combinations. Paper, Ink, Folders and Tax must be nonnegative. Discount must be negative. Subtotal equals the three item amounts added together. Total equals Subtotal + Discount + Tax. Only OCR candidates are eligible.
5. The lowest-cost feasible combination wins unless its cost increase over the independent baseline exceeds 0.65 or its lead over the next feasible assignment is below 0.04. Missing candidates and infeasible equations also trigger review. A null score gap means there was no runner-up to compare. Review returns a null accepted table and preserves the baseline and candidate lists.

## Held-out template results

After freezing the reference bank, search and thresholds, I added two new layouts. Ledger uses Georgia and Receipt uses Trebuchet MS. Both have new row order, spacing and column positions. The input template name supplies geometry. The test uses seed 20261231 with 40 invoices per group. See holdout/results.json and holdout/examples.json.

| Template and noise | Baseline, all cells | Baseline, accepted subset | Ranked, accepted subset | Review count |
|---|---:|---:|---:|---:|
| Ledger clean | 100% | 100% | 100% | 0/40 |
| Ledger light | 92.50% | 94.54% | 100% | 6/40 |
| Ledger heavy | 76.43% | 88.31% | 94.81% | 29/40 |
| Receipt clean | 100% | 100% | 100% | 0/40 |
| Receipt light | 96.07% | 96.91% | 99.23% | 3/40 |
| Receipt heavy | 82.14% | 87.14% | 97.14% | 20/40 |
| Overall | 91.19% | 96.23% | 99.22% | 58/240 |

The baseline got 1,532 of 1,680 cells right. Candidate recall was 96.19%. On the 182 accepted invoices, errors fell from 48 to 10 of 1,274 cells (79.17% relative reduction). The ranker fixed 43 cells, broke five correct readings and changed four wrong readings to other wrong values. False corrections were 5/52 edits (9.62%). It accepted 177 exact invoices and five incorrect ones. Review covered 44 infeasible and 14 ambiguous invoices. Across the entire set, 75.24% of cells were correct and accepted.

The baseline and ranked predictions use identical pixels and candidates. The matched comparison measures changes on accepted cases. It does not measure whether the review policy outperforms OCR confidence at the same coverage.

## Development layout results

Seed 20261230 generated 40 invoices for each of six groups. The compact and wide layouts use different row orders, spacing, and fonts. Calibri and Tahoma are absent from the reference bank. The first pilot used seed 20261229 on these same layout families and motivated expanding the reference fonts. The final seed holds out new values and noise patterns. This is a template transfer experiment with known geometry and prior exposure to the test families during development.

Light and heavy degradation apply random white patches, blur and pixel noise. Each invoice contributes seven cells. The baseline picks the top reading from the same OCR pass used by the ranker.

| Template and noise | Baseline, all cells | Baseline, accepted subset | Ranked, accepted subset | Review count |
|---|---:|---:|---:|---:|
| Compact clean | 100% | 100% | 100% | 0/40 |
| Compact light | 91.43% | 92.86% | 96.43% | 4/40 |
| Compact heavy | 61.79% | 71.43% | 100% | 39/40 |
| Wide clean | 100% | 100% | 100% | 0/40 |
| Wide light | 95.71% | 96.83% | 100% | 4/40 |
| Wide heavy | 81.07% | 87.30% | 96.83% | 22/40 |
| Overall | 88.33% | 96.32% | 98.91% | 69/240 |

- Overall baseline accuracy was 1,484/1,680. Candidate recall was 1,593/1,680.
- Coverage was 171/240 invoices (71.25%). On these invoices errors fell from 44 to 13 out of 1,197 cells, a 70.45% relative reduction. Across all cells, 1,184/1,680 were both correct and accepted.
- Of 46 changed cells, 38 were fixes, seven were false corrections from correct to incorrect (15.22% of edits), and one changed between two incorrect values.
- The baseline got 134 invoices entirely correct. The ranker accepted 165 exactly correct invoices and six incorrect invoices. It sent 50 infeasible and 19 ambiguous invoices to review.
- Compact heavy accepted just one invoice. Its 100% accepted accuracy covers seven cells.

## Inspect the failure cases

In `fixtures/fixed.png`, the tax reading changes from 34 to 54 because 20,259 − 77 + 54 = 20,236. In `fixtures/wrong.png`, the ranker changes Ink from 1,565 to 1,555 and Discount from −121 to −111. The two errors cancel, while the subtotal remains wrong. Both equations pass. Arithmetic consistency alone cannot guarantee accuracy.

## Limits and next experiments

The reader assumes aligned, upright images, known layout and fixed-width integer slots. It has no PDF ingestion, automatic template selection, label recognition, decimal support, or general financial statement parser. There is no evaluation on genuine scans. Font versions and library versions may affect rasterization.

First compare OCR-only rejection against constrained rejection at equal coverage on new layouts. Tune thresholds on separate development data and measure false corrections by noise level. Then replace fixed positions with detected rows and columns and evaluate against annotated financial tables, tracking layout and recognition errors independently.
