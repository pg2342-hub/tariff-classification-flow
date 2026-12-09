"""Step 2, Classify, and Step 4, Exceptions.

The model proposes one 10-digit HTS line per product and says which product facts it used.
Code then checks the answer against the frozen HTS release and the product text, and sends
anything it cannot stand behind to the exception queue with the question a person must answer.
"""

import re

from flow import config as C, hts

FIRST_PASS = """You classify consumer products for U.S. import under the Harmonized Tariff Schedule of the United States (HTSUS). This is the first of two passes: name the 6-digit subheading (dddd.dd) that most likely applies, by the General Rules of Interpretation, using only facts stated in the product text. If a second subheading is a real possibility (for example knit or woven is not stated, or the garment could be a tank top or another knit top), name it too. Give at most two, most likely first. Answer with the subheadings only."""


def first_schema():
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["subheadings"],
        "properties": {"subheadings": {"type": "array", "items": {"type": "string"}}},
    }


def with_schedule(text, subheadings):
    """The second-pass input: the product text, then the schedule lines a person would read."""
    out = hts.outline(subheadings[:2])
    return f"{text}\n\nTARIFF SCHEDULE LINES ({hts.load()['release_title']}) for the subheadings proposed in the first pass:\n{out or '(none of the proposed subheadings exist)'}"


INSTRUCTIONS = """You classify consumer products for U.S. import under the Harmonized Tariff Schedule of the United States (HTSUS). A licensed customs broker reviews anything you are not sure of, so say plainly when the facts are not enough.

For the product you are given:

1. Apply the General Rules of Interpretation in order: heading first (GRI 1, with section and chapter notes), then subheading. Use only facts stated in the product text. Do not assume a fiber content, a construction (knit or woven), a gender, an outer sole material, or a value that the text does not give.
2. Give hts10: the full 10-digit statistical line, formatted dddd.dd.dd.dd. The schedule lines for the subheadings proposed in a first pass follow the product text; pick hts10 from the 10-digit lines shown there when one fits. If none fits, give your best line, set confidence low, and say which subheading you would check instead. Give your best line even when a fact is missing, and list that fact in missing_facts.
3. reasoning: at most two plain sentences: the heading and why, then the line.
4. facts_used: up to four product facts that decided the code, with quote copied exactly, character for character, from the product text (a short phrase is enough). Never quote words that are not in the text.
5. missing_facts: each fact a broker would need that the text does not state and that could change the 10-digit line (for example "fiber content by weight", "knit or woven", "men's or women's", "outer sole material", "upper material by surface area", "customs value per pair"). Empty when nothing is missing.
6. confidence: high only when the stated facts settle every digit; medium when a statistical suffix or one fact is uncertain; low when the heading itself is uncertain.
7. question: when anything is missing or uncertain, the one question to send the supplier or merchandiser that would settle it. Empty when confidence is high.

Rules that often decide these goods:
- Chapter 61 is knitted or crocheted apparel; chapter 62 is not knitted. Chapter 63 covers made-up textile articles such as bed linen, towels, blankets and curtains. Chapter 64 is footwear, classified by outer sole and upper material (upper by external surface area, outer sole by the material in contact with the ground). Heading 4202 covers bags, cases and wallets by outer surface material. Hats are in chapter 65.
- Fiber content decides the subheading by the fiber that predominates by weight. Garments for women and for men are separate lines.
- Several footwear and leather goods lines depend on the customs value per pair or per unit. A retail price is not the customs value. If the line depends on value, say so in missing_facts.
- A product name or marketing phrase is not a fact about material or construction."""


def schema():
    fact = {
        "type": "object",
        "additionalProperties": False,
        "required": ["fact", "quote"],
        "properties": {"fact": {"type": "string"}, "quote": {"type": "string"}},
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["hts10", "reasoning", "facts_used", "missing_facts", "confidence", "question"],
        "properties": {
            "hts10": {"type": "string"},
            "reasoning": {"type": "string"},
            "facts_used": {"type": "array", "items": fact},
            "missing_facts": {"type": "array", "items": {"type": "string"}},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "question": {"type": "string"},
        },
    }


def product_text(p):
    """What the model sees for a catalog product: the listing as the brand wrote it."""
    keep_tags = [
        t
        for t in p["tags"]
        if re.fullmatch(r"[A-Za-z][A-Za-z &'/:-]*", t)
        and not t.lower().startswith(("sizing", "weight", "parent", "b2b", "retail"))
    ]
    opts = "; ".join(f"{k}: {', '.join(v[:12])}" for k, v in p["options"].items() if k.lower() != "title")
    body = p["body"][: C.MAX_BODY_CHARS]
    lines = [f"Title: {p['title']}", f"Product type: {p['product_type']}"]
    if keep_tags:
        lines.append("Tags: " + "; ".join(keep_tags[:25]))
    if opts:
        lines.append("Options: " + opts)
    lines.append("Description: " + (body or "(none given)"))
    return "\n".join(lines)


def case_text(c):
    """What the model sees for a validation case: the product facts only, never the ruling's code."""
    return "Description: " + c["description"]


def _norm(s):
    s = s.lower().replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip()


def check(answer, text, first_pass=None):
    """Code checks on one answer. Returns the routed record (auto or review) with reasons."""
    if not answer or "error" in answer:
        return {
            "hts10": "",
            "route": "review",
            "reasons": ["no usable answer from the model"],
            "question": "Classify by hand.",
            "options": [],
            "duty": None,
        }
    code = hts.dotted(answer["hts10"])
    reasons, options = [], []
    question = answer.get("question", "").strip()
    if not hts.is_valid10(code):
        reasons.append(f"{code} is not a 10-digit line in {hts.load()['release']}")
        options = hts.stat_lines(code) if hts.line(hts.digits(code)[:8]) else []
        if not question:
            question = "Which statistical line applies?" if options else "Which heading applies?"
    t = _norm(text)
    bad = [f["quote"] for f in answer.get("facts_used", []) if _norm(f["quote"]) not in t]
    if bad:
        reasons.append("quoted a fact that is not in the product text: " + "; ".join(q[:60] for q in bad))
    if answer.get("missing_facts"):
        reasons.append("missing: " + "; ".join(answer["missing_facts"]))
    if answer.get("confidence") not in C.AUTO_CONFIDENCE:
        reasons.append(f"confidence {answer.get('confidence')}")
    path = hts.description(code).lower() if hts.is_valid10(code) else ""
    if any(w in path for w in C.VALUE_WORDS):
        reasons.append("rate line depends on customs value per unit, which a listing never gives")
        if not question:
            question = "What is the customs (FOB) value per pair or unit?"
    alts = sorted({hts.digits(x)[:6] for x in (first_pass or []) if len(hts.digits(x)) >= 6})
    if len(alts) > 1:
        reasons.append("first pass named two possible subheadings: " + ", ".join(hts.dotted(a) for a in alts))
        if not question:
            question = "Which of these subheadings fits: " + " or ".join(hts.dotted(a) for a in alts) + "?"
    d = hts.duty(code) if hts.is_valid10(code) else None
    return {
        "hts10": code,
        "route": "review" if reasons else "auto",
        "reasons": reasons,
        "question": question if reasons else "",
        "options": options,
        "duty": d,
        "confidence": answer.get("confidence"),
        "reasoning": answer.get("reasoning", ""),
        "facts_used": answer.get("facts_used", []),
        "missing_facts": answer.get("missing_facts", []),
    }
