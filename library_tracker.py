"""
Library Tracker — tracks progress toward the 200-video milestone
and manages the content library for long-term scheduling.

Usage:
  python3 library_tracker.py status          # dashboard
  python3 library_tracker.py progress        # milestone tracker
  python3 library_tracker.py schedule-plan   # generate 6-month posting calendar
  python3 library_tracker.py audit           # check library health
"""
import argparse
import json
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import config

LIBRARY_ROOT = Path(__file__).parent / config.CONTENT_LIBRARY
DRAFTS = LIBRARY_ROOT / "scripts" / "drafts"
APPROVED = LIBRARY_ROOT / "scripts" / "approved"
PRODUCED = LIBRARY_ROOT / "scripts" / "produced"
FINISHED = LIBRARY_ROOT / "finished-videos"
TRACKER_FILE = Path(__file__).parent / "library_stats.json"
SCHEDULE_FILE = Path(__file__).parent / "posting_schedule.json"

TARGET_LIBRARY_SIZE = 200
DAILY_POST_TARGET = 1
CHANNELS = ["tiktok", "instagram_reels", "youtube_shorts", "youtube"]


def count_files(directory: Path, ext: str = ".md") -> int:
    if not directory.exists():
        return 0
    return len(list(directory.glob(f"*{ext}")))


def get_library_stats() -> dict:
    drafts = count_files(DRAFTS)
    approved = count_files(APPROVED)
    produced = count_files(PRODUCED)
    finished_mp4 = count_files(FINISHED, ".mp4")
    finished_md = count_files(PRODUCED)  # scripts that became videos

    total_pipeline = drafts + approved + produced
    total_finished = finished_mp4 or produced  # count produced scripts as proxy

    # Cluster distribution in approved/produced
    cluster_dist = Counter()
    for d in [APPROVED, PRODUCED]:
        if d.exists():
            for f in d.glob("*.md"):
                text = f.read_text()
                for cluster in config.CLUSTER_WEIGHTS.keys():
                    if cluster in text.lower():
                        cluster_dist[cluster] += 1
                        break

    # Calculate velocity
    stats_history = load_tracker_history()
    velocity = calculate_velocity(stats_history)

    stats = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "date": time.strftime("%Y-%m-%d"),
        "drafts": drafts,
        "approved": approved,
        "produced": produced,
        "finished_videos": finished_mp4,
        "total_scripts": total_pipeline,
        "total_finished": total_finished,
        "target": TARGET_LIBRARY_SIZE,
        "progress_pct": min(100, round(total_pipeline / TARGET_LIBRARY_SIZE * 100, 1)),
        "remaining": max(0, TARGET_LIBRARY_SIZE - total_pipeline),
        "cluster_distribution": dict(cluster_dist),
        "velocity_per_day": velocity,
        "est_days_to_target": round((TARGET_LIBRARY_SIZE - total_pipeline) / velocity) if velocity > 0 else None,
    }

    save_tracker_snapshot(stats)
    return stats


def load_tracker_history() -> list[dict]:
    if TRACKER_FILE.exists():
        return json.loads(TRACKER_FILE.read_text())
    return []


def save_tracker_snapshot(stats: dict):
    history = load_tracker_history()

    # Only keep one entry per day
    today = stats["date"]
    history = [h for h in history if h.get("date") != today]
    history.append(stats)

    # Keep last 90 days
    history = history[-90:]
    TRACKER_FILE.write_text(json.dumps(history, indent=2))


def calculate_velocity(history: list[dict]) -> float:
    """Scripts produced per day over last 7 days."""
    if len(history) < 2:
        return 10.0  # assume 10/day as default

    recent = history[-7:]
    if len(recent) < 2:
        return 10.0

    first = recent[0].get("total_scripts", 0)
    last = recent[-1].get("total_scripts", 0)
    days = max(1, len(recent) - 1)

    return max(0.1, round((last - first) / days, 1))


def generate_posting_schedule(start_date: str = None, months: int = 6) -> list[dict]:
    """
    Generate a posting schedule that drains the library over N months.
    1 video per day, rotating across channels.
    """
    if start_date:
        start = datetime.strptime(start_date, "%Y-%m-%d")
    else:
        start = datetime.now() + timedelta(days=1)

    total_days = months * 30
    schedule = []

    # Collect all produced/approved scripts
    available_scripts = []
    for d in [PRODUCED, APPROVED]:
        if d.exists():
            available_scripts.extend(sorted(d.glob("*.md")))

    channel_rotation = CHANNELS * (total_days // len(CHANNELS) + 1)

    for day_offset in range(total_days):
        date = start + timedelta(days=day_offset)
        date_str = date.strftime("%Y-%m-%d")
        day_name = date.strftime("%A")
        channel = channel_rotation[day_offset]

        # Posting time varies by channel
        posting_times = {
            "tiktok": "17:00",
            "instagram_reels": "12:00",
            "youtube_shorts": "14:00",
            "youtube": "15:00",
        }

        script_file = None
        if day_offset < len(available_scripts):
            script_file = str(available_scripts[day_offset].name)

        schedule.append({
            "date": date_str,
            "day": day_name,
            "channel": channel,
            "time": posting_times.get(channel, "12:00"),
            "script": script_file,
            "status": "scheduled" if script_file else "needs_content",
        })

    SCHEDULE_FILE.write_text(json.dumps(schedule, indent=2))
    return schedule


def audit_library() -> dict:
    """Check library health — cluster balance, gaps, staleness."""
    stats = get_library_stats()
    issues = []
    recommendations = []

    # Check cluster balance
    dist = stats.get("cluster_distribution", {})
    total = sum(dist.values()) or 1

    for cluster in config.CLUSTER_WEIGHTS.keys():
        count = dist.get(cluster, 0)
        pct = count / total * 100
        expected_pct = config.CLUSTER_WEIGHTS[cluster]

        if pct < expected_pct * 0.5:
            issues.append(f"⚠️ {cluster} is underrepresented ({pct:.0f}% vs target {expected_pct}%)")
            recommendations.append(f"Generate more {cluster} content — run: python3 producer.py run --prompt {_cluster_to_prompt(cluster)} --count 10")

    # Check pipeline flow
    if stats["drafts"] > 50:
        issues.append(f"⚠️ {stats['drafts']} drafts piling up — approve or discard")
    if stats["approved"] > 30 and stats["produced"] < 10:
        issues.append(f"⚠️ {stats['approved']} approved but only {stats['produced']} produced — record voiceovers and edit")

    # Check progress
    if stats["progress_pct"] < 25 and stats.get("est_days_to_target", 999) > 30:
        recommendations.append("Increase daily production to 15-20 scripts to hit 200 faster")

    return {
        "stats": stats,
        "issues": issues,
        "recommendations": recommendations,
        "health": "🟢 Good" if not issues else "🟡 Needs attention" if len(issues) < 3 else "🔴 Action required",
    }


def _cluster_to_prompt(cluster: str) -> str:
    mapping = {
        "beef_drama": "beef_breakdowns",
        "music_history": "album_anniversary",
        "artist_deep_dives": "wild_facts",
        "industry_tea": "industry_story",
        "cultural_moments": "album_anniversary",
    }
    return mapping.get(cluster, "wild_facts")


# --- CLI ---

def cmd_status(args):
    stats = get_library_stats()
    bar_filled = int(stats["progress_pct"] / 5)
    bar = "█" * bar_filled + "░" * (20 - bar_filled)

    print(f"\n📚 ContentBro Library Dashboard")
    print(f"{'='*50}")
    print(f"  Progress: [{bar}] {stats['progress_pct']}%")
    print(f"  Target: {stats['total_scripts']}/{stats['target']} scripts")
    print(f"  Remaining: {stats['remaining']}")
    print(f"")
    print(f"  Pipeline:")
    print(f"    📝 Drafts:    {stats['drafts']}")
    print(f"    ✅ Approved:  {stats['approved']}")
    print(f"    🎬 Produced:  {stats['produced']}")
    print(f"    📹 Finished:  {stats['finished_videos']} videos")
    print(f"")
    print(f"  Velocity: {stats['velocity_per_day']} scripts/day")
    if stats.get("est_days_to_target"):
        print(f"  Est. days to 200: {stats['est_days_to_target']}")
    print(f"")
    if stats["cluster_distribution"]:
        print(f"  Clusters:")
        for c, n in sorted(stats["cluster_distribution"].items(), key=lambda x: -x[1]):
            print(f"    {c}: {n}")


def cmd_progress(args):
    stats = get_library_stats()
    milestones = [10, 25, 50, 100, 150, 200]
    total = stats["total_scripts"]

    print(f"\n🏆 Milestone Tracker\n")
    for m in milestones:
        if total >= m:
            print(f"  ✅ {m} scripts")
        else:
            print(f"  ⬜ {m} scripts ({m - total} to go)")

    if total >= 200:
        print(f"\n🎉 LIBRARY COMPLETE! Ready to schedule and walk away.")
        print(f"   At 1 post/day, you have {total} days (~{total//30} months) of content.")
    else:
        print(f"\n📊 Current: {total} | Velocity: {stats['velocity_per_day']}/day")


def cmd_schedule(args):
    schedule = generate_posting_schedule(
        start_date=args.start,
        months=args.months,
    )

    scheduled = sum(1 for s in schedule if s["status"] == "scheduled")
    needs = sum(1 for s in schedule if s["status"] == "needs_content")

    print(f"\n📅 Posting Schedule Generated")
    print(f"  Total days: {len(schedule)}")
    print(f"  With content: {scheduled}")
    print(f"  Needs content: {needs}")
    print(f"  Channels: {', '.join(set(s['channel'] for s in schedule[:28]))}")
    print(f"\n  First 14 days:")

    for s in schedule[:14]:
        icon = "📹" if s["status"] == "scheduled" else "⬜"
        script = s.get("script", "—")[:40] if s.get("script") else "—"
        print(f"    {icon} {s['date']} {s['day'][:3]} | {s['channel']:18s} {s['time']} | {script}")

    print(f"\n  Saved to: {SCHEDULE_FILE}")


def cmd_audit(args):
    result = audit_library()

    print(f"\n🔍 Library Audit — {result['health']}")
    print(f"{'='*50}")

    if result["issues"]:
        print(f"\n  Issues:")
        for i in result["issues"]:
            print(f"    {i}")

    if result["recommendations"]:
        print(f"\n  Recommendations:")
        for r in result["recommendations"]:
            print(f"    💡 {r}")

    if not result["issues"] and not result["recommendations"]:
        print(f"\n  Everything looks good! Keep producing.")


def main():
    parser = argparse.ArgumentParser(description="ContentBro Library Tracker")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("status", help="Library dashboard")
    sub.add_parser("progress", help="Milestone tracker")

    sched = sub.add_parser("schedule-plan", help="Generate posting schedule")
    sched.add_argument("--start", type=str, default=None)
    sched.add_argument("--months", type=int, default=6)

    sub.add_parser("audit", help="Library health check")

    args = parser.parse_args()

    commands = {
        "status": cmd_status,
        "progress": cmd_progress,
        "schedule-plan": cmd_schedule,
        "audit": cmd_audit,
    }

    if args.command in commands:
        commands[args.command](args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
