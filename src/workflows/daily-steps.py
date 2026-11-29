import os
from datetime import date, timedelta

from dotenv import load_dotenv

from src.helpers import get_garmin_client, get_notion_client


def get_all_daily_steps(garmin):
    """
    Get daily step counts from Garmin Connect, excluding today.

    Defaults to yesterday only. Set GARMIN_STEPS_BACKFILL_DAYS (e.g. 1300) to load history.
    Fetched in 28-day chunks to stay within Garmin's per-request range limit.
    """
    days = max(1, int(os.getenv("GARMIN_STEPS_BACKFILL_DAYS", "1")))
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days - 1)

    daily_steps = []
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(chunk_start + timedelta(days=27), end)
        daily_steps += garmin.get_daily_steps(chunk_start.isoformat(), chunk_end.isoformat()) or []
        chunk_start = chunk_end + timedelta(days=1)

    # Skip days with no data (e.g. before the watch was owned)
    daily_steps = [d for d in daily_steps if d.get('totalSteps')]
    print(f"Fetched {len(daily_steps)} days of steps from Garmin ({start} to {end}).")
    return daily_steps


def daily_steps_exist(client, database_id, activity_date):
    """
    Check if daily step count already exists in the Notion database.
    """
    query = client.databases.query(
        database_id=database_id,
        filter={
            "and": [
                {"property": "Date", "date": {"equals": activity_date}},
                {"property": "Activity Type", "title": {"equals": "Walking"}}
            ]
        }
    )
    results = query['results']
    return results[0] if results else None


def steps_need_update(existing_steps, new_steps):
    """
    Compare existing steps data with imported data to determine if an update is needed.
    """
    existing_props = existing_steps['properties']
    activity_type = "Walking"

    return (
        existing_props['Total Steps']['number'] != new_steps.get('totalSteps') or
        existing_props['Step Goal']['number'] != new_steps.get('stepGoal') or
        existing_props['Total Distance (mi)']['number'] != round((new_steps.get('totalDistance') or 0) / 1609.344, 2) or
        ''.join(t['plain_text'] for t in existing_props['Activity Type']['title']) != activity_type
    )


def update_daily_steps(client, existing_steps, new_steps):
    """
    Update an existing daily steps entry in the Notion database with new data.
    """
    total_distance = new_steps.get('totalDistance')
    if total_distance is None:
        total_distance = 0
    properties = {
        "Activity Type": {"title": [{"text": {"content": "Walking"}}]},
        "Total Steps": {"number": new_steps.get('totalSteps')},
        "Step Goal": {"number": new_steps.get('stepGoal')},
        "Total Distance (mi)": {"number": round(total_distance / 1609.344, 2)}
    }

    update = {
        "page_id": existing_steps['id'],
        "properties": properties,
    }

    client.pages.update(**update)


def create_daily_steps(client, database_id, steps):
    """
    Create a new daily steps entry in the Notion database.
    """
    total_distance = steps.get('totalDistance')
    if total_distance is None:
        total_distance = 0
    properties = {
        "Activity Type": {"title": [{"text": {"content": "Walking"}}]},
        "Date": {"date": {"start": steps.get('calendarDate')}},
        "Total Steps": {"number": steps.get('totalSteps')},
        "Step Goal": {"number": steps.get('stepGoal')},
        "Total Distance (mi)": {"number": round(total_distance / 1609.344, 2)}
    }

    page = {
        "parent": {"database_id": database_id},
        "properties": properties,
    }

    client.pages.create(**page)


def main():
    load_dotenv()

    # Initialize Garmin and Notion clients using environment variables
    garmin_client, _ = get_garmin_client()
    notion_client, notion_dbs = get_notion_client()

    database_id = notion_dbs.daily_steps

    daily_steps = get_all_daily_steps(garmin_client)
    for steps in daily_steps:
        steps_date = steps.get('calendarDate')
        existing_steps = daily_steps_exist(notion_client, database_id, steps_date)
        if existing_steps:
            if steps_need_update(existing_steps, steps):
                update_daily_steps(notion_client, existing_steps, steps)
        else:
            create_daily_steps(notion_client, database_id, steps)


if __name__ == '__main__':
    main()
