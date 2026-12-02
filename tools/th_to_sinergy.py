"""An athlete's TrainHeroic calendar → days for Sinergy/Torus, with no AI read (2026-11-30).

    .venv/bin/python tools/th_to_sinergy.py yael      # reads recordings/yael-calendar.json
                                                      # writes athletes/yael/sinergy.json

Input: what tools/download_all.py kept. Output: the shape `scripts/days-to-sql --json` takes in
the sinergy repo. One part per TrainHeroic block, in its order:
  - its text is the block as TrainHeroic shows it (exercise, "4 x 6 @ 50 kg", the coach's note),
    kept in written_text with show_written on, so the athlete reads Nataly's words unchanged;
  - each exercise is also a row, linked to a movement of Sinergy's library when the name is one
    (recordings/sinergy-movements.json, read from the hosted database), so its video and maxes work;
  - a block of one exercise with kilos is scored by load; "For time" by time; "AMRAP n" by rounds
    and reps; everything else is a tick.
  - the video Nataly's TrainHeroic library has for an exercise goes on the part as a video link
    (video_links, Sinergy 0079), unless the row's movement in Sinergy already has its own demo.
Sessions Nataly never published are left out and listed. Two sessions on one date become one day.
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT

GENERIC = {"strength/power", "strength", "circuit", "superset", ""}
SHORT = {"db": "dumbbell", "kb": "kettlebell", "bb": "barbell", "oh": "overhead", "rdl": "romanian deadlift",
         "t2b": "toes to bar", "c2b": "chest to bar", "hspu": "handstand push up", "ohs": "overhead squat",
         "rmu": "ring muscle up", "bmu": "bar muscle up", "du": "double under"}


def norm(s: str) -> str:
    s = re.sub(r"[^a-z0-9א-ת ]+", " ", (s or "").lower().replace("&", " and "))
    words = [SHORT.get(w, w) for w in s.split()]
    words = " ".join(words).split()
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words)


def library() -> dict[str, str]:
    out: dict[str, str] = {}
    mv = json.loads((ROOT / "recordings" / "sinergy-movements.json").read_text())
    for m in sorted(mv, key=lambda m: m["club"]):          # the shared library first, the club's own wins
        for name in [m["en"], *(m.get("aliases") or [])]:
            if name and len(norm(name)) > 2:
                out[norm(name)] = m["slug"]
        out[norm(m["en"])] = m["slug"]
    return out


def kind_of(title: str, text: str) -> str:
    t = title.lower()
    if "warm" in t: return "warmup"
    if any(w in t for w in ("stretch", "mobility", "cool")): return "cooldown"
    if any(w in t for w in ("metcon", "conditioning", "interval", "finisher", "heart rate", "endurance", "strongman")): return "metcon"
    if any(w in t for w in ("skill", "tech", "drill", "muscle-up", "muscle up", "handstand", "hsw")): return "skill"
    if any(w in t for w in ("core", "accessor", "arm", "shoulder", "knee", "pelvic", "bicep")): return "accessory"
    return "other"


def text_format(text: str) -> dict:
    head = "\n".join(text.strip().split("\n")[:3]).lower()
    m = re.search(r"\bamrap\s*(\d{1,3})(?::(\d\d))?\b", head)
    if m:
        return {"format": "amrap", "score_type": "rounds_reps", "time_cap_sec": int(m.group(1)) * 60 + int(m.group(2) or 0)}
    if re.search(r"\bfor time\b", head):
        out = {"format": "for_time", "score_type": "time"}
        m = re.search(r"(?:time )?cap[: ]+(\d{1,3})(?::(\d\d))?", text.lower())
        if m: out["time_cap_sec"] = int(m.group(1)) * 60 + int(m.group(2) or 0)
        return out
    return {"format": "none", "score_type": "checkmark"}


def video(e: dict) -> dict | None:
    u = e.get("video_url") or ""
    m = re.search(r"(?:youtu\.be/|[?&]v=|/shorts/|/embed/|/live/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])", u)
    if not m:
        return None
    out = {"video_id": m.group(1), "title": re.sub(r"\s+", " ", e["title"]).strip()[:80]}
    t = re.search(r"[?&#](?:t|start)=(?:(\d+)m)?(\d+)s?\b", u)
    if t and (int(t.group(1) or 0) * 60 + int(t.group(2))) > 0:
        out["start"] = int(t.group(1) or 0) * 60 + int(t.group(2))
    return out


def videos(exs: list[dict], lib: dict[str, str], has_video: set[str]) -> list[dict]:
    out: list[dict] = []
    for e in exs:
        if lib.get(norm(e["title"])) in has_video:
            continue                                          # Sinergy shows that movement's own demo
        v = video(e)
        if v and not any(x["video_id"] == v["video_id"] for x in out):
            out.append(v)
    return out[:12]


def num(v):
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def exercise_row(e: dict, lib: dict[str, str]) -> tuple[dict, str, bool]:
    """→ (the row, its lines of text, has a load: kilos or a percent of a max)."""
    name = (e.get("title") or "").strip()
    abr = re.sub(r"\s+", " ", (e.get("abr") or "")).strip()
    note = (e.get("instruction") or "").strip()
    n = int(e.get("param_count") or 0)
    row: dict = {"raw_name": name}
    slug = lib.get(norm(name))
    if slug: row["slug"] = slug
    reps = [str(e.get(f"param_1_data_{i}") or "").strip() for i in range(1, n + 1)]
    if int(e.get("param_1_type") or 0) == 3 and reps and len(set(reps)) == 1 and reps[0].isdigit():
        row["reps"] = int(reps[0])
    if abr: row["reps_text"] = abr[:120]
    kilos = False
    if int(e.get("param_2_type") or 0) == 19:
        loads = [x for x in (num(e.get(f"param_2_data_{i}")) for i in range(1, n + 1)) if x]
        if loads:
            kilos = True
            row.update(load_m=max(loads), load_f=max(loads), load_unit="kg")
    if int(e.get("param_2_type") or 0) == 2:
        # A percent of the athlete's max (The Forge programs this way): the percent goes in the load
        # column with the unit "%", so Torus counts the kilos from his max. Different percents over
        # the sets ("6, 4, 2 @ 78, 82, 86 %") are kept as their range; the text shows each set.
        pcts = [x for x in (num(e.get(f"param_2_data_{i}")) for i in range(1, n + 1)) if x and 0 < x <= 200]
        if pcts:
            kilos = True
            row.update(load_m=min(pcts), load_unit="%")
            if max(pcts) != min(pcts): row["load_f"] = max(pcts)
    text = f"{name}: {abr}" if abr else name
    if note: text += "\n" + note
    return row, text, kilos


def block(s: dict, lib: dict[str, str], has_video: set[str]) -> dict | None:
    title = (s.get("title") or "").strip().rstrip(":")
    text = (s.get("instruction") or "").strip()
    exs = sorted([e for e in (s.get("exercises") or []) if e.get("title")], key=lambda e: int(e.get("order") or 0))
    plain = int(s.get("type") or 0) == 5 or bool(s.get("plain_text"))
    if not exs and not text:
        return None
    if plain:
        items = []
        for e in exs:                                         # named under a text block: for its video only
            slug = lib.get(norm(e["title"]))
            if slug and not any(i["slug"] == slug for i in items):
                items.append({"slug": slug, "raw_name": e["title"].strip()})
        if not text:
            text = "\n".join(e["title"].strip() for e in exs)
        sec = {"title": title or "Workout", "kind": kind_of(title, text), **text_format(text), "items": items[:20]}
    else:
        rows = [exercise_row(e, lib) for e in exs]
        lines = [t for _, t, _ in rows]
        if text: lines.insert(0, text)
        text = "\n\n".join(lines)
        names = " + ".join(r["raw_name"] for r, _, _ in rows)
        if title.lower() in GENERIC and names:
            title = names if len(names) <= 80 else rows[0][0]["raw_name"] + f" + {len(rows) - 1} more"
        one_lift = len(rows) == 1 and rows[0][2]
        k = kind_of(title, text)
        sec = {"title": title, "kind": "strength" if k == "other" else k, "format": "strength" if one_lift else "none",
               "score_type": "load" if one_lift else "checkmark", "items": [r for r, _, _ in rows]}
        if one_lift:
            sec["rounds"] = int(exs[0].get("param_count") or 0) or None
            if not sec["rounds"]: del sec["rounds"]
    links = videos(exs, lib, has_video)
    if links: sec["video_links"] = links
    sec["written_text"] = text
    sec["show_written"] = True
    return sec


def main():
    name = sys.argv[1]
    lib = library()
    has_video = {m["slug"] for m in json.loads((ROOT / "recordings" / "sinergy-movements.json").read_text()) if m["video"]}
    sessions = json.loads((ROOT / "recordings" / f"{name}-calendar.json").read_text())
    days: dict[str, dict] = {}
    left, unknown, known = [], {}, 0
    for p in sorted(sessions, key=lambda p: (p["date"], p.get("session") or 0)):
        if not p.get("published"):
            left.append(p["date"]); continue
        secs = [b for b in (block(s, lib, has_video) for s in sorted(p["sets"].values(), key=lambda s: int(s["order"] or 0))) if b]
        if not secs:
            continue
        title = (p.get("title") or "").strip()
        if re.fullmatch(r"[\d-]+", title): title = ""
        d = days.setdefault(p["date"], {"date": p["date"], "title": title, "sections": []})
        d["sections"] += secs
        if title and not d["title"]: d["title"] = title
    for d in days.values():
        if not d["title"]:
            # TrainHeroic's own title is the date. Sinergy needs a name: the day's lifts, else its first real part.
            lifts = [s["title"] for s in d["sections"] if s["score_type"] == "load"][:2]
            rest = [s["title"] for s in d["sections"] if s["kind"] not in ("warmup", "cooldown")][:1]
            d["title"] = (", ".join(lifts) or (rest[0] if rest else "Training"))[:80]
        d["source_text"] = "\n\n".join(f"{s['title']}\n{s['written_text']}" for s in d["sections"])
        for s in d["sections"]:
            for i in s["items"]:
                if "slug" in i: known += 1
                else: unknown[i["raw_name"]] = unknown.get(i["raw_name"], 0) + 1
    out = ROOT / "athletes" / name / "sinergy.json"
    out.write_text(json.dumps(sorted(days.values(), key=lambda d: d["date"]), ensure_ascii=False, indent=1), encoding="utf-8")
    parts = sum(len(d["sections"]) for d in days.values())
    print(f"  video links on parts: {sum(len(s.get('video_links', [])) for d in days.values() for s in d['sections'])}")
    print(f"{name}: {len(days)} days, {parts} parts, {min(days)} .. {max(days)} → {out}")
    print(f"  rows linked to a movement: {known}; not in Sinergy's library: {sum(unknown.values())} rows, {len(unknown)} names")
    print(f"  left out, never published in TrainHeroic: {', '.join(left) or 'none'}")
    (ROOT / "recordings" / f"{name}-unknown.json").write_text(json.dumps(dict(sorted(unknown.items(), key=lambda x: -x[1])), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
