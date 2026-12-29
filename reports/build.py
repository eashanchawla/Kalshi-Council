"""Fill the two report pages with data. Usage: python reports/build.py TACTICS.json BOARD.json BACKTEST.json"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent


def clean(x):
    if isinstance(x, str):
        return re.sub(r"</?cite[^>]*>", "", x)
    if isinstance(x, list):
        return [clean(i) for i in x]
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    return x


def fill(name, data):
    css = (HERE / "shared.css").read_text()
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = (HERE / f"{name}.src.html").read_text().replace("/*CSS*/", css)
    page = page.replace("/*HOT*/", (HERE / "hot.html").read_text()).replace("/*DATA*/null", payload)
    (HERE / f"{name}.html").write_text(page)
    print(name, len(page) // 1024, "KB")


def main():
    tactics, board, backtest = (json.loads(Path(a).read_text()) for a in sys.argv[1:4])
    tactics = {t["title"]: clean(t) for t in tactics}
    runs = [r for d in ("29", "30") for r in json.loads((ROOT / f"predictions/epl-2026-12-{d}.json").read_text())]
    runs = {r["event"]["title"]: r for r in runs}
    matches = []
    for b in board["matches"]:
        t, r = tactics[b["title"]], runs[b["title"]]
        for m in b["markets"][:3]:
            m["council"] = r["consensus"]["probabilities"][m["ticker"]]
            m["members"] = [a["probabilities"][m["ticker"]] for a in r["analyses"] if a["status"] == "ok"]
        sources = {s["url"]: s["title"] or s["url"] for s in t.get("sources", []) + r["research"]["sources"]}
        shape = {}
        for side in ("home", "away"):
            shape[side] = t[side] | {"formation": re.search(r"\d(-\d)+", t[side]["formation"]).group(),
                                     "shape_note": t[side]["formation"]}
        matches.append({**{k: b[k] for k in ("title", "starts_at", "home", "away", "xg", "markets")},
                        "scores": [[round(p, 4) for p in row[:6]] for row in b["scores"][:6]],
                        "t": {**shape, **{k: t[k] for k in ("managers", "battle", "expect")}},
                        "names": [a["persona"] for a in r["analyses"] if a["status"] == "ok"],
                        "signal": [d["ticker"] for d in r["decisions"] if d["recommendation"] != "PASS"],
                        "sources": [[u, n[:90]] for u, n in sources.items()]})
    fill("match-report", {"read_at": board["read_at"], "matches": matches})
    for kind in backtest.values():
        for b in kind["betting"]:
            b["returns"] = [round(x, 3) for x in b["returns"]]
    fill("testing-report", backtest)


if __name__ == "__main__":
    main()
