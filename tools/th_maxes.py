"""An athlete's working maxes in TrainHeroic → kilos per movement of the club's library in Torus.

    TH_ACCOUNT=forge TH_ROOT=<folder> .venv/bin/python tools/th_maxes.py <name>

Reads recordings/<name>-numbers.json (download_sessions.py) and recordings/<name>-calendar.json,
writes athletes/<name>/maxes.json. No call to TrainHeroic. Which maxes are taken:
  - typed by hand (M) and from a logged single (A): always;
  - estimated by TrainHeroic from sets of several reps (E): only for a lift the coach programs in
    percent, because the percent needs a number.
Pounds become kilos, rounded to half a kilo. A max goes to the movement its name matches in the
club's library (recordings/sinergy-movements.json); two names on one movement: the newer one wins.
Names with no movement are listed, not dropped silently. A number the coach gave himself goes in
athletes/<name>/max-overrides.json ({"<slug>": kilos}) and wins over TrainHeroic's.
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT
from th_to_sinergy import library, norm

KG = 0.45359237


def main():
    name = sys.argv[1]
    lib = library()
    items = json.loads((ROOT / "recordings" / f"{name}-numbers.json").read_text())[0]["items"]
    cal = json.loads((ROOT / "recordings" / f"{name}-calendar.json").read_text())
    in_percent: dict[int, int] = {}
    for p in cal:
        for s in p["sets"].values():
            for e in s["exercises"]:
                if int(e.get("param_2_type") or 0) == 2:
                    i = e.get("reference_max_exercise_id") or e["exercise_id"]
                    in_percent[i] = in_percent.get(i, 0) + 1
    taken: dict[str, dict] = {}; no_movement, skipped = [], 0
    for x in items:
        if not x.get("wm_value"):
            continue
        how, pct = x.get("wm_how"), in_percent.get(x["exercise_id"], 0)
        if how == "E" and not pct:
            skipped += 1; continue
        v = float(x["wm_value"]) * (KG if (x.get("wm_units") or "lb") == "lb" else 1)
        row = {"name": x["title"], "kg": round(v * 2) / 2, "set_on": x.get("wm_created_on"), "how": how, "percent_rows": pct}
        slug = lib.get(norm(x["title"]))
        if not slug:
            no_movement.append(row); continue
        row["slug"] = slug
        if slug not in taken or (row["set_on"] or "") > (taken[slug]["set_on"] or ""):
            taken[slug] = row
    # The coach's own word beats TrainHeroic's: athletes/<name>/max-overrides.json, {"<slug>": kilos}.
    over = ROOT / "athletes" / name / "max-overrides.json"
    if over.exists():
        for slug, kg in json.loads(over.read_text()).items():
            was = taken.get(slug, {})
            taken[slug] = {"name": was.get("name", slug), "kg": float(kg), "set_on": was.get("set_on"), "how": "coach",
                           "percent_rows": was.get("percent_rows", 0), "slug": slug}
    out = ROOT / "athletes" / name / "maxes.json"
    out.write_text(json.dumps({"maxes": sorted(taken.values(), key=lambda r: r["slug"]),
                               "no_movement": sorted(no_movement, key=lambda r: (-r["percent_rows"], r["name"]))}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{name}: {len(taken)} maxes on a movement, {len(no_movement)} with no movement in the library, {skipped} estimates left out (not programmed in percent) → {out}")
    for r in sorted(taken.values(), key=lambda r: -r["percent_rows"]):
        print(f"   {r['slug']:<26} {r['kg']:>6} kg  {r['how']} {r['set_on']}  ({r['name']}; in percent {r['percent_rows']}x)")
    print("  no movement:", ", ".join(f"{r['name']} {r['kg']} kg ({r['percent_rows']}x)" for r in sorted(no_movement, key=lambda r: -r["percent_rows"])[:40]))


if __name__ == "__main__":
    main()
