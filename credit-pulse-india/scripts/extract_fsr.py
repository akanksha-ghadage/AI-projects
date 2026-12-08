"""Read sector GNPA ratios from Chart 2.3 of RBI's Financial Stability Report (Chapter II).

The chart prints a value only on the latest bar of each group. The bars themselves are vector
rectangles, so their heights give the earlier half-years too. For each panel, a straight line
from bar top to value is fitted on the latest bars against their printed labels; the fit's worst
miss is reported, and every value says whether it was printed ("label") or read from the bar
("bar", about +/-0.1 pp). Run with the PDFs from manifest.csv in data/raw/fsr/:

    pip install pdfplumber && python -m scripts.extract_fsr
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from pathlib import Path

import numpy as np
import pdfplumber

ROOT = Path(__file__).resolve().parents[1]
FSR = ROOT / "data" / "raw" / "fsr"
OUT = FSR / "fsr_sector_gnpa.csv"

SECTORS = ["Agriculture", "Industry", "Services", "Personal loans"]
PERSONAL = [("Housing loans", ["PSBs", "PVBs", "FBs", "All SCBs"]),
            ("Credit card receivables", ["PSBs", "PVBs", "FBs", "All SCBs"]),
            ("Vehicle/auto loans", ["PSBs", "PVBs", "All SCBs"]),
            ("Education loans", ["PSBs", "PVBs", "All SCBs"]),
            ("Other personal loans", ["PSBs", "PVBs", "FBs", "All SCBs"])]
INDUSTRY_JUN26 = ["Mining and quarrying", "Food processing", "Textiles", "Paper and paper products",
                  "Petroleum, coal products and nuclear fuels", "Chemicals and chemical products",
                  "Rubber, plastic and their products", "Cement and cement products",
                  "Basic metal and metal products", "Engineering", "Vehicles, parts and transport equipment",
                  "Gems and jewellery", "Construction", "Infrastructure"]


def bars_by_panel(page):
    rects = []
    for r in page.rects:
        c = r.get("non_stroking_color")
        if isinstance(c, (list, tuple)) and len(c) == 4 and tuple(c) != (0, 0, 0, 1):
            rects.append(dict(c=tuple(round(x, 2) for x in c), x=(r["x0"] + r["x1"]) / 2, w=r["x1"] - r["x0"],
                              top=r["top"], bottom=r["bottom"], h=r["height"]))
    panels = defaultdict(list)
    for r in rects:
        panels[round(r["bottom"])].append(r)
    return {k: sorted(v, key=lambda r: r["x"]) for k, v in sorted(panels.items()) if len(v) >= 12}


def group_bars(bars, size_hint):
    """Split bars into groups at the wide gaps between them."""
    gaps = [b2["x"] - b1["x"] for b1, b2 in zip(bars, bars[1:])]
    step = min(gaps)
    groups, cur = [], [bars[0]]
    for b, g in zip(bars[1:], gaps):
        if g > step * 1.6:
            groups.append(cur)
            cur = []
        cur.append(b)
    groups.append(cur)
    return groups


def labels(page):
    return [dict(v=float(w["text"]), x=(w["x0"] + w["x1"]) / 2, y=w["bottom"])
            for w in page.extract_words() if re.fullmatch(r"\d+\.\d", w["text"])]


def calibrate(latest_bars, labs):
    """Fit value = a * height + b on latest bars matched to their printed labels."""
    pairs = []
    for b in latest_bars:
        near = [l for l in labs if abs(l["x"] - b["x"]) < 8 and -2 < b["top"] - l["y"] < 16]
        if near:
            pairs.append((b, min(near, key=lambda l: b["top"] - l["y"])["v"]))
    h = np.array([b["h"] for b, _ in pairs]); v = np.array([v for _, v in pairs])
    a, c = np.polyfit(h, v, 1)
    worst = float(np.max(np.abs(a * h + c - v)))
    return (lambda hh: a * hh + c), {id(b): v for b, v in pairs}, worst, len(pairs)


def extract(report, path, page_index, periods):
    page = pdfplumber.open(path).pages[page_index]
    labs = labels(page)
    panels = list(bars_by_panel(page).values())
    rows, notes = [], []
    for name, bars in zip(["sector", "personal", "industry"], panels):
        groups = group_bars(bars, len(periods))
        colours = []
        for b in bars:
            if b["c"] not in colours:
                colours.append(b["c"])
        period_of = {c: periods[i] for i, c in enumerate(colours)}
        latest = [b for b in bars if period_of[b["c"]] == periods[-1]]
        f, printed, worst, n = calibrate(latest, labs)
        notes.append(f"{report} {name}: {len(groups)} groups, fit on {n} labels, worst miss {worst:.2f} pp")
        if name == "sector":
            keys = [(s, "All SCBs") for s in SECTORS]
        elif name == "personal":
            keys = [(cat, g) for cat, gs in PERSONAL for g in gs]
        else:
            if len(groups) != len(INDUSTRY_JUN26):
                notes.append(f"{report} industry: {len(groups)} groups, skipped (names only mapped for June 2026)")
                continue
            keys = [(s, "All SCBs") for s in INDUSTRY_JUN26]
        if len(groups) != len(keys):
            raise SystemExit(f"{report} {name}: {len(groups)} bar groups but {len(keys)} names")
        for (cat, grp), g in zip(keys, groups):
            for b in g:
                per = period_of[b["c"]]
                if id(b) in printed:
                    val, src = printed[id(b)], "label"
                else:
                    val, src = round(float(f(b["h"])), 1), "bar"
                rows.append(dict(report=report, panel=name, category=cat, bank_group=grp, period=per,
                                 gnpa_ratio_pct=val, source=src))
    words = page.extract_words()
    shares = []
    for row in (w for w in words if w["text"] == "Share"):  # the row of share-in-GNPA bubbles under panel a
        shares = sorted((w for w in words if re.fullmatch(r"\d+\.\d", w["text"]) and abs(w["top"] - row["top"]) < 3),
                        key=lambda w: w["x0"])
        if len(shares) == len(SECTORS):
            break
    for sector, w in zip(SECTORS, shares):
        rows.append(dict(report=report, panel="sector_share", category=sector, bank_group="All SCBs",
                         period=periods[-1], gnpa_ratio_pct=float(w["text"]), source="label"))
    return rows, notes


def main():
    rows, notes = [], []
    with open(FSR / "manifest.csv") as fh:
        for m in csv.DictReader(fh):
            r, n = extract(m["report"], FSR / m["file"], int(m["chart_page_index"]), m["periods"].split("|"))
            rows += r
            notes += n
    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("\n".join(notes))
    print(f"{len(rows)} values -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
