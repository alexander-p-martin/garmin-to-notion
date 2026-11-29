"""
One-time cleanup: split Garmin "Tkd" activities into real Taekwondo sessions vs. weight-training
sessions, using the Weight Training database as the source of truth plus a weekday rule.

Dry run (default) writes tkd-recategorization.csv for review and changes nothing:
    uv run python scripts/recategorize-tkd.py
Apply the changes after reviewing the CSV:
    uv run python scripts/recategorize-tkd.py --apply

Rules (dates are local Central time):
  1. A lift is logged in the Weight Training DB that day           -> Strength  (lift log)
  2. Before 2023-09-26 (apartment gym): Tue/Thu/Sat (and Sun, flagged) -> Strength, else Taekwondo
  3. From 2023-09-26: Tue/Thu/Sat/Sun, or Fri from 2024-01-01 on        -> Strength  (weekday rule)
  4. Otherwise (Mon/Wed, or Fri before 2024)                            -> Taekwondo (weekday rule)
"""
import csv
import os
import sys
from collections import Counter
from datetime import date, datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv  # noqa: E402

from src.helpers import get_notion_client  # noqa: E402

WEIGHT_TRAINING_DB_ID = "350310ca-2d06-4adf-93be-0dfc2a15b5b6"
LOCAL_TZ = ZoneInfo("America/Chicago")
GYM_START = date(2023, 9, 26)
FRIDAY_LIFTS_START = date(2024, 1, 1)
STRENGTH = ("Strength", "Strength")
TAEKWONDO = ("Taekwondo", "Taekwondo")
CSV_PATH = "tkd-recategorization.csv"

# Activity names that are always real TKD sessions, regardless of date (lowercase)
ALWAYS_TKD_NAMES = ["maple grove tkd"]
# Activity names that are always lifting sessions, regardless of date (lowercase)
ALWAYS_STRENGTH_NAMES = ["edina tkd", "st louis park tkd", "minneapolis tkd"]

# Manual corrections after reviewing the dry run (page_id -> category)
OVERRIDES = {
    "4174b107-2d4c-8136-86e4-dc0b23332430": TAEKWONDO,
    "4174b107-2d4c-81e2-815b-f3dd346587db": TAEKWONDO,
    "4174b107-2d4c-81bd-846b-d34fbd2edd2a": TAEKWONDO,
    "4174b107-2d4c-8138-8b8c-d939d9082ac6": TAEKWONDO,
    "4174b107-2d4c-81f5-9873-d427d0dfaca5": TAEKWONDO,
}


def query_all(client, database_id, **kwargs):
    results, cursor = [], None
    while True:
        page = client.databases.query(database_id=database_id, start_cursor=cursor, page_size=100, **kwargs) \
            if cursor else client.databases.query(database_id=database_id, page_size=100, **kwargs)
        results += page["results"]
        if not page.get("has_more"):
            return results
        cursor = page["next_cursor"]


def to_local_date(iso: str) -> date:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    if dt.tzinfo is None:  # date-only values
        return dt.date()
    return dt.astimezone(LOCAL_TZ).date()


def classify(d: date, lift_days: set[date]):
    if d in lift_days:
        return STRENGTH, "lift logged that day"
    wd = d.weekday()  # Mon=0
    if d < GYM_START:
        # Apartment-gym era: Tue/Thu/Sat were lift days; Sunday is a guess, flagged for review
        if wd in (1, 3, 5):
            return STRENGTH, "weekday rule (apartment gym)"
        if wd == 6:
            return STRENGTH, "weekday rule (Sunday, apartment gym - check)"
        return TAEKWONDO, "weekday rule (TKD day)"
    if wd in (1, 3, 5, 6) or (wd == 4 and d >= FRIDAY_LIFTS_START):
        return STRENGTH, "weekday rule (lift day)"
    return TAEKWONDO, "weekday rule (TKD day)"


def main():
    apply = "--apply" in sys.argv
    load_dotenv()
    client, dbs = get_notion_client()

    print("Reading Weight Training log...")
    lifts = query_all(client, WEIGHT_TRAINING_DB_ID)
    lift_days = {to_local_date(p["created_time"]) for p in lifts}
    print(f"  {len(lifts)} lift rows across {len(lift_days)} days")

    print("Reading Garmin 'Tkd' activities...")
    acts = query_all(client, dbs.activities, filter={"property": "Activity Name", "title": {"contains": "Tkd"}})
    print(f"  {len(acts)} activities")

    rows, summary = [], Counter()
    for p in acts:
        props = p["properties"]
        start = (props["Date"]["date"] or {}).get("start")
        if not start:
            continue
        d = to_local_date(start)
        name = "".join(t["plain_text"] for t in props["Activity Name"]["title"])
        if p["id"] in OVERRIDES:
            (new_type, new_sub), reason = OVERRIDES[p["id"]], "manual override"
        elif any(n in name.lower() for n in ALWAYS_TKD_NAMES):
            (new_type, new_sub), reason = TAEKWONDO, "name rule (always TKD)"
        elif any(n in name.lower() for n in ALWAYS_STRENGTH_NAMES):
            (new_type, new_sub), reason = STRENGTH, "name rule (always Strength)"
        else:
            (new_type, new_sub), reason = classify(d, lift_days)
        cur_type = (props["Activity Type"]["select"] or {}).get("name")
        cur_sub = (props["Subactivity Type"]["select"] or {}).get("name")
        name = "".join(t["plain_text"] for t in props["Activity Name"]["title"])
        changed = (cur_type, cur_sub) != (new_type, new_sub)
        summary[(new_type, reason)] += 1
        rows.append({
            "date": d.isoformat(), "weekday": d.strftime("%a"), "name": name,
            "duration_min": props["Duration (min)"]["number"],
            "current_type": cur_type, "new_type": new_type, "new_subtype": new_sub,
            "reason": reason, "will_change": changed, "page_id": p["id"],
        })

    rows.sort(key=lambda r: r["date"])
    with open(CSV_PATH, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    print("\nProposed categories:")
    for (t, reason), n in sorted(summary.items()):
        print(f"  {t:<10} {n:>4}  ({reason})")
    to_change = [r for r in rows if r["will_change"]]
    print(f"\n{len(to_change)} of {len(rows)} activities would change. Review: {CSV_PATH}")

    if not apply:
        print("Dry run only. Re-run with --apply to update Notion.")
        return

    for i, r in enumerate(to_change, 1):
        client.pages.update(page_id=r["page_id"], properties={
            "Activity Type": {"select": {"name": r["new_type"]}},
            "Subactivity Type": {"select": {"name": r["new_subtype"]}},
        })
        if i % 50 == 0:
            print(f"  updated {i}/{len(to_change)}")
    print(f"Done. Updated {len(to_change)} activities.")


if __name__ == "__main__":
    main()
