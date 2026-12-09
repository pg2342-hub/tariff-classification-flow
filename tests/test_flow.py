import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from flow import classify as K, config as C, hts  # noqa: E402
from scripts.classify import load_cases  # noqa: E402

CASES = load_cases()
EXCLUDED = (
    "whoop",
    "on.com",
    "fabletics",
    "faherty",
    "brooklinen",
    "caraway",
    "skims",
    "away",
    "oura",
    "spindrift",
    "coterie",
    "supergoop",
    "charlottetilbury",
    "ruggable",
    "justfoodfordogs",
)


def test_rate_parsing():
    assert hts.parse_rate("16%") == (16.0, False)
    assert hts.parse_rate("Free") == (0.0, False)
    assert hts.parse_rate("20¢/kg + 7%") == (7.0, True)
    assert hts.parse_rate("$0.90/pr. + 20%") == (20.0, True)
    assert hts.parse_rate("") == (None, False)


def test_duty_comes_from_the_parent_line():
    d = hts.duty("6505.00.6090")
    assert d["rate_line"] == "6505.00.60" and d["general"] == "20¢/kg + 7%"
    assert "9903" in hts.duty("6403.99.90.41")["chapter99_note"]
    assert hts.duty("6110.20.2079")["general"] == "16.5%"


def test_every_ruling_code_is_a_line_in_the_frozen_release():
    assert len(CASES) >= 80
    assert all(hts.is_valid10(c["code"]) for c in CASES)


def test_cases_carry_no_answer():
    for c in CASES:
        t = c["description"]
        assert not re.search(r"\d{4}\.\d{2}", t), c["id"]
        assert "HTSUS" not in t and "subheading" not in t.lower() and "heading" not in t.lower(), c["id"]


def test_catalogs_are_not_excluded_brands():
    for c in C.CATALOGS:
        assert not any(x in c["domain"].replace("www.", "") for x in EXCLUDED)
    prods = json.loads((ROOT / "data/catalog.json").read_text())["products"]
    assert len({p["id"] for p in prods}) == len(prods)
    for c in C.CATALOGS:
        assert sum(p["catalog"] == c["id"] for p in prods) <= C.MAX_PER_CATALOG


TEXT = "Description: A women's pullover of 70 percent cotton and 30 percent polyester knit fabric."


def answer(**kw):
    a = {
        "hts10": "6110.20.2079",
        "reasoning": "r",
        "missing_facts": [],
        "confidence": "high",
        "question": "",
        "facts_used": [{"fact": "fiber", "quote": "70 percent cotton"}],
    }
    return {**a, **kw}


def test_clean_answer_is_auto():
    x = K.check(answer(), TEXT)
    assert x["route"] == "auto" and x["duty"]["general"] == "16.5%"


def test_invalid_line_goes_to_review_with_options():
    x = K.check(answer(hts10="6110.20.2099"), TEXT)
    assert x["route"] == "review" and any(o[0] == "6110.20.20.79" for o in x["options"])


def test_invented_quote_goes_to_review():
    x = K.check(answer(facts_used=[{"fact": "fiber", "quote": "100% merino wool"}]), TEXT)
    assert x["route"] == "review" and "not in the product text" in x["reasons"][0]


def test_missing_fact_or_low_confidence_goes_to_review():
    assert K.check(answer(missing_facts=["knit or woven"]), TEXT)["route"] == "review"
    assert K.check(answer(confidence="medium"), TEXT)["route"] == "review"


def test_value_dependent_line_goes_to_review():
    x = K.check(answer(hts10="6403.99.90.41", facts_used=[]), TEXT)
    assert x["route"] == "review" and "customs value" in " ".join(x["reasons"])


def test_model_error_goes_to_review():
    assert K.check({"error": "refusal"}, TEXT)["route"] == "review"


def test_outputs_rebuild_byte_identical():
    out = ROOT / "out"
    before = {p.name: p.read_bytes() for p in out.glob("*")} if out.exists() else {}
    subprocess.run([sys.executable, str(ROOT / "scripts/assemble.py")], check=True, cwd=ROOT, capture_output=True)
    after = {p.name: p.read_bytes() for p in out.glob("*")}
    for k, v in before.items():
        assert after[k] == v, k


def test_two_subheadings_from_first_pass_go_to_review():
    x = K.check(answer(), TEXT, ["6110.20", "6106.10"])
    assert x["route"] == "review" and "two possible subheadings" in x["reasons"][-1]
    assert K.check(answer(), TEXT, ["6110.20"])["route"] == "auto"
