#!/usr/bin/env python3
"""
todoist_today_scheduler.py
----------------------------------------
Sets all Todoist overdue tasks with the '@today' label to be due today.
Requires a Todoist REST API token in the environment variable TODOIST_TOKEN.

Required Packages:
 - requests
 - tzdata
"""

import logging
import os
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import requests

API_BASE = "https://api.todoist.com/api/v1"
TOKEN = os.environ.get("TODOIST_TOKEN")
CURRENT_TIME_ZONE = os.environ.get("TZ", "America/New_York")

MAX_RETRIES = 5
RETRY_BACKOFF_BASE_SECONDS = 2

if not TOKEN:
    raise SystemExit("Error: TODOIST_TOKEN environment variable is not set.")

HEADERS = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}


def request_with_retry(method: str, url: str, **kwargs) -> requests.Response:
    """Issue a request, retrying with exponential backoff on 5xx responses or connection errors."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.request(method, url, **kwargs)
        except requests.exceptions.ConnectionError as exc:
            if attempt == MAX_RETRIES:
                raise
            delay = RETRY_BACKOFF_BASE_SECONDS ** attempt
            logging.warning("Connection error on attempt %d/%d: %s. Retrying in %ds…", attempt, MAX_RETRIES, exc, delay)
            time.sleep(delay)
            continue

        if resp.status_code >= 500 and attempt < MAX_RETRIES:
            delay = RETRY_BACKOFF_BASE_SECONDS ** attempt
            logging.warning(
                "Server error %d on attempt %d/%d for %s. Retrying in %ds…",
                resp.status_code, attempt, MAX_RETRIES, url, delay,
            )
            time.sleep(delay)
            continue

        return resp

    raise RuntimeError("unreachable")  # loop always returns or raises


def get_overdue_tasks_with_label(label: str) -> list[dict]:
    """Fetch all overdue tasks containing the given label ID."""
    resp = request_with_retry(
        "GET", f"{API_BASE}/tasks/filter", headers=HEADERS, params={"query": f"@{label} & overdue"}
    )
    resp.raise_for_status()
    resp_dict = resp.json()
    if "results" in resp_dict:
        return resp_dict["results"]
    else:
        raise ValueError(f"Unexpected response from Todoist: {resp_dict}")


def set_task_due_today(task: dict, today_date: date) -> None:
    """
    Set a task's due date to today (ISO format).

    Example task dict::
       {'id': '9722671294', 'project_id': '1490560962', 'content': 'Recurring task', 'description': '',
        'is_completed': False, 'labels': ['today'], 'priority': 1, 'created_at': '2025-11-11T04:36:20.496387Z',
        'due': {'date': '2025-11-09', 'string': 'every day', 'lang': 'en', 'is_recurring': True},
        'url': 'https://app.todoist.com/app/task/9722671294', 'duration': None, 'deadline': None}
    """
    post = request_with_retry(
        "POST",
        f"{API_BASE}/tasks/{task['id']}",
        headers=HEADERS,
        json={
            **({"due_string": task["due"]["string"]}
               if task["due"] and isinstance(task["due"]["string"], str) and task["due"]["is_recurring"]
               else {"due_date": today_date.isoformat()}),
        },
    )
    if post.status_code != 200:
        logging.error(f"Failed to update task %s: %s", task["id"], post.text)


def main():
    logging.debug("Fetching overdue tasks with @today label…")
    tasks = get_overdue_tasks_with_label("today")
    if not tasks:
        logging.warning("No overdue tasks found with the @today label.")
        return

    today_date = datetime.now(ZoneInfo(CURRENT_TIME_ZONE)).date()
    logging.info(f"Found %d overdue tasks. Updating due dates to today (%s)…", len(tasks), today_date.isoformat())
    for task in tasks:
        logging.debug("Updating task: %s", task)
        set_task_due_today(task, today_date)
        logging.debug(f"Updated: %s", task['content'])

    logging.info("Done.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    logging.debug("Current time zone: %s", CURRENT_TIME_ZONE)
    main()
