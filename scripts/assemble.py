"""Step 5, Output: per-SKU table, per-catalog summary, exception queue, and the validation score.

    python scripts/assemble.py        # reads runs/, writes out/

Pure code over the recorded runs: no model calls, same bytes every time.
"""

import csv
import io
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from flow import classify as K, config as C, hts  # noqa: E402
from scripts.classify import load_cases  # noqa: E402

OUT = ROOT / "out"


def runs(which, prefix="run"):
    d = ROOT / "runs" / which
    return [json.loads(p.read_text()) for p in sorted(d.glob(f"{prefix}*.json"))] if d.exists() else []


def agree(a, b, n):
    a, b = hts.digits(a), hts.digits(b)
    return len(a) >= n and a[:n] == b[:n]


def pct(x, n):
    return round(100 * x / n, 1) if n else 0.0


def score_cross(which="cross"):
    cases = load_cases()
    rs = runs(which)
    per_run, rows = [], []
    for k, r in enumerate(rs, 1):
        recs = [
            (c, K.check(r["results"].get(c["id"]), K.case_text(c), r.get("first_pass", {}).get(c["id"]))) for c in cases
        ]
        n = len(recs)
        wrong = [(c, x) for c, x in recs if not agree(x["hts10"], c["code"], 10)]
        wrong_caught = [1 for _, x in wrong if x["route"] == "review"]
        auto = [(c, x) for c, x in recs if x["route"] == "auto"]
        auto_right = [1 for c, x in auto if agree(x["hts10"], c["code"], 10)]
        per_run.append(
            {
                "run": k,
                "cases": n,
                "agree_4": pct(sum(agree(x["hts10"], c["code"], 4) for c, x in recs), n),
                "agree_6": pct(sum(agree(x["hts10"], c["code"], 6) for c, x in recs), n),
                "agree_10": pct(sum(agree(x["hts10"], c["code"], 10) for c, x in recs), n),
                "wrong_10": len(wrong),
                "wrong_caught": len(wrong_caught),
                "auto": len(auto),
                "auto_right_10": len(auto_right),
                "invalid_codes": sum(1 for _, x in recs if not hts.is_valid10(x["hts10"])),
            }
        )
        for c, x in recs:
            rows.append(
                {
                    "run": k,
                    "id": c["id"],
                    "category": c["category"],
                    "item": c["item"],
                    "ruling_code": c["code"],
                    "model_code": x["hts10"],
                    "match": 10
                    if agree(x["hts10"], c["code"], 10)
                    else 6
                    if agree(x["hts10"], c["code"], 6)
                    else 4
                    if agree(x["hts10"], c["code"], 4)
                    else 0,
                    "route": x["route"],
                    "reasons": " | ".join(x["reasons"]),
                }
            )
    stable = 0
    if len(rs) >= 2:
        by = {}
        for row in rows:
            by.setdefault(row["id"], set()).add(row["model_code"])
        stable = sum(1 for v in by.values() if len(v) == 1)
    mean = {}
    for key in ("agree_4", "agree_6", "agree_10"):
        vals = [p[key] for p in per_run]
        mean[key] = round(math.fsum(vals) / len(vals), 1) if vals else 0.0
    by_cat = {}
    for row in rows:
        b = by_cat.setdefault(row["category"], {"n": 0, "10": 0, "6": 0, "4": 0})
        b["n"] += 1
        for d in (10, 6, 4):
            b[str(d)] += row["match"] >= d
    by_cat = {
        k: {
            "cases_x_runs": v["n"],
            "agree_4": pct(v["4"], v["n"]),
            "agree_6": pct(v["6"], v["n"]),
            "agree_10": pct(v["10"], v["n"]),
        }
        for k, v in sorted(by_cat.items())
    }
    return {
        "cases": len(cases),
        "rulings": len({c["ruling"] for c in cases}),
        "runs": per_run,
        "mean": mean,
        "same_code_all_runs": stable,
        "by_category": by_cat,
    }, rows


def catalog():
    rs = runs("catalog")
    if not rs:
        return None, [], []
    r = rs[0]
    prods = json.loads((ROOT / "data/catalog.json").read_text())["products"]
    label = {c["id"]: c["label"] for c in C.CATALOGS}
    skus, summary = [], {}
    for p in prods:
        x = K.check(r["results"].get(p["id"]), K.product_text(p), r.get("first_pass", {}).get(p["id"]))
        d = x["duty"] or {}
        skus.append(
            {
                "id": p["id"],
                "catalog": p["catalog"],
                "title": p["title"],
                "price_usd": p["price_usd"],
                "hts10": x["hts10"],
                "description": hts.description(x["hts10"])[-140:],
                "general_rate": d.get("general", ""),
                "ad_valorem_pct": d.get("ad_valorem_pct"),
                "specific_part": d.get("has_specific", False),
                "chapter99_note": d.get("chapter99_note", ""),
                "route": x["route"],
                "confidence": x.get("confidence", ""),
                "question": x["question"],
                "reasons": " | ".join(x["reasons"]),
                "options": " ; ".join(f"{a} {b}" for a, b in x["options"][:8]),
                "reasoning": x.get("reasoning", ""),
            }
        )
    for cid in [c["id"] for c in C.CATALOGS]:
        mine = [s for s in skus if s["catalog"] == cid]
        valid = [s for s in mine if s["ad_valorem_pct"] is not None]
        rates = sorted(s["ad_valorem_pct"] for s in valid)
        reasons = Counter()
        for s in mine:
            for part in s["reasons"].split(" | "):
                if part:
                    reasons[part.split(":")[0].split(" is not a")[0] if "is not a" in part else part.split(":")[0]] += 1
        summary[cid] = {
            "label": label[cid],
            "products": len(mine),
            "auto": sum(s["route"] == "auto" for s in mine),
            "review": sum(s["route"] == "review" for s in mine),
            "chapters": dict(Counter(hts.digits(s["hts10"])[:2] for s in mine).most_common()),
            "median_ad_valorem_pct": statistics.median(rates) if rates else None,
            "max_ad_valorem_pct": max(rates) if rates else None,
            "with_specific_part": sum(bool(s["specific_part"]) for s in valid),
            "with_chapter99_note": sum(bool(s["chapter99_note"]) for s in valid),
            "review_reasons": dict(reasons.most_common(8)),
        }
    exceptions = [s for s in skus if s["route"] == "review"]
    return summary, skus, exceptions


def spend():
    parts = []
    for p in sorted((ROOT / "runs").glob("*/*.json")):
        r = json.loads(p.read_text())
        parts.append({"file": str(p.relative_to(ROOT)), "cost_usd": r["cost_usd"], "usage": r["usage"]})
    return {"files": parts, "total_usd": round(math.fsum(x["cost_usd"] for x in parts), 2)}


def write_csv(path, rows):
    if not rows:
        path.unlink(missing_ok=True)
        return
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    path.write_text(buf.getvalue())


def main():
    OUT.mkdir(exist_ok=True)
    score, rows = score_cross()
    base, base_rows = score_cross("cross_memory")
    score["memory_only_baseline"] = {"runs": base["runs"], "mean": base["mean"], "by_category": base["by_category"]}
    summary, skus, exc = catalog()
    meta = {
        "hts_release": hts.load()["release"],
        "hts_release_start": hts.load()["release_start"],
        "model": C.MODEL,
        "effort": C.EFFORT,
    }
    (OUT / "cross_score.json").write_text(json.dumps({**meta, **score}, indent=1, sort_keys=True) + "\n")
    write_csv(OUT / "cross_cases.csv", rows)
    write_csv(OUT / "cross_memory_cases.csv", base_rows)
    if summary is not None:
        (OUT / "catalog_summary.json").write_text(
            json.dumps({**meta, "catalogs": summary}, indent=1, sort_keys=True) + "\n"
        )
        write_csv(OUT / "skus.csv", skus)
        write_csv(OUT / "exceptions.csv", exc)
    (OUT / "spend.json").write_text(json.dumps(spend(), indent=1, sort_keys=True) + "\n")
    print(json.dumps(score["mean"]), "runs:", len(score["runs"]))


if __name__ == "__main__":
    main()
