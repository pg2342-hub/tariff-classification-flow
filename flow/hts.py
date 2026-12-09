"""Step 3, Duty: the frozen HTS release, read as a tree.

Every lookup here is plain code over data/hts.json (USITC HTS REST API export). Nothing
is guessed: a code that is not a 10-digit line of this release is reported as invalid.
"""

import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digits(code):
    return re.sub(r"\D", "", code or "")


def dotted(d):
    d = digits(d)
    parts = [d[:4], d[4:6], d[6:8], d[8:10]]
    return ".".join(p for p in parts if p)


@lru_cache(maxsize=1)
def load(path=None):
    data = json.loads(Path(path or ROOT / "data/hts.json").read_text())
    rows, stack, by, order = data["rows"], [], {}, []
    for r in rows:
        ind = int(r["indent"] or 0)
        while stack and stack[-1][0] >= ind:
            stack.pop()
        stack.append((ind, r["description"].strip()))
        if r["htsno"]:
            d = digits(r["htsno"])
            by[d] = {**r, "digits": d, "path": [s for _, s in stack]}
        order.append((digits(r["htsno"]), ind, r["description"].strip(), r["general"]))
    return {
        "order": order,
        "release": data["release"],
        "release_title": data.get("release_title", ""),
        "release_start": data.get("release_start", ""),
        "by": by,
    }


def line(code):
    return load()["by"].get(digits(code))


def is_valid10(code):
    d = digits(code)
    return len(d) == 10 and d in load()["by"]


def description(code):
    r = line(code)
    return " > ".join(p.rstrip(":") for p in r["path"]) if r else ""


def rate_line(code):
    """The line that carries the column 1 general rate: the code itself or its nearest parent."""
    d = digits(code)
    by = load()["by"]
    for n in (10, 8, 6, 4):
        r = by.get(d[:n])
        if r and r["general"]:
            return r
    return None


def parse_rate(text):
    """'16%' -> (16.0, False); '20¢/kg + 7%' -> (7.0, True); 'Free' -> (0.0, False)."""
    t = (text or "").strip()
    if not t:
        return None, False
    if t.lower().startswith("free"):
        return 0.0, False
    m = re.search(r"([\d.]+)\s*%", t)
    ad = float(m.group(1)) if m else None
    specific = bool(re.search(r"[¢$]", t))
    if ad is None and specific:
        ad = 0.0
    return ad, specific


def duty(code):
    """Column 1 general rate for a 10-digit line, with any chapter 99 pointer the release prints."""
    r = rate_line(code)
    if not r:
        return None
    ad, specific = parse_rate(r["general"])
    notes = [
        f["value"].strip()
        for f in (r["footnotes"] or [])
        if "general" in f.get("columns", []) and "9903" in f.get("value", "")
    ]
    return {
        "rate_line": dotted(r["digits"]),
        "general": r["general"],
        "ad_valorem_pct": ad,
        "has_specific": specific,
        "chapter99_note": "; ".join(notes),
    }


def stat_lines(code8):
    """The 10-digit lines under an 8-digit subheading (what a person picks from)."""
    d = digits(code8)[:8]
    by = load()["by"]
    return [(dotted(k), v["path"][-1]) for k, v in sorted(by.items()) if len(k) == 10 and k.startswith(d)]


def outline(subheadings):
    """The schedule text a person would read to pick the line: every 8-digit line of each proposed
    heading with its rate, and the 10-digit lines under the proposed 6-digit subheadings."""
    subs = {digits(x)[:6] for x in subheadings if len(digits(x)) >= 6}
    heads = sorted({x[:4] for x in subs})
    order = load()["order"]
    out = []
    for h in heads:
        pending = []
        for i, (d, ind, desc, gen) in enumerate(order):
            if not d:
                pending.append((ind, desc))
                continue
            keep = d.startswith(h) and (len(d) <= 8 or d[:6] in subs)
            if keep:
                for pind, pdesc in pending:
                    out.append(f"{'':13} {'  ' * pind}{pdesc}")
                rate = f" [{gen}]" if gen else ""
                out.append(f"{dotted(d):13} {'  ' * ind}{desc}{rate}")
            pending = []
    return "\n".join(out)
