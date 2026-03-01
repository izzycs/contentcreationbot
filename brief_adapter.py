"""
Brief Adapter — reads Content Rewards briefs and adjusts the pipeline.

When a new brief comes in, this:
1. Parses the brief requirements
2. Maps to the best-fit clusters and prompt sets
3. Generates a custom prompt variant that matches the brief
4. Queues adapted scripts for production

Usage:
  python3 brief_adapter.py load briefs/2026-03-15_brand-name.md
  python3 brief_adapter.py list
  python3 brief_adapter.py produce --brief brand-name --count 5
"""
import argparse
import json
import re
import time
from pathlib import Path

import config
from producer import save_production_queue, QUEUE_FILE
from scriptwriter import load_clusters

BRIEFS_DIR = Path(__file__).parent / "briefs"
ACTIVE_BRIEFS_FILE = Path(__file__).parent / "active_briefs.json"


def parse_brief(filepath: str) -> dict:
    """Parse a brief markdown file into structured data."""
    text = Path(filepath).read_text()

    brief = {
        "file": filepath,
        "raw": text,
        "brand": _extract(text, r"\*\*Brand:\*\*\s*(.+)"),
        "platform": _extract(text, r"\*\*Platform:\*\*\s*(.+)"),
        "category": _extract(text, r"\*\*Category:\*\*\s*(.+)"),
        "deadline": _extract(text, r"\*\*Deadline:\*\*\s*(.+)"),
        "pay": _extract(text, r"\*\*Pay:\*\*\s*(.+)"),
        "duration": _extract(text, r"Duration:\s*(.+)"),
        "hashtags": _extract(text, r"Hashtags required:\s*(.+)"),
        "must_include": _extract(text, r"Must include:\s*(.+)"),
        "must_avoid": _extract(text, r"Must avoid:\s*(.+)"),
        "topic_constraints": _extract(text, r"Topic(?:\s+constraints)?:\s*(.+)"),
        "loaded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }

    # Auto-detect best clusters
    brief["suggested_clusters"] = _match_clusters(text)

    return brief


def _extract(text: str, pattern: str) -> str:
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def _match_clusters(brief_text: str) -> list[str]:
    """Score clusters against brief content."""
    text_lower = brief_text.lower()
    scores = {
        "beef_drama": 0,
        "music_history": 0,
        "artist_deep_dives": 0,
        "industry_tea": 0,
        "cultural_moments": 0,
    }

    keywords = {
        "beef_drama": ["beef", "feud", "diss", "drama", "controversy", "vs"],
        "music_history": ["album", "classic", "throwback", "history", "sample", "nostalgia", "anniversary", "song", "music"],
        "artist_deep_dives": ["artist", "career", "before famous", "underrated", "deep dive", "biography"],
        "industry_tea": ["industry", "label", "contract", "deal", "business", "money", "signed"],
        "cultural_moments": ["awards", "grammy", "bet", "concert", "tour", "performance", "moment", "cultural", "video"],
    }

    for cluster, kws in keywords.items():
        for kw in kws:
            if kw in text_lower:
                scores[cluster] += 1

    # Return clusters with score > 0, sorted by score
    matched = sorted(
        [(c, s) for c, s in scores.items() if s > 0],
        key=lambda x: x[1], reverse=True,
    )
    return [c for c, _ in matched] or ["music_history"]  # default fallback


def build_brief_prompt(brief: dict, base_prompt: str) -> str:
    """Adapt a base prompt template to match a brief's requirements."""
    additions = []

    if brief.get("brand"):
        additions.append(f"This content is for a brand campaign: {brief['brand']}")
    if brief.get("must_include"):
        additions.append(f"MUST INCLUDE: {brief['must_include']}")
    if brief.get("must_avoid"):
        additions.append(f"MUST AVOID: {brief['must_avoid']}")
    if brief.get("hashtags"):
        additions.append(f"Required hashtags: {brief['hashtags']}")
    if brief.get("topic_constraints"):
        additions.append(f"Topic focus: {brief['topic_constraints']}")

    brief_block = "\n".join(f"- {a}" for a in additions)

    adapted = base_prompt + f"""

--- BRIEF REQUIREMENTS ---
{brief_block}

Adjust your script to naturally fit these requirements.
Do NOT make it feel like an ad. Keep the same conversational tone.
The brand mention should feel organic, not forced.
"""
    return adapted


def generate_brief_batch(brief: dict, count: int = 5) -> list[dict]:
    """Generate production queue items adapted for a brief."""
    from scriptwriter import pick_topic
    import random

    clusters = load_clusters()
    target_clusters = brief.get("suggested_clusters", list(clusters.keys()))

    # Load a base prompt template
    prompts_dir = Path(__file__).parent / "prompts"
    base_prompts = {
        "beef_breakdowns": (prompts_dir / "beef_breakdowns.md").read_text(),
        "album_anniversary": (prompts_dir / "album_anniversary.md").read_text(),
        "wild_facts": (prompts_dir / "wild_facts.md").read_text(),
        "industry_story": (prompts_dir / "industry_story.md").read_text(),
    }

    # Pick the best prompt type for this brief
    cluster_to_prompt = {
        "beef_drama": "beef_breakdowns",
        "music_history": "album_anniversary",
        "artist_deep_dives": "wild_facts",
        "industry_tea": "industry_story",
        "cultural_moments": "album_anniversary",
    }

    batch = []
    seen = set()

    for _ in range(count * 5):
        if len(batch) >= count:
            break

        cluster_name = random.choice(target_clusters)
        if cluster_name not in clusters:
            continue

        content = clusters[cluster_name]
        subtopics = [
            line.strip().lstrip("- ").strip()
            for line in content.split("\n")
            if line.strip().startswith("- ") and len(line.strip()) > 5
        ]

        if not subtopics:
            continue

        topic = random.choice(subtopics)
        if topic in seen:
            continue
        seen.add(topic)

        prompt_type = cluster_to_prompt.get(cluster_name, "wild_facts")
        base = base_prompts.get(prompt_type, "")
        filled = base.replace("[INSERT]", topic)
        filled = filled.replace("[BEEF TOPIC]", topic)
        filled = filled.replace("[ARTIST/TOPIC]", topic)
        adapted = build_brief_prompt(brief, filled)

        batch.append({
            "prompt_set": f"brief_{brief.get('brand', 'unknown').lower().replace(' ', '_')}",
            "cluster": cluster_name,
            "topic": topic,
            "template": "template_a_fast_facts",
            "filled_prompt": adapted,
            "batch_mode": False,
            "brief_brand": brief.get("brand", ""),
            "brief_file": brief.get("file", ""),
        })

    return batch


def save_active_brief(brief: dict):
    active = []
    if ACTIVE_BRIEFS_FILE.exists():
        active = json.loads(ACTIVE_BRIEFS_FILE.read_text())
    active.append(brief)
    ACTIVE_BRIEFS_FILE.write_text(json.dumps(active, indent=2))


# --- CLI ---

def cmd_load(args):
    brief = parse_brief(args.file)
    save_active_brief(brief)

    print(f"\n📋 Brief loaded: {brief.get('brand', 'Unknown')}")
    print(f"  Category: {brief.get('category', 'N/A')}")
    print(f"  Pay: {brief.get('pay', 'N/A')}")
    print(f"  Deadline: {brief.get('deadline', 'N/A')}")
    print(f"  Suggested clusters: {', '.join(brief['suggested_clusters'])}")
    print(f"  Must include: {brief.get('must_include', 'N/A')}")
    print(f"  Must avoid: {brief.get('must_avoid', 'N/A')}")


def cmd_list(args):
    if not ACTIVE_BRIEFS_FILE.exists():
        print("No active briefs.")
        return
    active = json.loads(ACTIVE_BRIEFS_FILE.read_text())
    print(f"\n📋 Active briefs: {len(active)}\n")
    for b in active:
        print(f"  • {b.get('brand', '?')} | {b.get('category', '?')} | Pay: {b.get('pay', '?')} | Deadline: {b.get('deadline', '?')}")


def cmd_produce(args):
    if not ACTIVE_BRIEFS_FILE.exists():
        print("No active briefs. Load one first.")
        return

    active = json.loads(ACTIVE_BRIEFS_FILE.read_text())
    brief = None
    for b in active:
        if args.brief.lower() in b.get("brand", "").lower():
            brief = b
            break

    if not brief:
        print(f"Brief '{args.brief}' not found. Active: {[b.get('brand') for b in active]}")
        return

    batch = generate_brief_batch(brief, count=args.count)
    total = save_production_queue(batch)

    print(f"\n🎯 Generated {len(batch)} brief-adapted prompts for {brief.get('brand')}")
    print(f"📋 Total queue: {total}")
    for item in batch:
        print(f"  • {item['cluster']} → {item['topic'][:50]}")


def main():
    parser = argparse.ArgumentParser(description="ContentBro Brief Adapter")
    sub = parser.add_subparsers(dest="command")

    load_p = sub.add_parser("load", help="Load a brief")
    load_p.add_argument("file", type=str)

    sub.add_parser("list", help="List active briefs")

    prod_p = sub.add_parser("produce", help="Produce scripts for a brief")
    prod_p.add_argument("--brief", "-b", required=True)
    prod_p.add_argument("--count", "-c", type=int, default=5)

    args = parser.parse_args()

    if args.command == "load":
        cmd_load(args)
    elif args.command == "list":
        cmd_list(args)
    elif args.command == "produce":
        cmd_produce(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
