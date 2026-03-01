"""
ScriptWriter — generates video scripts from topic clusters.

Reads cluster files, picks a topic, and generates a script
in the right format (short/medium/long) with proper hooks,
pacing, and call-to-action.
"""
import os
import random
import time
from pathlib import Path

import config


def load_clusters() -> dict[str, str]:
    """Load all cluster markdown files."""
    clusters = {}
    cluster_dir = Path(__file__).parent / config.CLUSTERS_DIR
    for f in cluster_dir.glob("*.md"):
        clusters[f.stem] = f.read_text()
    return clusters


def pick_topic(clusters: dict[str, str]) -> tuple[str, str]:
    """Weighted random cluster + random subtopic from it."""
    # Build weighted list
    weighted = []
    for name, weight in config.CLUSTER_WEIGHTS.items():
        if name in clusters:
            weighted.extend([name] * weight)

    cluster_name = random.choice(weighted)
    cluster_content = clusters[cluster_name]

    # Parse subtopics (lines starting with -)
    subtopics = [
        line.strip().lstrip("- ").strip()
        for line in cluster_content.split("\n")
        if line.strip().startswith("- ") and len(line.strip()) > 5
    ]

    topic = random.choice(subtopics) if subtopics else "freestyle topic"
    return cluster_name, topic


def pick_template(cluster_name: str) -> str:
    """Pick the best CapCut template for this cluster."""
    templates = config.CLUSTER_TEMPLATES.get(cluster_name, ["template_a_fast_facts"])
    return templates[0]  # primary template; can randomize later


def build_prompt(topic: str, cluster_name: str, fmt: str) -> str:
    """Build the script generation prompt."""
    format_cfg = config.FORMATS[fmt]
    cluster_display = cluster_name.replace("_", " ").title()
    template = pick_template(cluster_name)
    template_display = template.replace("_", " ").replace("template ", "Template ").title()

    return f"""{config.VOICE}

CAPCUT TEMPLATE: {template_display}
(See templates/{template}.md for visual specs)

TASK: Write a {format_cfg['name']} script about: "{topic}"

Category: {cluster_display}
Target duration: {format_cfg['duration_sec']} seconds
Target word count: ~{format_cfg['word_count']} words
Hook style: {format_cfg['hook_style']}

STRUCTURE:
1. HOOK (first 3 seconds) — {format_cfg['hook_style']}. This line alone determines if someone keeps watching.
2. CONTEXT — Set the scene. Who, when, why it matters.
3. ESCALATION — The story builds. "But here's where it gets crazy..."
4. CLIMAX — The payoff. The wildest part of the story.
5. CTA — End with a hot take, question, or cliffhanger that drives comments.

RULES:
- Write it as a voiceover script (spoken word, not written essay)
- Include [VISUAL CUE] notes in brackets for the editor
- Use short punchy sentences. No long paragraphs.
- Quote actual lyrics or statements when relevant
- Include timestamps for pacing: [0:00], [0:15], etc.
- The hook must work even without visuals (audio-first)
- Do NOT start with "Hey guys" or "In this video" or "What's up"

OUTPUT FORMAT:
---
TITLE: (catchy, clickbait-worthy title)
HOOK_TEXT: (the on-screen text overlay for the first 3 sec)
HASHTAGS: (5-8 relevant hashtags)
---
[script body with timestamps and visual cues]
"""


def save_script(script: str, topic: str, cluster: str, fmt: str) -> str:
    """Save generated script to file."""
    scripts_dir = Path(__file__).parent / config.SCRIPTS_DIR
    scripts_dir.mkdir(exist_ok=True)

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    safe_topic = "".join(c if c.isalnum() or c in " -_" else "" for c in topic)[:50].strip().replace(" ", "_")
    filename = f"{timestamp}_{fmt}_{safe_topic}.md"

    filepath = scripts_dir / filename
    header = f"# {topic}\n\nCluster: {cluster} | Format: {fmt} | Generated: {time.strftime('%Y-%m-%d %H:%M')}\n\n"
    filepath.write_text(header + script)

    return str(filepath)


def generate_batch_prompts(count: int = 5, fmt: str = "short") -> list[dict]:
    """Generate multiple topic/prompt pairs for batch content creation."""
    clusters = load_clusters()
    batch = []
    seen_topics = set()

    for _ in range(count * 3):  # oversample to avoid dupes
        if len(batch) >= count:
            break
        cluster_name, topic = pick_topic(clusters)
        if topic not in seen_topics:
            seen_topics.add(topic)
            batch.append({
                "cluster": cluster_name,
                "topic": topic,
                "format": fmt,
                "template": pick_template(cluster_name),
                "prompt": build_prompt(topic, cluster_name, fmt),
            })

    return batch
