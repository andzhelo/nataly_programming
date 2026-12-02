"""An athlete's sessions of one program, read the way the coach site reads them for an assistant.

    TH_ACCOUNT=forge TH_ROOT=<folder> .venv/bin/python tools/download_sessions.py <name> --from 2025-12-01 [--list-only]

For an account where the athlete's calendar belongs to another coach (The Forge): the calendar
call of download_all.py is refused there. <name> is in <TH_ROOT>/athletes.json as
[athlete id, program id]. Walks the athlete's session list in three-week steps, keeps the sessions
of that program, then reads each session whole, slowly. Everything stays in recordings/ (not in
git): <name>-sessions.json (the list), <name>-sessions/<id>.json (one per session, kept between
runs, so a second run only reads what is new), <name>-numbers.json (maxes and bests).
At the end the sessions are also written in the calendar's shape, recordings/<name>-calendar.json
(what th_to_sinergy.py reads), and as week files in athletes/<name>/weeks/. --files-only does only
that last step, from what is already on disk, with no call to TrainHeroic.
"""
from __future__ import annotations
import argparse, json, sys, time
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from th_api import TH
from weekfile import render
from common import ROOT, athlete_ids
from download_week import session_to_day

PAUSE = 1.5  # seconds between calls


def as_calendar(listed: dict, preview: dict) -> dict:
    """One session of the list and its preview → the shape the calendar call gives (download_all.py)."""
    wp = preview.get("workout_preview") or {}
    sets = {}
    for ws in wp.get("workoutSets") or []:
        ws = dict(ws); ws["exercises"] = ws.pop("workoutSetExercises", None) or []
        sets[str(ws["id"])] = ws
    return {"id": listed["id"], "date": listed["date"], "session": listed.get("session") or 0, "program_id": listed.get("program_id"),
            "workout_id": listed.get("workout_id"), "title": wp.get("title") or listed.get("workout_title") or "",
            "instruction": wp.get("instruction") or "", "published": wp.get("published"), "sets": sets}


def write_files(name: str, athlete_id: int, program_id: int) -> None:
    rec = ROOT / "recordings"
    listed = json.loads((rec / f"{name}-sessions.json").read_text())
    sessions, missing = [], 0
    for s in listed:
        f = rec / f"{name}-sessions" / f"{s['id']}.json"
        if not f.exists():
            missing += 1; continue
        sessions.append(as_calendar(s, json.loads(f.read_text())))
    (rec / f"{name}-calendar.json").write_text(json.dumps(sessions, ensure_ascii=False), encoding="utf-8")
    weeks: dict[date, list[dict]] = {}
    for p in sessions:
        day = date.fromisoformat(p["date"])
        weeks.setdefault(day - timedelta(days=(day.weekday() + 1) % 7), []).append(p)
    out = ROOT / "athletes" / name / "weeks"; out.mkdir(parents=True, exist_ok=True)
    for ws, ps in sorted(weeks.items()):
        days = [session_to_day(p) for p in ps]
        status = "published" if all(x["published"] for x in days) else "uploaded"
        meta = {"athlete": name, "athlete_id": athlete_id, "program_id": program_id, "week_start": str(ws), "status": status}
        (out / f"{ws}.md").write_text(render(meta, days), encoding="utf-8")
    print(f"{len(sessions)} sessions in the calendar's shape ({missing} not read yet); {len(weeks)} week files in {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("athlete"); ap.add_argument("--from", dest="start", required=True)
    ap.add_argument("--ahead", type=int, default=60, help="days after today")
    ap.add_argument("--list-only", action="store_true"); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--files-only", action="store_true")
    a = ap.parse_args()
    athlete_id, program_id = athlete_ids(a.athlete)
    if a.files_only:
        return write_files(a.athlete, athlete_id, program_id)
    th = TH()
    rec = ROOT / "recordings"; rec.mkdir(exist_ok=True)
    seen: dict[int, dict] = {}; others: dict[tuple, int] = {}
    d, end = date.fromisoformat(a.start), date.today() + timedelta(days=a.ahead)
    while d <= end + timedelta(days=21):
        for s in th.athlete_sessions(athlete_id, d.year, d.month, d.day) or []:
            if s.get("program_id") == program_id:
                seen[s["id"]] = s
            else:
                others[(s.get("program_id"), s.get("program_title"))] = others.get((s.get("program_id"), s.get("program_title")), 0) + 1
        print(f"{d}: {len(seen)} sessions so far", file=sys.stderr, flush=True)
        d += timedelta(days=21); time.sleep(PAUSE)
    sessions = sorted((s for s in seen.values() if a.start <= s["date"]), key=lambda s: (s["date"], s.get("session") or 0))
    (rec / f"{a.athlete}-sessions.json").write_text(json.dumps(sessions, ensure_ascii=False), encoding="utf-8")
    print(f"{len(sessions)} sessions of program {program_id}, {sessions[0]['date'] if sessions else '-'} .. {sessions[-1]['date'] if sessions else '-'}; other programs seen (rows, not sessions): {others}")
    if a.list_only:
        return
    out = rec / f"{a.athlete}-sessions"; out.mkdir(exist_ok=True)
    read = kept = 0
    for s in sessions:
        f = out / f"{s['id']}.json"
        if f.exists():
            kept += 1; continue
        if a.limit and read >= a.limit:
            break
        f.write_text(json.dumps(th.session_preview(s["id"], athlete_id), ensure_ascii=False), encoding="utf-8")
        read += 1
        if read % 20 == 0: print(f"{read} sessions read", file=sys.stderr, flush=True)
        time.sleep(PAUSE)
    org = th.me()["org_id"]; time.sleep(PAUSE)
    (rec / f"{a.athlete}-numbers.json").write_text(json.dumps(th.athlete_numbers(org, athlete_id), ensure_ascii=False), encoding="utf-8")
    print(f"{read} sessions read, {kept} already here; numbers saved")
    write_files(a.athlete, athlete_id, program_id)


if __name__ == "__main__":
    main()
