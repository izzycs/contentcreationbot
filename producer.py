"""
Producer — automated script production engine.

Reads prompt templates, fills them with topics from clusters,
and generates scripts in batch. Designed to be called by OpenClaw
as a sub-agent or directly via CLI.

Usage:
  python3 producer.py run --prompt beef_breakdowns --count 10
  python3 producer.py run --prompt batch_generation --theme "moments Gen Z doesn't know about"
  python3 producer.py run --prompt album_anniversary --count 5
  python3 producer.py queue          # show pending work
  python3 producer.py history        # show generated scripts
"""
import argparse
import json
import random
import time
from pathlib import Path

from scriptwriter import load_clusters, pick_topic, pick_template
import config

PROMPTS_DIR = Path(__file__).parent / "prompts"
SCRIPTS_DIR = Path(__file__).parent / config.SCRIPTS_DIR
QUEUE_FILE = Path(__file__).parent / "production_queue.json"


# Map prompt sets to cluster affinities
PROMPT_CLUSTER_MAP = {
    "beef_breakdowns": ["beef_drama"],
    "album_anniversary": ["music_history"],
    "wild_facts": ["artist_deep_dives", "music_history", "beef_drama"],
    "industry_story": ["industry_tea"],
    "batch_generation": None,  # uses all clusters
}


def load_prompt_template(prompt_name: str) -> str:
    """Load a prompt template file."""
    path = PROMPTS_DIR / f"{prompt_name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt template not found: {path}")
    return path.read_text()


def get_topics_for_prompt(prompt_name: str, count: int) -> list[dict]:
    """Pull topics from the right clusters for this prompt type."""
    clusters = load_clusters()
    target_clusters = PROMPT_CLUSTER_MAP.get(prompt_name)

    topics = []
    seen = set()

    for _ in range(count * 5):  # oversample
        if len(topics) >= count:
            break

        if target_clusters:
            cluster_name = random.choice(target_clusters)
            if cluster_name not in clusters:
                continue
            content = clusters[cluster_name]
        else:
            cluster_name, _ = pick_topic(clusters)
            content = clusters.get(cluster_name, "")

        subtopics = [
            line.strip().lstrip("- ").strip()
            for line in content.split("\n")
            if line.strip().startswith("- ") and len(line.strip()) > 5
        ]

        if not subtopics:
            continue

        topic = random.choice(subtopics)
        if topic not in seen:
            seen.add(topic)
            topics.append({
                "cluster": cluster_name,
                "topic": topic,
                "template": pick_template(cluster_name),
            })

    return topics


def fill_prompt(template_text: str, topic: str, theme: str = None) -> str:
    """Replace [INSERT] placeholders with actual topic."""
    filled = template_text.replace("[INSERT]", topic)
    filled = filled.replace("[BEEF TOPIC]", topic)
    filled = filled.replace("[ARTIST/TOPIC]", topic)
    if theme:
        filled = filled.replace("[INSERT]", theme)
    return filled


def generate_production_batch(prompt_name: str, count: int = 10, theme: str = None) -> list[dict]:
    """
    Generate a batch of filled prompts ready to send to Claude.
    Returns list of dicts with all info needed for script production.
    """
    template_text = load_prompt_template(prompt_name)

    if prompt_name == "batch_generation" and theme:
        # Batch generation uses a theme, not individual topics
        filled = fill_prompt(template_text, theme)
        return [{
            "prompt_set": prompt_name,
            "theme": theme,
            "filled_prompt": filled,
            "template": "template_a_fast_facts",
            "batch_mode": True,
            "count": count,
        }]

    topics = get_topics_for_prompt(prompt_name, count)
    batch = []

    for item in topics:
        filled = fill_prompt(template_text, item["topic"])
        batch.append({
            "prompt_set": prompt_name,
            "cluster": item["cluster"],
            "topic": item["topic"],
            "template": item["template"],
            "filled_prompt": filled,
            "batch_mode": False,
        })

    return batch


def save_production_queue(batch: list[dict]):
    """Save batch to production queue for processing."""
    queue = []
    if QUEUE_FILE.exists():
        queue = json.loads(QUEUE_FILE.read_text())

    for item in batch:
        item["queued_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        item["status"] = "pending"
        queue.append(item)

    QUEUE_FILE.write_text(json.dumps(queue, indent=2))
    return len(queue)


def get_queue() -> list[dict]:
    if QUEUE_FILE.exists():
        return json.loads(QUEUE_FILE.read_text())
    return []


def get_pending() -> list[dict]:
    return [q for q in get_queue() if q.get("status") == "pending"]


def mark_complete(index: int, script_path: str):
    queue = get_queue()
    if 0 <= index < len(queue):
        queue[index]["status"] = "done"
        queue[index]["script_path"] = script_path
        queue[index]["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        QUEUE_FILE.write_text(json.dumps(queue, indent=2))


def save_script(script_text: str, metadata: dict) -> str:
    """Save a completed script to the scripts directory."""
    SCRIPTS_DIR.mkdir(exist_ok=True)

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    prompt_set = metadata.get("prompt_set", "unknown")
    topic = metadata.get("topic", metadata.get("theme", "batch"))
    safe_topic = "".join(c if c.isalnum() or c in " -_" else "" for c in topic)[:40].strip().replace(" ", "_")

    filename = f"{timestamp}_{prompt_set}_{safe_topic}.md"
    filepath = SCRIPTS_DIR / filename

    header = (
        f"# {metadata.get('topic', metadata.get('theme', 'Batch'))}\n\n"
        f"- **Prompt set:** {prompt_set}\n"
        f"- **Cluster:** {metadata.get('cluster', 'mixed')}\n"
        f"- **Template:** {metadata.get('template', 'N/A')}\n"
        f"- **Generated:** {time.strftime('%Y-%m-%d %H:%M')}\n\n"
        f"---\n\n"
    )

    filepath.write_text(header + script_text)
    return str(filepath)


# --- CLI ---

def cmd_run(args):
    batch = generate_production_batch(
        prompt_name=args.prompt,
        count=args.count,
        theme=args.theme,
    )

    total = save_production_queue(batch)

    print(f"\n🎬 Generated {len(batch)} prompts ({args.prompt})")
    print(f"📋 Total queue: {total} items\n")

    for i, item in enumerate(batch, 1):
        if item.get("batch_mode"):
            print(f"  #{i} [BATCH] Theme: {item.get('theme', 'N/A')}")
        else:
            print(f"  #{i} {item['cluster']} → {item['topic'][:50]}")
            print(f"      Template: {item['template']}")

    print(f"\n📝 Prompts queued. Feed them to Claude to generate scripts.")
    print(f"   Or run as OpenClaw sub-agent for automated generation.")


def cmd_queue(args):
    queue = get_queue()
    pending = [q for q in queue if q.get("status") == "pending"]
    done = [q for q in queue if q.get("status") == "done"]

    print(f"\n📋 Production Queue: {len(pending)} pending, {len(done)} done\n")
    for i, item in enumerate(queue):
        status = "✅" if item["status"] == "done" else "⏳"
        topic = item.get("topic", item.get("theme", "batch"))[:50]
        print(f"  {status} [{i}] {item['prompt_set']} → {topic}")


def cmd_history(args):
    scripts = sorted(SCRIPTS_DIR.glob("*.md")) if SCRIPTS_DIR.exists() else []
    print(f"\n📂 Generated scripts: {len(scripts)}\n")
    for s in scripts[-20:]:
        print(f"  {s.name}")


def main():
    parser = argparse.ArgumentParser(description="ContentBro Producer")
    sub = parser.add_subparsers(dest="command")

    run_p = sub.add_parser("run", help="Generate prompts and queue them")
    run_p.add_argument("--prompt", "-p", required=True,
                       choices=["beef_breakdowns", "album_anniversary", "wild_facts",
                                "industry_story", "batch_generation"])
    run_p.add_argument("--count", "-c", type=int, default=10)
    run_p.add_argument("--theme", "-t", type=str, default=None)

    sub.add_parser("queue", help="Show production queue")
    sub.add_parser("history", help="Show generated scripts")

    args = parser.parse_args()

    if args.command == "run":
        cmd_run(args)
    elif args.command == "queue":
        cmd_queue(args)
    elif args.command == "history":
        cmd_history(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
