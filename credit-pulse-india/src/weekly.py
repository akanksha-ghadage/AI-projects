"""Weekly brief: a short AI-written summary that can only use numbers it was given.

1. facts()  pulls a numbered list of facts from the credit database and the rupee watch data.
2. The model writes a headline and up to five bullets, citing fact ids like [F3].
3. check()  drops any bullet that cites no fact or uses a number that isn't in the facts it cites.
   If no AI key is set, or fewer than two bullets survive, the brief is built from the facts
   directly, so the brief always ships and never invents a figure.

    python -m src.weekly            write data/weekly/<date>.md and latest.json
    PROVIDER=groq python -m src.weekly
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd

from src.assistant import AssistantError, Gemini, Groq
from src.fx import RATES, checks, detect

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "credit_pulse.duckdb"
WEEKLY = ROOT / "data" / "weekly"
BRIEF_PROMPT_VERSION = "w1"
MAX_BULLETS = 5


def _pct(x: float) -> str:
    return f"{x:.1f}%"


def _month(d) -> str:
    return pd.Timestamp(d).strftime("%B %Y")


def facts(database: Path = DB, rates: pd.DataFrame | None = None, today: date | None = None) -> list[dict]:
    """Numbered facts. Every number the brief may use is in one of these sentences."""
    today = today or date.today()
    out: list[dict] = []

    def add(text, topic):
        out.append({"id": f"F{len(out) + 1}", "topic": topic, "text": text})

    con = duckdb.connect(str(database), read_only=True)
    try:
        months = [r[0] for r in con.execute(
            "SELECT DISTINCT data_month FROM fact_credit_monthly ORDER BY 1 DESC LIMIT 2").fetchall()]
        latest, prev = months[0], months[1]
        q = ("SELECT sector_code, sector_name, outstanding_cr, yoy_growth_pct FROM fact_credit_monthly "
             "WHERE data_month = ?")
        cur = {r[0]: r for r in con.execute(q, [latest]).fetchall()}
        old = {r[0]: r for r in con.execute(q, [prev]).fetchall()}
        tot = cur["I"]
        add(f"Bank credit was Rs {tot[2] / 1e5:.1f} lakh crore in {_month(latest)}, up {_pct(tot[3])} year on year "
            f"({_pct(old['I'][3])} in {_month(prev)}).", "credit")
        main = sorted((cur[c] for c in ("1", "2", "3", "4")), key=lambda r: -r[3])
        add(f"Fastest-growing main sector in {_month(latest)}: {main[0][1]} at {_pct(main[0][3])}; "
            f"slowest: {main[-1][1]} at {_pct(main[-1][3])}.", "credit")
        for code in ("3.9", "4.8", "4.5"):
            if code in cur and code in old:
                r, o = cur[code], old[code]
                add(f"{r[1]}: {_pct(r[3])} year on year in {_month(latest)}, from {_pct(o[3])} in {_month(prev)}.",
                    "credit")
        last_year = con.execute("SELECT max(year_end_march) FROM fact_npa_bank_group").fetchone()[0]
        npa = con.execute("SELECT bank_group, fiscal_year, gnpa_ratio_pct FROM fact_npa_bank_group "
                          "WHERE year_end_march = ? ORDER BY gnpa_ratio_pct DESC", [last_year]).fetchall()
        allb = next(r for r in npa if r[0] == "Scheduled Commercial Banks")
        worst = next(r for r in npa if r[0] != "Scheduled Commercial Banks")
        add(f"Gross NPA ratio of all scheduled commercial banks was {_pct(allb[2])} at end-March {last_year} "
            f"(fiscal {allb[1]}); highest group: {worst[0]} at {_pct(worst[2])}.", "npa")
        fsr = con.execute("""SELECT half_year_end, category, gnpa_ratio_pct FROM fact_npa_fsr
                             WHERE breakdown = 'Broad sector' AND bank_group = 'All SCBs'
                               AND half_year_end = (SELECT max(half_year_end) FROM fact_npa_fsr)
                             ORDER BY gnpa_ratio_pct DESC""").fetchall()
        if fsr:
            add(f"Gross NPA ratio by sector at end-{_month(fsr[0][0])} (RBI Financial Stability Report): "
                + ", ".join(f"{c} {_pct(v)}" for _, c, v in fsr) + ".", "npa")
        warns = con.execute("SELECT count(*) FROM dq_results WHERE status = 'WARN'").fetchone()[0]
        fails = con.execute("SELECT count(*) FROM dq_results WHERE status = 'FAIL'").fetchone()[0]
        total = con.execute("SELECT count(*) FROM dq_results").fetchone()[0]
        add(f"Credit data checks: {total - warns - fails} of {total} passed, {warns} warnings, {fails} failures.",
            "quality")
    finally:
        con.close()

    rates = pd.read_csv(RATES) if rates is None else rates
    if len(rates):
        scored = detect(rates)
        scored["date"] = pd.to_datetime(scored["date"])
        end = pd.Timestamp(scored["date"].max())
        cut = end - timedelta(days=7)
        week = scored[scored["date"] > cut]
        before = scored[scored["date"] <= cut]
        lag = next(c for c in checks(rates, today) if c["id"] == "F01")
        moves = []
        for c in ("USD", "EUR", "GBP", "JPY"):
            a = before[before["currency"] == c]["inr_per_unit"]
            b = week[week["currency"] == c]["inr_per_unit"]
            if len(a) and len(b):
                chg = (b.iloc[-1] / a.iloc[-1] - 1) * 100
                moves.append((c, b.iloc[-1], chg))
        if moves:
            unit = {"JPY": "per yen"}
            parts = [f"{c} Rs {v:.2f}{' ' + unit[c] if c in unit else ''} ({chg:+.2f}%)" for c, v, chg in moves]
            add(f"Rupee in the week to {end:%d %b %Y} (FBIL rate, change over the week; plus means the rupee "
                f"weakened): " + ", ".join(parts) + ".", "rupee")
        flagged = week[week["level"] != "normal"]
        if flagged.empty:
            add(f"Rupee watch flagged no unusual daily moves in the week to {end:%d %b %Y}.", "rupee")
        else:
            items = [f"{r.currency} {r.move_pct:+.2f}% on {r.date:%d %b} ({r.level})" for r in flagged.itertuples()]
            add(f"Rupee watch flagged {len(flagged)} unusual daily moves in the week to {end:%d %b %Y}: "
                + "; ".join(items) + ".", "rupee")
        if lag["status"] != "PASS":
            add(f"The rate feed is behind: latest rate is {end:%d %b %Y}, {lag['detail'].split(', ')[1]}.", "quality")
    return out


RULES = """
You write a weekly brief on Indian bank credit and the rupee for a busy reader.
Use ONLY the numbered facts. Every bullet must cite the facts it uses, like [F2] or [F2][F5].
Copy numbers exactly as they appear in the facts (you may drop a trailing ".0" but never round
differently, add up, subtract or compute a new number). No outside knowledge, no forecasts,
no advice. Plain English, one sentence per bullet, at most 30 words.
Write a headline (at most 12 words, no numbers that aren't in the facts) and 3 to 5 bullets, most
important first. Return JSON only:
{"headline": "...", "bullets": ["... [F1]", "... [F4][F6]"]}
""".strip()


def build_prompt(fact_list: list[dict]) -> str:
    lines = "\n".join(f"[{f['id']}] {f['text']}" for f in fact_list)
    return f"{RULES}\n\nFacts:\n{lines}"


NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
CITE = re.compile(r"\[(F\d+)\]")


def numbers(text: str) -> set[str]:
    out = set()
    for n in NUM.findall(text):
        n = n.replace(",", "").rstrip(".")
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        out.add(n)
    return out


def check(text: str, fact_list: list[dict]) -> tuple[bool, str]:
    """A bullet passes when it cites real facts and every number in it appears in those facts."""
    by_id = {f["id"]: f for f in fact_list}
    cited = CITE.findall(text)
    if not cited:
        return False, "cites no fact"
    unknown = [c for c in cited if c not in by_id]
    if unknown:
        return False, f"cites unknown fact {unknown[0]}"
    allowed = set().union(*(numbers(by_id[c]["text"]) for c in cited))
    allowed |= {c[1:] for c in cited}  # the citation ids themselves
    body = CITE.sub("", text)
    extra = sorted(numbers(body) - allowed)
    if extra:
        return False, f"number {extra[0]} is not in the cited facts"
    return True, ""


@dataclass
class Brief:
    week_ending: str
    headline: str
    bullets: list[dict]
    facts: list[dict]
    written_by: str  # model id, or "template"
    provider: str | None = None
    dropped: list[dict] = field(default_factory=list)
    note: str | None = None
    prompt_version: str = BRIEF_PROMPT_VERSION


def template(fact_list: list[dict]) -> tuple[str, list[dict]]:
    """No AI: the brief is the most useful facts as written."""
    pick = [f for f in fact_list if f["topic"] in ("credit", "rupee", "npa")][:MAX_BULLETS]
    return "This week in bank credit and the rupee", [{"text": f["text"], "facts": [f["id"]]} for f in pick]


def _bullets(obj) -> list[str]:
    """Bullets as strings with their citations, whatever shape the model used."""
    if isinstance(obj, dict):
        items = next((v for k, v in obj.items() if k.lower() in ("bullets", "points", "items")), [])
    else:
        items = obj if isinstance(obj, list) else []
    out = []
    for b in items:
        if isinstance(b, dict):
            text = str(b.get("text") or b.get("bullet") or "")
            ids = b.get("facts") or b.get("citations") or []
            ids = [ids] if isinstance(ids, str) else ids
            text += "".join(f"[{str(i).strip('[]')}]" for i in ids if f"[{str(i).strip('[]')}]" not in text)
            out.append(text)
        else:
            out.append(str(b))
    return out


def write(fact_list: list[dict], llm=None, today: date | None = None) -> Brief:
    today = today or date.today()
    week_ending = (today - timedelta(days=(today.weekday() + 1) % 7)).isoformat()  # last Sunday (or today)
    if llm is None:
        head, bullets = template(fact_list)
        return Brief(week_ending, head, bullets, fact_list, "template", note="No AI key set; built from the facts.")
    try:
        raw = llm.generate(build_prompt(fact_list))
        try:
            obj = json.loads(raw.strip().removeprefix("```json").removesuffix("```"))
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            obj = json.loads(m.group(0)) if m else {}
    except (AssistantError, json.JSONDecodeError) as exc:
        head, bullets = template(fact_list)
        return Brief(week_ending, head, bullets, fact_list, "template", note=f"AI failed ({exc}); built from the facts.")
    print(f"Brief reply from {getattr(llm, 'model', '?')}: {raw[:600]!r}", file=sys.stderr)
    kept, dropped = [], []
    for b in _bullets(obj)[:MAX_BULLETS]:
        ok, why = check(b, fact_list)
        clean = re.sub(r"\s+([.,;])", r"\1", CITE.sub("", b)).strip()
        (kept if ok else dropped).append({"text": clean, "facts": CITE.findall(b), **({} if ok else {"why": why})})
    headline = str(obj.get("headline") or "").strip()
    if headline and numbers(headline) - set().union(*(numbers(f["text"]) for f in fact_list)):
        dropped.append({"text": headline, "facts": [], "why": "headline has a number not in the facts"})
        headline = ""
    model = getattr(llm, "model", None)
    provider = getattr(llm, "provider", None)
    if len(kept) < 2:
        head, bullets = template(fact_list)
        why = (f"Only {len(kept)} AI bullets passed the number check" if kept or dropped
               else f"The AI reply had no bullets ({raw[:120].strip()!r})")
        return Brief(week_ending, head, bullets, fact_list, "template", provider, dropped,
                     note=f"{why}; built from the facts.")
    return Brief(week_ending, headline or "This week in bank credit and the rupee", kept, fact_list, model,
                 provider, dropped)


def to_markdown(b: Brief) -> str:
    by = "built from the facts (no AI)" if b.written_by == "template" else f"written by {b.written_by}"
    lines = [f"# {b.headline}", "", f"Week ending {b.week_ending}. {by.capitalize()}; every number is checked "
             "against the facts below.", ""]
    lines += [f"- {x['text']} ({', '.join(x['facts'])})" for x in b.bullets]
    if b.dropped:
        lines += ["", f"Dropped by the number check: {len(b.dropped)}."]
        lines += [f"- ~~{x['text']}~~ ({x['why']})" for x in b.dropped]
    if b.note:
        lines += ["", f"Note: {b.note}"]
    lines += ["", "## Facts", ""] + [f"- **{f['id']}** {f['text']}" for f in b.facts]
    return "\n".join(lines) + "\n"


def save(b: Brief, folder: Path = WEEKLY) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{b.week_ending}.json").write_text(json.dumps(asdict(b), indent=1, ensure_ascii=False))
    (folder / "latest.json").write_text(json.dumps(asdict(b), indent=1, ensure_ascii=False))
    md = folder / f"{b.week_ending}.md"
    md.write_text(to_markdown(b))
    return md


def llm_from_env():
    provider = os.environ.get("PROVIDER", "gemini").lower()
    key = os.environ.get("GROQ_API_KEY" if provider == "groq" else "GEMINI_API_KEY", "").strip()
    if not key:
        return None
    return Groq(key) if provider == "groq" else Gemini(key)


def main():
    fl = facts()
    brief = write(fl, llm_from_env())
    path = save(brief)
    print(path.read_text(encoding="utf-8"))
    if brief.dropped:
        print(f"{len(brief.dropped)} bullet(s) dropped by the number check.", file=sys.stderr)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"week_ending={brief.week_ending}\nmd={path.relative_to(ROOT)}\n")


if __name__ == "__main__":
    main()
