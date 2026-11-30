"""Everything an athlete has in TrainHeroic, as week files (the move to Torus, 2026-11-30).

    .venv/bin/python tools/download_all.py yael [--from 2025-01-01] [--keep]

Walks the athlete's calendar in four-week steps (one call returns about six weeks), keeps every
session once, and writes athletes/<name>/weeks/<sunday>.md for each week that has one. The
calendar's own answer is kept whole in recordings/<name>-calendar.json (gitignored) for
tools/th_to_sinergy.py. --keep leaves a week file that is already there as it is.
"""
from __future__ import annotations
import argparse, json, sys
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from th_api import TH
from weekfile import render
from common import ROOT, athlete_ids
from download_week import session_to_day


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("athlete"); ap.add_argument("--from", dest="start", default="2024-01-07")
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    athlete_id, program_id = athlete_ids(a.athlete)
    th = TH()
    seen: dict[int, dict] = {}
    d, end = date.fromisoformat(a.start), date.today() + timedelta(days=120)
    while d <= end:
        cal = th.calendar(athlete_id, d.year, d.month, d.day)
        for p in cal.get("programWorkouts", []):
            if not p.get("deleted"):
                seen[p["id"]] = p
        print(f"{d}: {len(seen)} sessions so far", file=sys.stderr, flush=True)
        d += timedelta(days=28)
    sessions = sorted(seen.values(), key=lambda p: (p["date"], p.get("session") or 0))
    raw = ROOT / "recordings" / f"{a.athlete}-calendar.json"
    raw.parent.mkdir(exist_ok=True)
    raw.write_text(json.dumps(sessions, ensure_ascii=False), encoding="utf-8")
    weeks: dict[date, list[dict]] = {}
    for p in sessions:
        day = date.fromisoformat(p["date"])
        weeks.setdefault(day - timedelta(days=(day.weekday() + 1) % 7), []).append(p)
    out = ROOT / "athletes" / a.athlete / "weeks"
    out.mkdir(parents=True, exist_ok=True)
    wrote = kept = 0
    for ws, ps in sorted(weeks.items()):
        f = out / f"{ws}.md"
        if a.keep and f.exists():
            kept += 1
            continue
        days = [session_to_day(p) for p in ps]
        status = "published" if all(x["published"] for x in days) else "uploaded"
        meta = {"athlete": a.athlete, "athlete_id": athlete_id, "program_id": program_id, "week_start": str(ws), "status": status}
        f.write_text(render(meta, days), encoding="utf-8")
        wrote += 1
    print(f"{len(sessions)} sessions, {sessions[0]['date']} .. {sessions[-1]['date']}; {wrote} week files written, {kept} kept; raw: {raw}")


if __name__ == "__main__":
    main()
