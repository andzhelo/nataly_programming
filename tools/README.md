# Tools

All scripts run with the repo's venv: `.venv/bin/python tools/<script>`. First time on a
machine: `./setup.sh`, then `tools/th_login.py` (Nataly logs in once; the session is kept
in `~/.nataly_programming/th-profile`, no password is ever stored by us).

| Script | What it does |
|---|---|
| `th_login.py` | One-time login in the uploader's own browser profile. |
| `upload_week.py <week-file> [--dry-run] [--replace] [--only DATE]` | Creates the week's sessions in TrainHeroic, UNPUBLISHED, then reads them back and verifies. Refuses unknown exercise names. Never touches published sessions. |
| `download_week.py <athlete> <sunday> [-o file]` | Writes a week file from what is in TrainHeroic. |
| `download_all.py <athlete> [--keep]` | Every session the athlete has in TrainHeroic: a week file per week, and the calendar's raw answer in `recordings/` (gitignored). |
| `th_to_sinergy.py <athlete>` | That raw answer → `athletes/<athlete>/sinergy.json`, the days `scripts/days-to-sql --json` takes in the sinergy repo. No AI read. |
| `th_results.py <athlete> [<training_data.csv>] [--from D] [--to D]` | What the athlete logged (his own data export + the recorded session reads) → `athletes/<athlete>/results.json` for `scripts/results-to-sql` in the sinergy repo, and corrects `sinergy.json` (a lift he logged weights on is scored by load). Every weight in the export is pounds. Run after `th_to_sinergy.py`. With no export file it writes no results and only makes a part of one exercise a lift where the session reads print weights (the athlete brings the scores in the app). |
| `delete_week.py <athlete> <sunday>` | Deletes UNPUBLISHED sessions of that week (asks for confirmation). |
| `weekfile.py <week-file> [--json]` | Parses and summarises a week file (format check). |
| `th_record.py [name]` | Opens the profile browser and records traffic to `recordings/*.har` for reverse-engineering. HARs contain session tokens: gitignored, never share. |
| `publish_sinergy.py <week-file> [--dry-run] [--publish] [--only DATE] [--track NAME]` | Posts a week (athlete or track file) to Sinergy's `week-publish` function. Login from `SINERGY_LOGIN`/`SINERGY_PASSWORD` or a prompt; target from `SINERGY_URL`/`SINERGY_ANON_KEY` (default: the hosted project). |
| `th_api.py` | The API client. `aliases.json`: Nataly's shorthand -> library exercise names. |

Timing: TrainHeroic answers in ~3 s per call; a 4-day week uploads in about 3 minutes
(days run in parallel).

## How auth works

The coach web app sends `session-token: <app-Session cookie>` and `api-token: DISABLED`
on every call. `th_api.get_token()` reads that cookie from the browser profile and caches
it in `~/.nataly_programming/session-token`. If calls start failing with 401, run
`th_login.py` again.

## API notes (unofficial, observed 2026-11-07)

- Set types: 4 = exercise list, 5 = plain text (warm-up, metcon).
- Param types: 3 reps, 4 time mm:ss, 1 weight lb, 19 weight kg, 2 weight %, 24 rep range, 14 RPE, 18 seconds.
- Creating an exercise with a kg load in one request converts it to lb. Create with reps
  only, then update the same record with kg (two calls). `th_api.add_exercises` does this.
- `calendar/edit/{athlete}/{y}/{m}/{d}` returns roughly the surrounding 6 weeks.
- Not yet reverse-engineered: reading Eddie's logged results (loads/notes he enters).

## Another coach's account

`TH_ACCOUNT=<name>` (unset: Nataly's) picks the TrainHeroic account: its own browser profile and
token under `~/.nataly_programming/`. Every account but Nataly's is read-only: `th_api.py` stops
any call that is not a GET before it is sent. Its files go to the folder `TH_ROOT` names, with
the athletes in `<TH_ROOT>/athletes.json` as `{"name": [athlete_id, program_id]}`.

    TH_ACCOUNT=forge .venv/bin/python tools/th_login.py
    TH_ACCOUNT=forge TH_ROOT=<folder> .venv/bin/python tools/download_all.py <athlete> --from 2025-12-01
