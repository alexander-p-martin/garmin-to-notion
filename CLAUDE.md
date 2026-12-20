# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A set of standalone Python scripts that pull data from Garmin Connect (via `garminconnect`) and upsert it into Notion databases (via `notion-client` 2.2.1). It runs weekly in GitHub Actions ([.github/workflows/sync_garmin_to_notion.yml](.github/workflows/sync_garmin_to_notion.yml)); there is no server or long-running process.

## Commands

Dependencies are managed with `uv` (Python 3.13, see [pyproject.toml](pyproject.toml)). There is no test suite, linter, or build step.

```shell
uv sync                                          # install deps
uv run python -m src.workflows.garmin-activities # sync activities
uv run python -m src.workflows.personal-records  # sync personal records
uv run python -m src.workflows.daily-steps       # sync daily steps
uv run python -m src.workflows.sleep-data        # sync sleep (disabled in CI; no sleep DB configured)
uv run python scripts/generate-garmin-token.py   # interactive: produce GARMIN_AUTH_TOKEN JSON
```

Workflow files have hyphenated names, so they can't be imported normally. Run them with `python -m` from the repo root so that `from src.helpers import ...` resolves. Every run writes to the real Notion databases configured in `.env`. There is no dry-run mode, except in `scripts/recategorize-tkd.py`, which has one.

## Configuration

Env vars are loaded from `.env` via `python-dotenv` (template: [.example.env](.example.env)); in CI they come from repo secrets.

- `GARMIN_AUTH_TOKEN`: inline OAuth token JSON (not a file path). Garmin can rotate the refresh token on each refresh, so the token must be persisted between runs.
- `GARMIN_TOKEN_FILE` (optional; set in CI): path to a JSON token file. It is seeded from `GARMIN_AUTH_TOKEN`, passed to `garminconnect` as a path so refreshes are written back to it, and shared by every script in a run. The workflow's last step saves it to the `GARMIN_AUTH_TOKEN` secret using the `GH_SECRETS_PAT` secret (a fine-grained PAT with Secrets read/write). Without it (e.g. locally), the token is used inline and refreshed in memory only. See [src/helpers/_get_garmin_client.py](src/helpers/_get_garmin_client.py) and [README_AUTH_SETUP.md](README_AUTH_SETUP.md). A 401 / `Failed to retrieve social profile` means you need to generate a new token.
- `NOTION_TOKEN`, `NOTION_DB_ID` (activities), `NOTION_PR_DB_ID`, `NOTION_STEPS_DB_ID`, `NOTION_SLEEP_DB_ID`.
- `GARMIN_ACTIVITIES_FETCH_LIMIT` (default 10 locally, 30 in CI): how many recent activities to fetch, paged 100 at a time, so large values work for a full-history backfill.
- `GARMIN_STEPS_BACKFILL_DAYS` (default 1, which means only yesterday; 8 in CI): fetched in 28-day chunks because of Garmin's range limit.

The timezone is `America/Chicago`. It is hardcoded in the workflow `TZ` and in the scripts (`pytz`/`ZoneInfo`), so change all of them together.

## Architecture

- [src/helpers/](src/helpers/): `get_garmin_client()` and `get_notion_client()` each return `(client, config dataclass)`. The Notion `Client` subclass overrides `request()` to pace calls at about 3 requests/sec and to retry on 429 and 5xx responses (honoring `Retry-After`). All Notion traffic should go through this subclass.
- [src/workflows/](src/workflows/): one script per Notion database. Each follows the same pattern: fetch from Garmin, then for each record query Notion for an existing page (`*_exists`), then either `create_*` or, if `*_needs_update`, `update_*`.
  - The property names in these scripts (e.g. `"Distance (mi)"`, `"Subactivity Type"`, `"Long Date"`) must exactly match the Notion template's schema.
  - When you add a synced field, update the create, update, and needs_update functions together.
- Activity dedup (`activity_exists` in [garmin-activities.py](src/workflows/garmin-activities.py)) matches on activity name plus a ±5 minute date window, because Notion sometimes truncates datetimes. The Garmin activity ID is not stored.
- `format_activity_type()` maps Garmin type keys and activity-name keywords (e.g. "tkd", "barre", gym names) to the (Activity Type, Subactivity Type) categories used in Notion.
- **Activity Type, Subactivity Type, and the page icon are only written when they are empty.** This protects manual recategorizations in Notion from being overwritten by later syncs. Keep this behavior when you change the update logic.
- Units are imperial: meters are converted to miles (÷1609.344) and pace is shown as min/mi.

## scripts/

- `generate-garmin-token.py`: a self-contained `uv` script (inline deps). Users also run it straight from the upstream GitHub URL.
- `recategorize-tkd.py`: a one-time cleanup with hardcoded Notion IDs. It does a dry run by default and writes `tkd-recategorization.csv`; pass `--apply` to make changes.

## Notes

This is a fork of `chloevoyer/garmin-to-notion`. The README's links and its `python garmin-activities.py` instructions refer to the upstream layout, so use the `python -m src.workflows...` form above instead.
