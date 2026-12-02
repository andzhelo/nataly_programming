"""Shared helpers: athlete config from profile frontmatter-ish constants."""
from __future__ import annotations
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

from th_api import ACCOUNT

# Nataly's account: files live in this repo, athletes are listed here.
# Another account (TH_ACCOUNT=forge): files live in the folder TH_ROOT names (that club's own
# repo), and its athletes are in <TH_ROOT>/athletes.json as {"name": [athlete_id, program_id]}.
if ACCOUNT == "nataly":
    ROOT = Path(__file__).resolve().parent.parent
    ATHLETES = {
        # name: (athlete_id, program_id)
        "eddie": (2615164, 4414542),
        "yael": (1350249, 4664346),
    }
else:
    if not os.environ.get("TH_ROOT"):
        raise SystemExit(f"TH_ACCOUNT={ACCOUNT}: set TH_ROOT to the folder that holds this account's files")
    ROOT = Path(os.environ["TH_ROOT"]).expanduser().resolve()
    if not ROOT.is_dir():
        raise SystemExit(f"TH_ROOT {ROOT} is not a folder")
    _f = ROOT / "athletes.json"
    ATHLETES = {k: tuple(v) for k, v in json.loads(_f.read_text()).items()} if _f.exists() else {}


def athlete_ids(name: str) -> tuple[int, int]:
    if name not in ATHLETES:
        raise SystemExit(f"unknown athlete {name!r}; known: {', '.join(ATHLETES)}")
    return ATHLETES[name]


def week_range(week_start: str) -> tuple[date, date]:
    ws = date.fromisoformat(week_start)
    if ws.weekday() != 6:
        raise SystemExit(f"{week_start} is not a Sunday")
    return ws, ws + timedelta(days=6)


def sessions_in_week(cal: dict, ws: date, we: date) -> list[dict]:
    out = [p for p in cal.get("programWorkouts", []) if not p.get("deleted") and ws <= date.fromisoformat(p["date"]) <= we]
    return sorted(out, key=lambda p: (p["date"], p.get("session") or 0))
