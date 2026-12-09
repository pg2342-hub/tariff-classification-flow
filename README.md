# Tariff Classification Flow

[![ci](https://github.com/pg2342-hub/tariff-classification-flow/actions/workflows/ci.yml/badge.svg)](https://github.com/pg2342-hub/tariff-classification-flow/actions/workflows/ci.yml)

A brand that imports what it sells needs a 10-digit HTS code and a duty rate for every product, and the facts that decide the code (fiber content, knit or woven, outer sole material, value per pair) are scattered across product listings or missing entirely. This flow reads a real product catalog, has Claude propose the code with the facts it relied on, checks every answer in code against the official tariff schedule, and sends anything it cannot stand behind to a person with the one question that would settle it.

Demo page: https://pranavgudise.dev/tariff-classification-flow/

## The flow

| Step | What happens | Code |
| --- | --- | --- |
| 1. Source | Public Shopify catalogs, variants folded into one product per style, gift cards and services dropped, 150 newest styles per catalog | `scripts/fetch_catalogs.py` |
| 2. Classify | A first pass names the 6-digit subheading (or two, when it is unsure); code pulls those lines from the frozen schedule; a second pass picks the 10-digit line from that text and gives the reasoning, the facts used (each quoted from the listing), the facts missing, a confidence and a question | `flow/classify.py`, `scripts/classify.py` |
| 3. Look up duty | Column 1 general rate from the frozen HTS release, read up the tree from the 10-digit line; chapter 99 pointers printed in the release are carried as notes | `flow/hts.py` |
| 4. Exceptions | Code routes to a person: a code that is not a line in the release, a quote that is not in the listing, a missing fact, confidence below high, two possible subheadings named in the first pass, or a rate line that depends on customs value | `flow/classify.py` |
| 5. Output | Per-SKU table, per-catalog summary, exception queue, validation score, spend | `scripts/assemble.py`, `out/` |

## Results

Validation, 84 products from 55 CBP New York ruling letters (Apr 2025 to Aug 2026), three runs:

| | Heading (4 digits) | Subheading (6 digits) | Full code (10 digits) |
| --- | --- | --- | --- |
| From memory (one run) | 83.3% | 76.2% | 32.1% |
| Reading the schedule (mean of three runs) | 81.7% | 76.6% | 63.9% |

- From memory, 19 of 84 codes were not a line in the schedule at all; reading the schedule, 5 across three runs.
- The exception rules sent 80 of the 91 wrong full codes (three runs) to a person. Of the 55 answers coded with no person, 44 match CBP to all 10 digits.
- The same code came back on all three runs for 67 of 84 cases.

Catalogs, 600 products: 63 coded with no person (men's apparel 41, footwear and leather goods 18, home textiles 4, men's and women's apparel 0). The rest go to a person, most because the listing does not state fiber content, knit or woven construction, or the material of the upper and sole. Median column 1 rate on the lines chosen: 16.5% (both apparel catalogs), 8.5% (footwear and leather goods), 6.7% (home textiles).

Claude calls for everything in `runs/` cost $10.06 (`out/spend.json`).

## Data

- Catalogs: public `/products.json` feeds of four mid-market direct-to-consumer brands (men's apparel, men's and women's apparel, footwear and leather goods, home textiles), fetched 2026-12-09. Domains are in `flow/config.py`.
- Tariff schedule: 2026 HTS Revision 24 (effective 2026-12-07), all chapters exported from the USITC HTS REST API on 2026-12-09.
- Validation: 84 products described in 55 New York ruling letters dated April 2025 to August 2026 from CBP's Customs Rulings Online Search System, transcribed by hand to the product facts only (no codes, no reasoning, no importer names). `data/cross/cases.jsonl`.

## Scope

The duty shown is the column 1 general rate. Additional duties by country of origin (chapter 99) change often and are not computed; where the release prints a chapter 99 pointer on a line, the pointer is shown as a note. A retail price is not a customs value, so no landed-cost figure is computed.

## Run it yourself

```bash
pip install -r requirements.txt
python scripts/fetch_catalogs.py
python scripts/fetch_hts.py
ANTHROPIC_API_KEY=... python scripts/classify.py --set cross --runs 3
ANTHROPIC_API_KEY=... python scripts/classify.py --set catalog --runs 1
python scripts/assemble.py
pytest -q
```

Model calls go through the Message Batches API. A run whose prompt, model and inputs match the file in `runs/` is reused, never paid for twice. CI runs the tests and re-scores the recorded answers in code (no API calls) to confirm the committed outputs rebuild byte for byte.
