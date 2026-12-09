"""Step 2, Classify: one Message Batches request per product.

    python scripts/classify.py --set cross --runs 3       # runs/cross/run1.json .. run3.json
    python scripts/classify.py --set catalog --runs 1     # runs/catalog/run1.json
    python scripts/classify.py --set cross --only N361396-1,N359450-2 --runs 3   # fix loop

The instructions are one cached system prompt. A run whose prompt, model, effort and inputs
match the file on disk is reused, never paid for twice.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from flow import classify as K, config as C, llm  # noqa: E402


def items(which):
    if which == "cross":
        return [(c["id"], K.case_text(c)) for c in load_cases()]
    prods = json.loads((ROOT / "data/catalog.json").read_text())["products"]
    return [(p["id"], K.product_text(p)) for p in prods]


def load_cases():
    out, seen = [], {}
    for line in (ROOT / "data/cross/cases.jsonl").read_text().splitlines():
        c = json.loads(line)
        seen[c["ruling"]] = seen.get(c["ruling"], 0) + 1
        out.append({**c, "id": f"{c['ruling']}-{seen[c['ruling']]}"})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["cross", "catalog"], required=True)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--only", default="", help="comma-separated ids (fix loop)")
    args = ap.parse_args()
    todo = items(args.set)
    if args.only:
        keep = set(args.only.split(","))
        todo = [t for t in todo if t[0] in keep]
    h = hashlib.sha256(
        (K.INSTRUCTIONS + json.dumps(K.schema()) + C.MODEL + C.EFFORT + json.dumps(todo)).encode()
    ).hexdigest()[:12]
    out_dir = ROOT / "runs" / args.set
    out_dir.mkdir(parents=True, exist_ok=True)
    import anthropic

    client = anthropic.Anthropic()
    for k in range(1, args.runs + 1):
        path = out_dir / (f"fix{k}.json" if args.only else f"run{k}.json")
        if path.exists() and json.loads(path.read_text()).get("prompt") == h:
            print(f"{args.set} {path.name}: reusing (prompt {h})")
            continue
        reqs = [
            (
                i.replace(":", "_").replace(".", "")[:64],
                llm.params(C.MODEL, C.EFFORT, K.INSTRUCTIONS, K.schema(), text, max_tokens=4000),
            )
            for i, text in todo
        ]
        ids = {r[0]: i for r, (i, _) in zip(reqs, todo)}
        out, usage, cost = llm.run_batch(client, reqs)
        res = {ids[i]: v for i, v in out.items()}
        path.write_text(
            json.dumps(
                {"prompt": h, "model": C.MODEL, "effort": C.EFFORT, "usage": usage, "cost_usd": cost, "results": res},
                indent=1,
                sort_keys=True,
            )
            + "\n"
        )
        print(f"{args.set} {path.name}: {len(res)} items, ${cost:.2f}")


if __name__ == "__main__":
    main()
