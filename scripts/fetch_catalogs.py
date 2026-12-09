"""Step 1, Source: pull each public catalog and fold variants into products.

python scripts/fetch_catalogs.py      # writes data/catalog.json
"""

import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from flow import config as C  # noqa: E402


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": C.UA, "Accept": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def text(html):
    s = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", html or "", flags=re.I)
    s = unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"[ \t\xa0]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def style(title):
    """One product per style: colour and size live in the title on some stores."""
    t = re.split(r" \| | - | in (?=[A-Z])", title.strip())[0]
    t = re.sub(r"\s*\([^)]*\)\s*", " ", t)
    t = re.sub(r"\s+v\d+(\.\d+)*\b", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\b(F/Q|K/CK|T/TXL|Twin|Queen|King|Full)\b", "", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def is_goods(p):
    t = (p["title"] + " " + (p.get("product_type") or "") + " " + " ".join(p.get("tags") or [])).lower()
    if any(w in t for w in C.NOT_GOODS + C.SKIP_TITLES):
        return False
    if re.search(r"\sx\s", " " + p["title"].lower() + " "):  # a collaboration carries another brand's name
        return False
    prices = [float(v["price"]) for v in p["variants"] if v.get("price")]
    return bool(prices) and max(prices) > 0


def fold(p, cat):
    prices = sorted(float(v["price"]) for v in p["variants"] if v.get("price"))
    return {
        "id": f"{cat['id']}:{p['handle']}",
        "catalog": cat["id"],
        "title": p["title"].strip(),
        "product_type": (p.get("product_type") or "").strip(),
        "tags": sorted(set(p.get("tags") or [])),
        "options": {o["name"]: o["values"][:12] for o in p.get("options", []) if o["name"] != "Title"},
        "body": text(p.get("body_html")),
        "variants": len(p["variants"]),
        "price_usd": prices[len(prices) // 2],
        "url": f"https://{cat['domain']}/products/{p['handle']}",
        "created_at": p.get("created_at"),
    }


def main():
    out = {"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "catalogs": [], "products": []}
    for cat in C.CATALOGS:
        raw, page = [], 1
        while page <= 20:
            got = get(f"https://{cat['domain']}/products.json?limit=250&page={page}")["products"]
            if not got:
                break
            raw += got
            page += 1
            time.sleep(1.5)
        goods = [p for p in raw if is_goods(p)]
        seen, keep = set(), []
        for p in sorted(goods, key=lambda p: p.get("created_at") or "", reverse=True):
            if style(p["title"]) in seen:
                continue
            seen.add(style(p["title"]))
            keep.append(fold(p, cat))
            if len(keep) == C.MAX_PER_CATALOG:
                break
        out["catalogs"].append({**cat, "products_in_feed": len(raw), "goods": len(goods), "kept": len(keep)})
        out["products"] += keep
        print(f"{cat['id']}: {len(raw)} in feed, {len(goods)} goods, {len(keep)} kept")
    (ROOT / "data/catalog.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
