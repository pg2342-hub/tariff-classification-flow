"""Step 3 reference: freeze the current Harmonized Tariff Schedule from the USITC REST API.

python scripts/fetch_hts.py      # writes data/hts.json (every line, chapters 1 to 97)
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from flow import config as C  # noqa: E402

BASE = "https://hts.usitc.gov/reststop"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": C.UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read())
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def main():
    release = next(r for r in get(f"{BASE}/releaseList") if r.get("status") == "current")
    rows = []
    for ch in range(1, 98):
        if ch == 77:  # reserved chapter
            continue
        got = get(f"{BASE}/exportList?from={ch:02d}01&to={ch:02d}99&format=JSON&styles=false")
        rows += [
            {
                k: r.get(k)
                for k in ("htsno", "indent", "description", "units", "general", "special", "other", "footnotes")
            }
            for r in got
        ]
        time.sleep(0.5)
    out = {
        "release": release["name"],
        "release_title": release["description"],
        "release_start": release.get("releaseStartDate"),
        "source": BASE,
        "rows": rows,
    }
    (ROOT / "data/hts.json").write_text(json.dumps(out, ensure_ascii=False))
    print(release["name"], len(rows), "lines")


if __name__ == "__main__":
    main()
