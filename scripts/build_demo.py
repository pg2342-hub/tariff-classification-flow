"""Build docs/index.html from the recorded runs (no model calls).

python scripts/build_demo.py
"""

import json
import statistics
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from flow import classify as K, config as C, hts  # noqa: E402
from scripts.assemble import agree, runs  # noqa: E402
from scripts.classify import load_cases  # noqa: E402

REASONS = [
    ("Code or quote failed a check", ("is not a 10-digit line", "no usable answer", "quoted a fact")),
    ("Rate depends on value per pair or unit", ("depends on customs value",)),
    ("A fact is missing from the listing", ("missing:",)),
    ("Two subheadings possible", ("two possible subheadings",)),
    ("Model not sure", ("confidence",)),
]


def primary(reasons):
    for label, keys in REASONS:
        if any(k in r for r in reasons for k in keys):
            return label
    return ""


def fmt_pct(x):
    return f"{x:g}"


def catalogs():
    r = runs("catalog")[0]
    prods = json.loads((ROOT / "data/catalog.json").read_text())["products"]
    out = []
    for c in C.CATALOGS:
        skus = []
        for p in [p for p in prods if p["catalog"] == c["id"]]:
            x = K.check(r["results"].get(p["id"]), K.product_text(p), r.get("first_pass", {}).get(p["id"]))
            d = x["duty"] or {}
            path = hts.description(x["hts10"]) if hts.is_valid10(x["hts10"]) else ""
            skus.append(
                {
                    "id": p["id"],
                    "title": p["title"],
                    "url": p["url"],
                    "route": x["route"],
                    "code": x["hts10"],
                    "path": path,
                    "short": path.split(" > ")[-1][:90] if path else "",
                    "rate": d.get("general", ""),
                    "adv": d.get("ad_valorem_pct"),
                    "specific": d.get("has_specific", False),
                    "ch99": d.get("chapter99_note", ""),
                    "reasoning": x.get("reasoning", ""),
                    "facts": [f'"{f["quote"]}" ({f["fact"]})' for f in x.get("facts_used", [])],
                    "reasons": x["reasons"],
                    "why": primary(x["reasons"]),
                    "question": x["question"],
                    "options": [f"{a} {b}" for a, b in x["options"][:12]],
                }
            )
        skus.sort(
            key=lambda s: (
                s["route"] != "review",
                [lab for lab, _ in REASONS].index(s["why"]) if s["why"] else 9,
                s["title"],
            )
        )
        rated = [s for s in skus if s["adv"] is not None]
        rates = [s["adv"] for s in rated]
        out.append(
            {
                "id": c["id"],
                "label": c["label"],
                "products": len(skus),
                "auto": sum(s["route"] == "auto" for s in skus),
                "review": sum(s["route"] == "review" for s in skus),
                "reasons": Counter(s["why"] for s in skus if s["route"] == "review").most_common(),
                "coded": len(rated),
                "median": statistics.median(rates) if rates else None,
                "max": max(rates) if rates else None,
                "specific": sum(s["specific"] for s in rated),
                "ch99": sum(bool(s["ch99"]) for s in rated),
                "skus": skus,
            }
        )
    return out


def cross():
    cases = load_cases()
    rs = runs("cross")
    base = runs("cross_memory")[0]
    score = json.loads((ROOT / "out/cross_score.json").read_text())
    rows = []
    for c in cases:
        per = []
        for r in rs:
            x = K.check(r["results"].get(c["id"]), K.case_text(c), r.get("first_pass", {}).get(c["id"]))
            per.append({"code": x["hts10"], "route": x["route"], "ok": agree(x["hts10"], c["code"], 10)})
        n_ok = sum(p["ok"] for p in per)
        bad_auto = any(p["route"] == "auto" and not p["ok"] for p in per)
        cls = "cx" if bad_auto else "c3" if n_ok == len(per) else "c12" if n_ok else "c0"
        label = {
            "cx": "wrong and coded with no person",
            "c3": "right on all runs",
            "c12": "right on some runs",
            "c0": "wrong, sent to a person",
        }[cls]
        rows.append(
            {
                "id": c["id"],
                "ruling": c["ruling"],
                "date": c["date"],
                "cat": c["category"],
                "item": c["item"],
                "code": c["code"],
                "cls": cls,
                "label": label,
                "runs": [{"code": p["code"], "route": p["route"]} for p in per],
            }
        )
    R = score["runs"]
    wrong = sum(x["wrong_10"] for x in R)
    caught = sum(x["wrong_caught"] for x in R)
    auto = sum(x["auto"] for x in R)
    auto_ok = sum(x["auto_right_10"] for x in R)
    inv_g = sum(x["invalid_codes"] for x in R)
    inv_m = base and sum(
        1 for c in cases if not hts.is_valid10(hts.dotted((base["results"].get(c["id"]) or {}).get("hts10", "")))
    )
    mem = score["memory_only_baseline"]["mean"]
    g = score["mean"]
    n = len(cases)
    stats = [
        [
            f"{fmt_pct(g['agree_10'])}%",
            f"of full 10-digit codes match the CBP ruling, mean of {len(R)} runs (from memory: {fmt_pct(mem['agree_10'])}%)",
        ],
        [
            f"{inv_m} <small>then {inv_g}</small>",
            f"codes that are not a line in the schedule: {inv_m} in one run from memory, {inv_g} in {len(R)} runs reading it",
        ],
        [f"{caught} <small>of {wrong}</small>", f"wrong full codes sent to a person, across {len(R)} runs"],
        [f"{auto_ok} <small>of {auto}</small>", "answers coded with no person that match CBP to all 10 digits"],
    ]
    stable = score["same_code_all_runs"]
    point = (
        f"From memory, Claude named the right heading for {fmt_pct(mem['agree_4'])}% of {n} products CBP has ruled on, "
        f"but the full 10-digit code for only {fmt_pct(mem['agree_10'])}%, and {inv_m} of its codes do not exist in the schedule. "
        f"Given the schedule's own lines for the subheading it named, it matched the full code {fmt_pct(g['agree_10'])}% of the time. "
        f"The exception rules sent {caught} of the {wrong} wrong answers to a person."
    )
    note = (
        f"Each case is a product from a 2025 or 2026 CBP New York ruling letter ({score['rulings']} letters), described with the ruling's "
        "product facts only: no code, no reasoning and no importer. A full code that differs from the ruling is counted wrong even where "
        "only the statistical suffix differs, which changes the paperwork but not the duty. "
        f"The same code came back on all {len(R)} runs for {stable} of {n} cases. "
        "Some of these rulings were published before the model's training data ends, so memory may help it on those."
    )
    return {
        "memory": mem,
        "grounded": g,
        "stats": stats,
        "cases": rows,
        "point": point,
        "note": note,
        "wrong": wrong,
        "caught": caught,
        "auto": auto,
        "auto_ok": auto_ok,
    }


def main():
    cats = catalogs()
    V = cross()
    allsk = [s for c in cats for s in c["skus"]]
    total = len(allsk)
    review = [s for s in allsk if s["route"] == "review"]
    reasons = Counter(s["why"] for s in review).most_common()
    ex = []
    for lab, _ in reasons:
        for s in review:
            if (
                s["why"] == lab
                and s["question"]
                and len(s["question"]) < 220
                and "no usable answer" not in s["reasons"][0]
            ):
                cl = next(c["label"] for c in cats if s in c["skus"])
                ex.append({"q": s["question"], "title": s["title"], "label": cl.lower()})
                break
    auto_n = total - len(review)
    questions = {
        "point": f"Of {total} products, {len(review)} go to a person and {auto_n} are coded with no one. "
        "Every product that goes to a person carries the reason and one question for the supplier or merchandiser. "
        "Reasons below count each product once, by the first rule it failed.",
        "reasons": reasons,
        "examples": ex,
    }
    spend = json.loads((ROOT / "out/spend.json").read_text())
    cat_meta = json.loads((ROOT / "data/catalog.json").read_text())
    rel = hts.load()
    data = {
        "catalogs": cats,
        "cross": V,
        "questions": questions,
        "ratenote": (
            f"Rates are the column 1 general rate in {rel['release_title']} (in effect from {rel['release_start']}) for the line "
            "chosen, including lines that went to a person. Additional duties by country of origin under chapter 99 are not computed; "
            "where the schedule prints a chapter 99 pointer on the line, the count is in the last column. A retail price is not a "
            "customs value, so no landed cost is shown."
        ),
        "datanote": (
            f"Catalogs are the public product feeds of four direct-to-consumer brands, fetched {cat_meta['fetched_at'][:10]}; the "
            "domains are in the repo's config. Tariff lines and rates come from the USITC HTS REST API. Validation cases are product "
            "facts from CBP New York ruling letters (Customs Rulings Online Search System), transcribed by hand. Nothing is synthetic. "
            f"Codes are model output for a broker to review, not rulings. Claude calls for everything on this page cost "
            f"${spend['total_usd']:.2f}."
        ),
    }
    desc = (
        f"Claude classifies {total} real catalog products to 10-digit HTS codes, code checks every answer against the 2026 schedule, "
        f"and {len(review)} go to a person with a question; on 84 CBP rulings, full codes match {fmt_pct(V['grounded']['agree_10'])}% "
        f"reading the schedule against {fmt_pct(V['memory']['agree_10'])}% from memory."
    )
    tpl = (ROOT / "docs/template.html").read_text()
    html = tpl.replace(
        "/*DATA*/null", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    )
    html = html.replace("/*DESC*/", desc)
    for bad in ("—", "–"):
        html = html.replace(bad, ", ")
    out = ROOT / "docs/index.html"
    out.write_text(html)
    (ROOT / "docs/.nojekyll").write_text("")
    chrome = Path.home() / "src-ro/build-standards/templates/demo_chrome.py"
    local = ROOT / "scripts/demo_chrome.py"
    tool = local if local.exists() else chrome
    if tool.exists():
        subprocess.run([sys.executable, str(tool), str(out), "--repo", "tariff-classification-flow"], check=True)
    print("docs/index.html", len(html), "bytes")


if __name__ == "__main__":
    main()
