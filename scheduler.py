"""
Scheduler — manages content calendar and multi-channel posting schedule.

Generates a weekly content plan, tracks what's been published,
and ensures no cluster gets over/under-represented.
"""
import json
import random
import time
from pathlib import Path
from datetime import datetime, timedelta

import config


CALENDAR_FILE = Path(__file__).parent / "content_calendar.json"


def load_calendar() -> list[dict]:
    if CALENDAR_FILE.exists():
        return json.loads(CALENDAR_FILE.read_text())
    return []


def save_calendar(calendar: list[dict]):
    CALENDAR_FILE.write_text(json.dumps(calendar, indent=2))


def generate_weekly_plan(start_date: str = None) -> list[dict]:
    """
    Generate a week of content slots based on channel posting schedules.
    Returns list of content slots to fill with scripts.
    """
    if start_date:
        start = datetime.strptime(start_date, "%Y-%m-%d")
    else:
        start = datetime.now()
        # Start from next Monday
        start += timedelta(days=(7 - start.weekday()) % 7)

    plan = []

    for day_offset in range(7):
        date = start + timedelta(days=day_offset)
        date_str = date.strftime("%Y-%m-%d")
        day_name = date.strftime("%A")

        for channel, ch_config in config.CHANNELS.items():
            for post_time in ch_config["posting_times"]:
                plan.append({
                    "date": date_str,
                    "day": day_name,
                    "time": post_time,
                    "channel": channel,
                    "format": ch_config["format"],
                    "cluster": None,  # to be filled
                    "topic": None,    # to be filled
                    "script_path": None,
                    "status": "planned",
                })

    # Sort by date + time
    plan.sort(key=lambda x: (x["date"], x["time"]))

    # Assign clusters with weighted distribution
    from scriptwriter import load_clusters, pick_topic
    clusters = load_clusters()

    for slot in plan:
        cluster_name, topic = pick_topic(clusters)
        slot["cluster"] = cluster_name
        slot["topic"] = topic

    return plan


def get_todays_slots(calendar: list[dict]) -> list[dict]:
    today = time.strftime("%Y-%m-%d")
    return [s for s in calendar if s["date"] == today and s["status"] == "planned"]


def mark_done(calendar: list[dict], index: int, script_path: str = None):
    if 0 <= index < len(calendar):
        calendar[index]["status"] = "done"
        calendar[index]["script_path"] = script_path
        save_calendar(calendar)


def get_stats(calendar: list[dict]) -> dict:
    """Content calendar stats."""
    total = len(calendar)
    done = sum(1 for s in calendar if s["status"] == "done")
    planned = sum(1 for s in calendar if s["status"] == "planned")

    cluster_dist = {}
    for s in calendar:
        c = s.get("cluster", "unknown")
        cluster_dist[c] = cluster_dist.get(c, 0) + 1

    channel_dist = {}
    for s in calendar:
        ch = s.get("channel", "unknown")
        channel_dist[ch] = channel_dist.get(ch, 0) + 1

    return {
        "total": total,
        "done": done,
        "planned": planned,
        "completion": f"{done/total*100:.0f}%" if total else "0%",
        "clusters": cluster_dist,
        "channels": channel_dist,
    }
