# hubspot-calendar-check

Publishes a **subscribable calendar feed** (`.ics`) of the time slots that are
already **booked** on a public HubSpot meetings link, so you can see your booked
availability in any calendar app.

The tool reads the host's actual booked/busy blocks from the meetings link's
public availability API, clips them to working hours (**09:00–18:00 Berlin,
Mon–Fri**), and emits each as a busy block titled **"Booked (HubSpot)"**.

A GitHub Action rebuilds the feed **twice a day** and publishes it to GitHub
Pages. You subscribe to the URL once; your calendar re-polls it automatically.

> **Feed URL:** `https://denniskgit9.github.io/hubspot-calendar-check/busy.ics`

## How it works

1. `src/hubspot_client.py` fetches the public availability API
   (`api-eu1.hubapi.com/meetings-public/v3/book/availability-page`, no auth) for
   the next few months and reads `allUsersBusyTimes[].busyTimes` — the host's
   real booked periods.
2. `src/busy.py` clips each booked period to 09:00–18:00 on weekdays, drops past
   time, and merges overlapping/adjacent blocks.
3. `src/ics_writer.py` writes a full-snapshot `output/busy.ics` with deterministic
   event UIDs (re-publishing updates events in place; freed slots disappear).
4. `.github/workflows/sync.yml` runs twice a day and pushes the feed with retained commit history to
   the `gh-pages` branch (served by Pages "Deploy from a branch" — no Actions
   artifact storage involved). Every run rebuilds unconditionally: `compute_busy()`
   drops anything before the actual time at run time, so there's no need to
   gate on the schedule landing at a particular hour — which matters because
   GitHub does not guarantee scheduled runs fire on time and can delay them by
   hours, especially for crons at the top of the hour. (`src/timeguard.py` /
   `should_run()` still exist for opt-in local/manual use via `python -m
   src.main` without `--once`, but the CI workflow no longer relies on them.)

## One-time setup

1. **Run the workflow once:** **Actions → hubspot-busy-ics → Run workflow**.
   This builds the feed and pushes it to the `gh-pages` branch.
2. **Enable GitHub Pages:** repo **Settings → Pages → Source = "Deploy from a
   branch"**, branch **`gh-pages`**, folder **`/ (root)`**.
3. **Subscribe in Google Calendar:** *Other calendars → ＋ → Subscribe to
   calendar / From URL* → paste the feed URL above. (Apple/Outlook calendars work
   the same way via their "subscribe to calendar" option.)

Google refreshes subscribed URLs on its own cadence (often several hours up to a
day) — this is a Google behavior, not something the feed controls.

The legacy public endpoint needs no secret. If it no longer exposes busy periods,
configure a HubSpot access token with `scheduler.meetings.meeting-link.read`
as the GitHub Actions secret `HUBSPOT_ACCESS_TOKEN`; the sync then uses the
versioned authenticated Scheduler API. Confirm token eligibility in HubSpot.
The push uses the built-in `GITHUB_TOKEN`.

> **Note:** GitHub Pages on a **private** repo requires a paid plan (Pro/Team).
> If the repo is private and on the Free plan, either make it public or host the
> generated `busy.ics` somewhere with a public HTTPS URL.

## Run / test locally

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

# Compute and print booked slots without writing anything:
python -m src.main --once --dry-run

# Actually write output/busy.ics:
python -m src.main --once
```

Copy `.env.example` → `.env` to override any defaults (slug, working hours,
timezone, output path). All values are optional.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `HUBSPOT_SLUG` | `dennis-kwiatkowski` | Meetings link slug |
| `HUBSPOT_API_BASE` | `https://api-eu1.hubapi.com` | Regional API gateway (EU; use `https://api.hubapi.com` for US) |
| `HUBSPOT_AVAILABILITY_PATH` | `/meetings-public/v3/book/availability-page` | Public availability endpoint path |
| `HUBSPOT_REFERER_BASE` | `https://meetings-eu1.hubspot.com` | Meetings page host (Referer/Origin headers) |
| `MONTHS_AHEAD` | `3` | Months of availability to fetch (monthOffset 0…N-1) |
| `WORK_START_HOUR` / `WORK_END_HOUR` | `9` / `18` | Working-hours window (Berlin) |
| `WORK_DAYS` | `0,1,2,3,4` | Weekdays to consider (Mon=0 … Sun=6) |
| `TIMEZONE` | `Europe/Berlin` | Link timezone |
| `TARGET_HOUR` | `19` | Local hour the daily run fires |
| `OUTPUT_PATH` | `output/busy.ics` | Generated feed path |
| `CALENDAR_NAME` | `HubSpot Busy` | Subscribed calendar display name |

## Caveats

- The API exposes only free/busy timing — no meeting titles or attendees, so
  events are generic busy blocks.
- Busy blocks come from the host's connected calendar, clipped to working hours;
  buffers/min-notice are not included (only actual booked/blocked time).
- If HubSpot changes the JSON shape, `fetch_busy_periods` raises with a
  diagnostic snippet — confirm the live request in your browser's network tab and
  adjust `HUBSPOT_API_BASE` / `HUBSPOT_AVAILABILITY_PATH` or the parser.

## Empty-feed incidents and recovery

The sync retries three times and fails closed on missing/malformed busy data,
offline users, or an empty result. It never replaces a good feed with an
unverified empty snapshot. Logs show per-month shape and counts, not event
details or credentials. If all three attempts fail, check HubSpot's connected
availability calendar and the scheduling page troubleshooting mode. If the
public API no longer supplies busy times, configure the authenticated secret.
Run the workflow manually after repair. Only select allow_empty after checking
independently that the calendar really has no applicable busy events.
PR runs perform tests and a live read without publishing. Scheduled publishes
retain gh-pages history. The old force-push history may be unrecoverable;
this change cannot restore deleted historical snapshots by itself.
