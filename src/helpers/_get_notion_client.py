import os
import time
from dataclasses import dataclass

from notion_client import Client as _BaseClient
from notion_client.errors import HTTPResponseError

# Notion allows ~3 requests/second per integration.
MIN_SECONDS_BETWEEN_REQUESTS = 0.35
MAX_RETRIES = 6


class Client(_BaseClient):
    """Notion client that paces requests and retries on rate limits / server errors."""

    _last_request_at = 0.0

    def request(self, *args, **kwargs):
        for attempt in range(MAX_RETRIES + 1):
            wait = MIN_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - self._last_request_at)
            if wait > 0:
                time.sleep(wait)
            self._last_request_at = time.monotonic()
            try:
                return super().request(*args, **kwargs)
            except HTTPResponseError as e:
                status = getattr(e, "status", None)
                if attempt == MAX_RETRIES or not (status == 429 or (status and status >= 500)):
                    raise
                retry_after = e.headers.get("Retry-After") if getattr(e, "headers", None) else None
                delay = float(retry_after) if retry_after else min(2 ** attempt, 30)
                print(f"Notion returned {status}; retrying in {delay:.0f}s...")
                time.sleep(delay)

@dataclass(frozen=True)
class NotionDatabases:
    activities: str
    personal_records: str
    sleep: str
    daily_steps: str


def get_notion_client() -> tuple[Client, NotionDatabases]:
    print("Initializing Notion client...")

    notion_databases = NotionDatabases(
        activities=os.getenv("NOTION_DB_ID"),
        personal_records=os.getenv("NOTION_PR_DB_ID"),
        sleep=os.getenv("NOTION_SLEEP_DB_ID"),
        daily_steps=os.getenv("NOTION_STEPS_DB_ID"),
    )

    notion_token = os.getenv("NOTION_TOKEN")
    notion_client = Client(auth=notion_token)

    print("Notion client initialized.")

    return notion_client, notion_databases