"""What an athlete logged in TrainHeroic → results for the parts of his track in Torus (2026-12-22).

    TH_ACCOUNT=forge TH_ROOT=~/workspace/theforge/programming \
      .venv/bin/python tools/th_results.py elad-edut <training_data.csv> [--from 2025-12-21] [--to 2026-12-19]

Two sources, joined per part:
  - the athlete's own data export (account.trainheroic.com/data-export → training_data.csv): the
    numbers he typed, set by set, and his notes on the exercise, the block and the session;
  - recordings/<name>-sessions/<id>.json (tools/download_sessions.py): which blocks he marked done,
    the session's RPE and minutes.

EVERY WEIGHT IN THE EXPORT IS IN POUNDS, whatever word stands after it. "5, 5, 5 rep x 242.51,
242.51, 242.51 kilogram" is three sets of 110 kg; "2 rep x 114.64 percent" is 52 kg on a lift the
coach wrote in percent; "kilogram", "pound" and "percent" only say how the coach wrote the
exercise. Seen on Elad Edut's file: all 1,959 weights come to a round quarter kilo, 16 to a round
pound. Other numbers are as written: seconds ("time"), meters, calories, reps.

Reads athletes/<name>/sinergy.json (tools/th_to_sinergy.py) and writes:
  - athletes/<name>/sinergy.json again: a part of one exercise that he logged weights on is scored
    by load (the converter only knows a lift when the coach wrote kilos or a percent), and see
    the timed parts below;
  - athletes/<name>/results.json: one row per part with something logged, for
    `scripts/results-to-sql` in the sinergy repo.

A row is: a load part → his sets in kilos; "For time" → the time when his block note starts with
one ("18:30"); "AMRAP" → rounds + reps when the note starts with them ("5 rounds + 2 cal");
anything else → a tick. His words go in the result's note: what he logged on each exercise of a
tick part, the exercise's note, the block's note. The session's note, RPE and minutes go on the
day's first result. A timed part he wrote words on, with no score in
them (intervals the converter read as one AMRAP, "Finished 18:35 after ..."), becomes a tick in
sinergy.json, so his words stay on that part: TrainHeroic had no score there either.
"""
from __future__ import annotations
import csv, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT
import th_to_sinergy as T

LB = 2.2046226218
WEIGHT = {"kilogram", "pound", "percent"}
SHORT = {"kilogram": "kg", "pound": "kg", "percent": "kg", "rep": "reps", "calorie": "cal", "meter": "m", "time": "", "yard": "yd", "foot": "ft", "inch": "in", "mile": "mi"}


def n(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\r", "")).strip().lower()


def kg(lb: float) -> float:
    k = round(lb / LB * 4) / 4
    return int(k) if k == int(k) else k


def side(s: str) -> tuple[list[float], str]:
    m = re.match(r"^([\d\s.,:]*)(.*)$", s.strip())
    nums = []
    for t in [x.strip() for x in m.group(1).split(",") if x.strip()]:
        c = re.fullmatch(r"(\d+):(\d\d)", t)
        try:
            nums.append(int(c.group(1)) * 60 + int(c.group(2)) if c else float(t))
        except ValueError:
            pass
    return nums, m.group(2).strip().lower()


def read(data: str) -> dict:
    """ExerciseData → {reps, loads (kg), text}. loads only for "<reps> rep x <weights>" or weights alone."""
    m = re.match(r"^(.*?)(?:^|\s)x(?:\s|$)(.*)$", data.strip())
    (ln, lu), (rn, ru) = side(m.group(1) if m else data), side(m.group(2) if m else "")
    if lu in WEIGHT and ru not in WEIGHT:
        (ln, lu), (rn, ru) = (rn, ru), (ln, lu)                # "55.12, 77.16 kilogram x": the weight is on the left
    out: dict = {"any": any(v > 0 for v in ln + rn)}
    if not out["any"]:
        return out

    def show(nums, unit):
        if unit in WEIGHT: vals = [str(kg(v)) for v in nums]
        elif unit == "time": vals = [f"{int(v) // 60}:{int(v) % 60:02d}" if v >= 60 else f"{num(v)} sec" for v in nums]
        else: vals = [str(num(v)) for v in nums]
        if not vals: return ""
        if len(vals) > 1 and len(set(vals)) == 1: vals = [f"{len(vals)} x {vals[0]}"]
        return (", ".join(vals) + " " + SHORT.get(unit, unit)).strip()
    num = lambda v: int(v) if v == int(v) else v
    if ru in WEIGHT and any(v > 0 for v in rn) and lu in ("rep", ""):
        loads = [kg(v) for v in rn]
        reps = [int(v) for v in ln] if lu == "rep" else []
        out.update(loads=loads, reps=reps)
        if reps and len(set(reps)) == 1 and len(reps) == len(loads):
            out["text"] = f"{len(reps)} x {reps[0]} @ {', '.join(str(v) for v in loads)} kg"
        else:
            out["text"] = (f"{', '.join(str(r) for r in reps)} reps @ " if reps else "") + f"{', '.join(str(v) for v in loads)} kg"
    else:
        out["text"] = " x ".join(t for t in (show(ln, lu), show(rn, ru)) if t)
    return out


def main():
    opt = {sys.argv[i]: sys.argv[i + 1] for i in range(1, len(sys.argv) - 1) if sys.argv[i].startswith("--")}
    args = [a for i, a in enumerate(sys.argv) if i and not a.startswith("--") and not sys.argv[i - 1].startswith("--")]
    name, export = args[0], Path(args[1]).expanduser() if len(args) > 1 else None
    lo, hi = opt.get("--from", "0000"), opt.get("--to", "9999")
    path = ROOT / "athletes" / name / "sinergy.json"
    days = {d["date"]: d for d in json.loads(path.read_text())}

    # The recorded sessions: each block's place in its day (as th_to_sinergy counts parts), done or not.
    lib = T.library()
    place: dict[int, tuple[str, int]] = {}
    count: dict[str, int] = {}
    session_of: dict[str, list[dict]] = {}
    for p in sorted(json.loads((ROOT / "recordings" / f"{name}-calendar.json").read_text()), key=lambda p: (p["date"], p.get("session") or 0)):
        if not p.get("published"):
            continue
        for s in sorted(p["sets"].values(), key=lambda s: int(s["order"] or 0)):
            if T.block(s, lib, set()) is None:
                continue
            place[int(s["id"])] = (p["date"], count.get(p["date"], 0))
            count[p["date"]] = count.get(p["date"], 0) + 1
        f = ROOT / "recordings" / f"{name}-sessions" / f"{p['id']}.json"
        if f.exists():
            session_of.setdefault(p["date"], []).extend(json.loads(f.read_text()).get("athlete_summary") or [])
    for d, c in count.items():
        if d in days and c != len(days[d]["sections"]):
            sys.exit(f"{d}: {c} blocks recorded, {len(days[d]['sections'])} parts in sinergy.json. Run th_to_sinergy first.")
    done: set[tuple[str, int]] = set()
    marked: dict[tuple[str, int], str] = {}                     # the block's note as the session read has it
    for d, sums in session_of.items():
        for a in sums:
            for s in a.get("sets") or []:
                at = place.get(int(s.get("id") or 0))
                if not at: continue
                if s.get("completed"): done.add(at)
                if (s.get("notes") or "").strip(): marked[at] = s["notes"].strip()

    if export is None:
        # No export (the athlete brings her scores herself, in the app): only the parts' kind of
        # score is corrected, from what the session reads print for each exercise ("5 x 4 @ 125,
        # 130 kg"), so that her weights have a part scored by load to land on. No results.json.
        retyped = 0
        for d, sums in session_of.items():
            if d not in days or not lo <= d <= hi: continue
            for a in sums:
                for s in a.get("sets") or []:
                    at = place.get(int(s.get("id") or 0)); ex = s.get("exercises") or []
                    if not at or len(ex) != 1: continue
                    sec = days[d]["sections"][at[1]]
                    m = re.search(r"^(?:(\d+)\s*x\s*[\d, ]+)?.*@\s*([\d., ]+)\s*kg", (ex[0].get("abr") or "").strip())
                    loads = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", m.group(2))] if m else []
                    if sec["score_type"] == "checkmark" and len(sec.get("items", [])) == 1 and any(v > 0 for v in loads):
                        sec.update(score_type="load", format="strength", rounds=int(m.group(1) or len(loads)))
                        if sec["kind"] == "other": sec["kind"] = "strength"
                        retyped += 1
        path.write_text(json.dumps([days[d] for d in sorted(days)], ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{name}: {retyped} parts of one exercise with weights logged are now scored by load; no export given, no results written")
        return

    # The export, each row to its part: by the coach's text of the block, else by the exercise's name.
    rows = list(csv.DictReader(open(export, encoding="utf-8-sig", newline="")))
    per: dict[tuple[str, int], list[dict]] = {}
    session_note: dict[str, str] = {}
    stats = {"export rows": len(rows), "rows with something logged, no part for them": 0}
    used: dict[tuple, int] = {}
    for r in rows:
        d = (r["RescheduledDate"].strip() or r["ScheduledDate"].strip())[:10]
        if d not in days or not lo <= d <= hi:
            continue
        if r["WorkoutNotes"].strip(): session_note[d] = r["WorkoutNotes"].strip()
        secs = days[d]["sections"]
        ins, title, hit = n(r["BlockInstructions"]), n(r["ExerciseTitle"]), None
        named = [i for i, s in enumerate(secs) if any(n(it.get("raw_name", "")) == title for it in s.get("items", []))]
        if ins:
            c1 = [i for i, s in enumerate(secs) if ins[:120] in n(s.get("written_text", ""))]
            if c1: hit = ([i for i in c1 if i in named] or c1)[0]
        if hit is None and named:
            hit = sorted(named, key=lambda i: used.get((d, i, title), 0))[0]
            used[(d, hit, title)] = used.get((d, hit, title), 0) + 1
        logged = bool(re.search(r"\d", r["ExerciseData"])) or bool(r["ExerciseNotes"].strip()) or bool(r["BlockNotes"].strip())
        if hit is None:
            if logged: stats["rows with something logged, no part for them"] += 1
            continue
        per.setdefault((d, hit), []).append(r)

    out, changed, retyped, check = [], 0, 0, {"same": 0, "differs": []}
    left_notes: dict[str, list[str]] = {}
    kinds: dict[str, int] = {}
    for d in sorted(days):
        if not lo <= d <= hi: continue
        for i, sec in enumerate(days[d]["sections"]):
            rs = per.get((d, i), [])
            reads = [(r, read(r["ExerciseData"])) for r in rs]
            lifts = [(r, x) for r, x in reads if x.get("loads")]
            block_note = next((r["BlockNotes"].strip() for r in rs if r["BlockNotes"].strip()), "") or marked.get((d, i), "")
            ex_notes = [(r["ExerciseTitle"].strip(), r["ExerciseNotes"].strip()) for r in rs if r["ExerciseNotes"].strip()]
            anything = any(x["any"] for _, x in reads) or block_note or ex_notes
            if not anything and (d, i) not in done:
                continue
            # A part of one exercise he logged weights on is a lift.
            if sec["score_type"] == "checkmark" and len(sec.get("items", [])) == 1 and len(rs) == 1 and lifts:
                sec.update(score_type="load", format="strength", rounds=len(lifts[0][1]["loads"]))
                if sec["kind"] == "other": sec["kind"] = "strength"
                changed += 1
            row = {"date": d, "part": i, "title": sec["title"], "score_type": sec["score_type"]}
            notes: list[str] = []
            st = sec["score_type"]
            one = len(sec.get("items", [])) <= 1 and len(rs) <= 1
            if st == "load" and lifts and len(rs) == 1:
                x = lifts[0][1]
                loads = [v for v in x["loads"] if v > 0]
                row["values"] = {"set_loads": loads, "set_made": [True] * len(loads), "load_unit": "kg"} if len(loads) > 1 else {"load": loads[0], "load_unit": "kg"}
                if x["reps"] and len(set(x["reps"])) > 1: notes.append("Reps: " + ", ".join(str(v) for v in x["reps"]))
                notes += [t for _, t in ex_notes]
            else:
                for r, x in reads:
                    if x["any"]: notes.append(x["text"] if one else f"{r['ExerciseTitle'].strip()}: {x['text']}")
                notes += [t if one else f"{who}: {t}" for who, t in ex_notes]
                first = block_note.split("\n")[0].strip() if block_note else ""
                cap = sec.get("time_cap_sec")
                tm = re.fullmatch(r"(\d{1,3}):(\d\d)", first)
                rr = re.fullmatch(r"(\d{1,2})\s*rounds?\s*\+\s*(\d{1,3})\s*[a-z]*\.?", first.lower())
                if st == "checkmark":
                    row["values"] = {}
                elif st == "time" and tm and not (cap and int(tm.group(1)) * 60 + int(tm.group(2)) > cap):
                    row["values"] = {"time_sec": int(tm.group(1)) * 60 + int(tm.group(2))}
                elif st == "rounds_reps" and rr:
                    row["values"] = {"rounds": int(rr.group(1)), "reps": int(rr.group(2))}
                else:
                    # No score this part can take (intervals written as one AMRAP, a time inside a
                    # sentence): TrainHeroic had no score there either. The part becomes a tick, so
                    # his words stay on it.
                    if not (notes or block_note):
                        kinds[f"{st}: marked done, no score to bring"] = kinds.get(f"{st}: marked done, no score to bring", 0) + 1
                        continue
                    sec["score_type"] = row["score_type"] = st = "checkmark"
                    row["values"] = {}
                    retyped += 1
            if block_note: notes.append(block_note)
            row["notes"] = "\n".join(notes)
            what = "sets of a lift" if st == "load" else st if row["values"] else ("tick with his words" if row["notes"] else "tick, marked done")
            kinds[what] = kinds.get(what, 0) + 1
            out.append(row)
            # The same lift as the session read shows it ("5 x 4 @ 125, 127.5 kg"): a check of the pounds rule.
            if st == "load":
                abr = next((e.get("abr") or "" for a in session_of.get(d, []) for s in a.get("sets") or [] if place.get(int(s.get("id") or 0)) == (d, i) for e in s.get("exercises") or []), "")
                m = re.search(r"@\s*([\d., ]+)\s*kg", abr)
                if m:
                    theirs = [float(v) for v in m.group(1).replace(" ", "").split(",") if v]
                    mine = [float(v) for v in lifts[0][1]["loads"] if v > 0]
                    if theirs == mine or (len(set(mine)) == 1 and theirs == mine[:1]): check["same"] += 1
                    else: check["differs"].append((d, sec["title"], abr.strip(), mine))

    # The session's own note, RPE and minutes, and words that found no part: on the day's first result.
    first_of: dict[str, dict] = {}
    for r in out: first_of.setdefault(r["date"], r)
    lost = 0
    for d in sorted(set(session_note) | set(left_notes) | set(session_of)):
        if not lo <= d <= hi: continue
        a = next((a for a in session_of.get(d, []) if a.get("logged") or a.get("completed")), None)
        extra = []
        note = session_note.get(d) or ((a or {}).get("notes") or "").strip()
        facts = " · ".join(x for x in (f"RPE {a['rpe']}" if a and a.get("rpe") else "", f"{a['session_duration']} min" if a and a.get("session_duration") else "") if x)
        if note or facts: extra.append("Session: " + " | ".join(x for x in (facts, note) if x))
        extra += left_notes.get(d, [])
        if not extra: continue
        if d not in first_of:
            lost += 1; continue
        first_of[d]["notes"] = "\n\n".join(x for x in (first_of[d]["notes"], *extra) if x)

    for r in out:
        r["key"] = f"th:{name}:{r['date']}:{r['part']}"
        r["notes"] = r["notes"][:4000]
    path.write_text(json.dumps(sorted(days.values(), key=lambda d: d["date"]), ensure_ascii=False, indent=1), encoding="utf-8")
    res = ROOT / "athletes" / name / "results.json"
    res.write_text(json.dumps({"results": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{name}: {len(out)} results on {len(first_of)} days, {min(first_of)} .. {max(first_of)} → {res}")
    for k, v in sorted(kinds.items(), key=lambda x: -x[1]): print(f"  {v:4d}  {k}")
    print(f"  parts now scored by load (were a tick): {changed} → {path}")
    print(f"  timed parts with his words and no score in them, now a tick: {retyped}")
    print(f"  lifts checked against the session read: {check['same']} the same, {len(check['differs'])} differ")
    for x in check["differs"][:10]: print("    ", x)
    print(f"  export rows with something logged and no part for them: {stats['rows with something logged, no part for them']}")
    print(f"  days with a session note or leftover words and no result to hold them: {lost}")


if __name__ == "__main__":
    main()
