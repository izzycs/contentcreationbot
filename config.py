"""
ContentBro configuration.
"""

# Content formats and their target lengths
FORMATS = {
    "short": {
        "name": "Short-form (TikTok/Reels/Shorts)",
        "duration_sec": 60,
        "word_count": 150,
        "hook_style": "provocative question or hot take",
    },
    "medium": {
        "name": "Medium-form (YouTube Shorts / IG Reel)",
        "duration_sec": 90,
        "word_count": 225,
        "hook_style": "story opener with tension",
    },
    "long": {
        "name": "Long-form (YouTube)",
        "duration_sec": 480,
        "word_count": 1200,
        "hook_style": "cinematic intro with stakes",
    },
}

# Cluster weights (higher = more frequent selection)
CLUSTER_WEIGHTS = {
    "beef_drama": 30,
    "music_history": 25,
    "artist_deep_dives": 20,
    "industry_tea": 15,
    "cultural_moments": 10,
}

# Publishing channels
CHANNELS = {
    "tiktok": {"format": "short", "posting_times": ["12:00", "17:00", "21:00"]},
    "instagram_reels": {"format": "short", "posting_times": ["11:00", "18:00"]},
    "youtube_shorts": {"format": "medium", "posting_times": ["14:00", "20:00"]},
    "youtube": {"format": "long", "posting_times": ["15:00"]},
}

# Script style guidance
VOICE = """
You are a hip-hop culture commentator. Your tone is:
- Conversational, like you're telling a friend a crazy story
- Knowledgeable but never pretentious — you're a fan first
- Use slang naturally but don't force it
- Build tension and payoffs — every script needs a "wait, it gets crazier" moment
- End with something that makes people comment (hot take, question, cliffhanger)
- Reference specific details (dates, song names, bar quotes) for credibility
- Never say "In this video" or "Hey guys" — just start with the hook
"""

# Template mapping — which clusters favor which CapCut template
CLUSTER_TEMPLATES = {
    "beef_drama": ["template_c_debate_opinion", "template_a_fast_facts"],
    "music_history": ["template_b_story_timeline", "template_a_fast_facts"],
    "artist_deep_dives": ["template_b_story_timeline"],
    "industry_tea": ["template_a_fast_facts", "template_c_debate_opinion"],
    "cultural_moments": ["template_a_fast_facts", "template_b_story_timeline"],
}

# Output directories
SCRIPTS_DIR = "scripts"
OUTPUT_DIR = "output"
CLUSTERS_DIR = "clusters"
TEMPLATES_DIR = "templates"
CONTENT_LIBRARY = "content-library"
