"""
ContentBro — main entry point.

CLI interface for generating scripts, managing the content calendar,
and running the full pipeline.

Usage:
  python contentbro.py generate [--format short|medium|long] [--count 5]
  python contentbro.py plan [--week 2026-03-02]
  python contentbro.py today
  python contentbro.py stats
"""
import argparse
import json
import sys

from scriptwriter import load_clusters, pick_topic, build_prompt, save_script, generate_batch_prompts
from scheduler import generate_weekly_plan, load_calendar, save_calendar, get_todays_slots, get_stats
import config


def cmd_generate(args):
    """Generate script prompts (to be fed to Claude)."""
    batch = generate_batch_prompts(count=args.count, fmt=args.format)

    print(f"\n📝 Generated {len(batch)} script prompts ({args.format} format):\n")
    for i, item in enumerate(batch, 1):
        print(f"{'='*60}")
        print(f"#{i} | {item['cluster'].replace('_',' ').title()} → {item['topic']}")
        print(f"{'='*60}")
        print(item["prompt"])
        print()

    # Save prompts for reference
    from pathlib import Path
    import time
    out = Path(config.SCRIPTS_DIR) / f"batch_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(batch, indent=2))
    print(f"💾 Saved batch to {out}")


def cmd_plan(args):
    """Generate weekly content plan."""
    plan = generate_weekly_plan(args.week)
    save_calendar(plan)

    print(f"\n📅 Content plan: {len(plan)} slots across 7 days\n")
    current_date = ""
    for slot in plan:
        if slot["date"] != current_date:
            current_date = slot["date"]
            print(f"\n📆 {slot['day']} {slot['date']}")
            print("-" * 50)
        print(f"  {slot['time']} | {slot['channel']:18s} | {slot['cluster']:20s} | {slot['topic'][:40]}")

    stats = get_stats(plan)
    print(f"\n📊 {stats['total']} total posts | Clusters: {json.dumps(stats['clusters'])}")


def cmd_today(args):
    """Show today's content slots."""
    calendar = load_calendar()
    slots = get_todays_slots(calendar)

    if not slots:
        print("✅ No content slots for today (or calendar not generated yet)")
        return

    print(f"\n📋 Today's content ({len(slots)} slots):\n")
    for i, slot in enumerate(slots):
        print(f"  {i+1}. {slot['time']} | {slot['channel']} | {slot['topic']}")


def cmd_stats(args):
    """Show content calendar stats."""
    calendar = load_calendar()
    if not calendar:
        print("No calendar found. Run: python contentbro.py plan")
        return

    stats = get_stats(calendar)
    print(f"\n📊 Content Calendar Stats")
    print(f"  Total: {stats['total']} | Done: {stats['done']} | Planned: {stats['planned']} | {stats['completion']}")
    print(f"\n  Clusters: {json.dumps(stats['clusters'], indent=4)}")
    print(f"\n  Channels: {json.dumps(stats['channels'], indent=4)}")


def main():
    parser = argparse.ArgumentParser(description="ContentBro — R&B/Hip-Hop Content Engine")
    sub = parser.add_subparsers(dest="command")

    gen = sub.add_parser("generate", help="Generate script prompts")
    gen.add_argument("--format", "-f", choices=["short", "medium", "long"], default="short")
    gen.add_argument("--count", "-c", type=int, default=5)

    plan = sub.add_parser("plan", help="Generate weekly content plan")
    plan.add_argument("--week", "-w", type=str, default=None, help="Start date YYYY-MM-DD")

    sub.add_parser("today", help="Show today's content slots")
    sub.add_parser("stats", help="Show calendar stats")

    args = parser.parse_args()

    if args.command == "generate":
        cmd_generate(args)
    elif args.command == "plan":
        cmd_plan(args)
    elif args.command == "today":
        cmd_today(args)
    elif args.command == "stats":
        cmd_stats(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
