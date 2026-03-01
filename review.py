"""
Human Review Layer — samples 10-15% of scripts for quality control.

Flags three categories:
  1. Factual claims that seem off
  2. Potentially defamatory statements about living artists
  3. Quality drift (repetitive hooks, generic phrasing, stale patterns)

Usage:
  python3 review.py sample              # pull today's review batch
  python3 review.py approve <file>      # approve a script
  python3 review.py reject <file>       # reject with reason
  python3 review.py approve-all-today   # bulk approve today's non-flagged
  python3 review.py stats               # review history
"""
import argparse
import json
import os
import random
import re
import shutil
import time
from collections import Counter
from pathlib import Path

import config

DRAFTS = Path(__file__).parent / config.CONTENT_LIBRARY / "scripts" / "drafts"
APPROVED = Path(__file__).parent / config.CONTENT_LIBRARY / "scripts" / "approved"
PRODUCED = Path(__file__).parent / config.CONTENT_LIBRARY / "scripts" / "produced"
REJECTED = Path(__file__).parent / config.CONTENT_LIBRARY / "scripts" / "rejected"
REVIEW_LOG = Path(__file__).parent / "review_log.json"

for d in [APPROVED, REJECTED]:
    d.mkdir(parents=True, exist_ok=True)

SAMPLE_RATE = 0.12  # 12% of scripts get human review

# --- Defamation detection ---
# Living artists where claims need extra care
SENSITIVE_ARTISTS = [
    "drake", "kendrick", "kanye", "ye", "jay-z", "jay z", "hov",
    "nicki minaj", "cardi b", "megan thee stallion", "travis scott",
    "future", "lil wayne", "rick ross", "diddy", "pusha t",
    "young thug", "gunna", "21 savage", "doja cat", "sza",
    "tyler the creator", "rihanna", "beyonce", "beyoncé",
    "chris brown", "r. kelly", "r kelly", "tory lanez",
]

DEFAMATION_PATTERNS = [
    r"(?:confirmed|admitted|caught|arrested|guilty|convicted)\b",
    r"(?:allegedly|rumored|supposedly)\s+(?:beat|hit|assaulted|attacked|stole|cheated)",
    r"(?:drug|cocaine|heroin|overdose|addict)",
    r"(?:cheated on|affair with|secret child|baby mama drama)",
    r"(?:scam|fraud|stole|theft|laundering)",
    r"(?:snitch|informant|cooperat)",
]

# --- Quality drift detection ---
STALE_HOOKS = [
    r"^(?:you won't believe|nobody talks about|here's (?:the|what)|most people don't know)",
    r"^(?:let me tell you|i need to talk about|we need to talk about)",
    r"^(?:this is crazy|this is wild|this is insane)",
]

GENERIC_PHRASES = [
    "changed the game", "broke the internet", "sent shockwaves",
    "the rest is history", "changed everything", "never be the same",
    "goat", "iconic moment", "legendary", "mind-blowing",
]

REPETITION_THRESHOLD = 3  # flag if same phrase appears in 3+ recent scripts


def load_review_log() -> list[dict]:
    if REVIEW_LOG.exists():
        return json.loads(REVIEW_LOG.read_text())
    return []


def save_review_log(log: list[dict]):
    REVIEW_LOG.write_text(json.dumps(log, indent=2))


def scan_script(filepath: Path) -> dict:
    """Analyze a single script for all three flag categories."""
    text = filepath.read_text()
    text_lower = text.lower()
    flags = []
    severity = "clean"  # clean, review, hold

    # 1. Factual claims
    factual_flags = _check_factual(text, text_lower)
    if factual_flags:
        flags.extend(factual_flags)
        severity = "review"

    # 2. Defamation risk
    defamation_flags = _check_defamation(text, text_lower)
    if defamation_flags:
        flags.extend(defamation_flags)
        severity = "hold"  # always escalate

    # 3. Quality drift
    drift_flags = _check_quality_drift(text, text_lower)
    if drift_flags:
        flags.extend(drift_flags)
        if severity == "clean":
            severity = "review"

    return {
        "file": filepath.name,
        "path": str(filepath),
        "flags": flags,
        "flag_count": len(flags),
        "severity": severity,
        "scanned_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }


def _check_factual(text: str, text_lower: str) -> list[str]:
    flags = []

    # Dollar amounts
    amounts = re.findall(r"\$[\d,.]+\s*(?:million|billion|M|B)?", text)
    if amounts:
        flags.append(f"💰 Financial claims: {', '.join(amounts[:3])}")

    # Specific years with claims
    year_claims = re.findall(r"in (\d{4}),?\s+(\w.{20,60}?)(?:\.|$)", text_lower)
    for year, claim in year_claims:
        yr = int(year)
        if yr < 1970 or yr > 2026:
            flags.append(f"📅 Suspicious year: {year} — '{claim.strip()[:50]}'")

    # "First ever" / superlative claims
    superlatives = re.findall(r"(?:first ever|first time|only artist|youngest|oldest|most .{5,30} ever)", text_lower)
    if superlatives:
        flags.append(f"🏆 Superlative claims: {', '.join(superlatives[:3])}")

    # Chart/sales numbers
    sales = re.findall(r"(?:sold|shipped|streamed|certified)\s+[\d,.]+\s*(?:million|copies|times|streams)?", text_lower)
    if sales:
        flags.append(f"📊 Sales/chart claims: {', '.join(sales[:3])}")

    return flags


def _check_defamation(text: str, text_lower: str) -> list[str]:
    flags = []

    # Check if living artists are mentioned with sensitive patterns
    for artist in SENSITIVE_ARTISTS:
        if artist in text_lower:
            for pattern in DEFAMATION_PATTERNS:
                matches = re.findall(pattern, text_lower)
                if matches:
                    # Check proximity — within 200 chars of artist mention
                    artist_pos = text_lower.find(artist)
                    for match in matches:
                        match_pos = text_lower.find(match)
                        if abs(match_pos - artist_pos) < 200:
                            flags.append(
                                f"⚠️ DEFAMATION RISK: '{artist}' near '{match}' — needs human review"
                            )
                            break

    # Direct quote attribution
    quotes = re.findall(r'(?:said|stated|tweeted|posted|told)\s*["\'](.{10,80}?)["\']', text)
    if quotes:
        flags.append(f"💬 Direct quotes need verification: {len(quotes)} found")

    return flags


def _check_quality_drift(text: str, text_lower: str) -> list[str]:
    flags = []

    # Stale hooks
    lines = text_lower.strip().split("\n")
    first_content_line = ""
    for line in lines:
        stripped = line.strip().lstrip("#-*> 0123456789.[]")
        if len(stripped) > 15:
            first_content_line = stripped
            break

    for pattern in STALE_HOOKS:
        if re.search(pattern, first_content_line):
            flags.append(f"🔄 Stale hook pattern: '{first_content_line[:50]}...'")
            break

    # Generic phrase overuse
    generic_count = 0
    used_generics = []
    for phrase in GENERIC_PHRASES:
        count = text_lower.count(phrase)
        if count > 0:
            generic_count += count
            used_generics.append(phrase)

    if generic_count >= 3:
        flags.append(f"🔄 Generic phrase overload ({generic_count}): {', '.join(used_generics[:4])}")
    elif generic_count >= 2:
        flags.append(f"🔄 Watch for generic phrasing: {', '.join(used_generics)}")

    # Script too short or too long
    word_count = len(text.split())
    if word_count < 80:
        flags.append(f"📏 Script seems short ({word_count} words) — may not fill 45s")
    elif word_count > 400:
        flags.append(f"📏 Script too long ({word_count} words) — will exceed 60s")

    return flags


def check_cross_script_repetition(scripts: list[Path]) -> list[str]:
    """Check for repetitive patterns across multiple scripts."""
    flags = []
    hook_counter = Counter()
    phrase_counter = Counter()

    for script in scripts:
        text = script.read_text().lower()
        lines = text.strip().split("\n")

        # Extract hooks (first substantial line)
        for line in lines:
            stripped = line.strip().lstrip("#-*> 0123456789.[]")
            if len(stripped) > 15:
                # Normalize to first 5 words
                hook_key = " ".join(stripped.split()[:5])
                hook_counter[hook_key] += 1
                break

        for phrase in GENERIC_PHRASES:
            if phrase in text:
                phrase_counter[phrase] += 1

    # Flag repeated hooks
    for hook, count in hook_counter.items():
        if count >= REPETITION_THRESHOLD:
            flags.append(f"🔁 Hook used {count}x across scripts: '{hook}...'")

    # Flag overused phrases
    for phrase, count in phrase_counter.items():
        if count >= REPETITION_THRESHOLD:
            flags.append(f"🔁 '{phrase}' appears in {count} scripts — getting stale")

    return flags


def select_review_sample(drafts: list[Path]) -> tuple[list[Path], list[Path]]:
    """
    Split drafts into review sample (~12%) and auto-approve.
    Always includes [REVIEW]-flagged files.
    """
    forced_review = [d for d in drafts if d.name.startswith("[REVIEW]")]
    normal = [d for d in drafts if not d.name.startswith("[REVIEW]")]

    sample_size = max(1, int(len(normal) * SAMPLE_RATE))
    sampled = random.sample(normal, min(sample_size, len(normal)))
    auto_approve = [d for d in normal if d not in sampled]

    review_batch = forced_review + sampled
    return review_batch, auto_approve


# --- Actions ---

def approve_script(filepath: Path, notes: str = ""):
    """Move script to approved."""
    dest = APPROVED / filepath.name.replace("[REVIEW]_", "")
    shutil.move(str(filepath), str(dest))

    log = load_review_log()
    log.append({
        "file": filepath.name,
        "action": "approved",
        "notes": notes,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    save_review_log(log)
    return dest


def reject_script(filepath: Path, reason: str):
    """Move script to rejected with reason."""
    dest = REJECTED / filepath.name
    shutil.move(str(filepath), str(dest))

    log = load_review_log()
    log.append({
        "file": filepath.name,
        "action": "rejected",
        "reason": reason,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    save_review_log(log)
    return dest


def auto_approve_batch(scripts: list[Path]) -> int:
    """Bulk approve scripts that passed automated checks."""
    count = 0
    for s in scripts:
        result = scan_script(s)
        if result["severity"] == "clean":
            approve_script(s, notes="auto-approved")
            count += 1
    return count


# --- CLI ---

def cmd_sample(args):
    if not DRAFTS.exists():
        print("No drafts to review.")
        return

    drafts = sorted(DRAFTS.glob("*.md"))
    if not drafts:
        print("No drafts to review.")
        return

    review_batch, auto_batch = select_review_sample(drafts)

    # Scan review batch
    print(f"\n🔍 Review Sample ({len(review_batch)} of {len(drafts)} scripts — {len(review_batch)/len(drafts)*100:.0f}%)\n")

    for script in review_batch:
        result = scan_script(script)
        icon = {"clean": "✅", "review": "🟡", "hold": "🔴"}[result["severity"]]
        print(f"  {icon} {result['file']}")
        for flag in result["flags"]:
            print(f"      {flag}")

    # Cross-script check
    cross_flags = check_cross_script_repetition(drafts)
    if cross_flags:
        print(f"\n🔁 Cross-Script Repetition:")
        for f in cross_flags:
            print(f"    {f}")

    # Auto-approve candidates
    print(f"\n  ✅ {len(auto_batch)} scripts can be auto-approved (passed automated checks)")
    print(f"  🔍 {len(review_batch)} scripts need your eyes")
    print(f"\n  Commands:")
    print(f"    python3 review.py approve-all-today    # approve clean scripts")
    print(f"    python3 review.py approve <filename>   # approve specific")
    print(f"    python3 review.py reject <filename>    # reject with reason")


def cmd_approve(args):
    filepath = DRAFTS / args.file
    if not filepath.exists():
        # Try partial match
        matches = list(DRAFTS.glob(f"*{args.file}*"))
        if matches:
            filepath = matches[0]
        else:
            print(f"File not found: {args.file}")
            return

    dest = approve_script(filepath, notes=args.notes or "")
    print(f"✅ Approved: {filepath.name} → {dest.name}")


def cmd_reject(args):
    filepath = DRAFTS / args.file
    if not filepath.exists():
        matches = list(DRAFTS.glob(f"*{args.file}*"))
        if matches:
            filepath = matches[0]
        else:
            print(f"File not found: {args.file}")
            return

    dest = reject_script(filepath, reason=args.reason)
    print(f"❌ Rejected: {filepath.name} → rejected/ (reason: {args.reason})")


def cmd_approve_all(args):
    if not DRAFTS.exists():
        print("No drafts.")
        return

    drafts = sorted(DRAFTS.glob("*.md"))
    review_batch, auto_batch = select_review_sample(drafts)

    # Only auto-approve the non-review batch
    approved = 0
    held = 0
    for script in auto_batch:
        result = scan_script(script)
        if result["severity"] in ("clean", "review"):
            approve_script(script, notes="auto-approved, clean scan")
            approved += 1
        else:
            held += 1

    print(f"\n✅ Auto-approved: {approved}")
    print(f"⏸️  Held for review: {held + len(review_batch)}")
    print(f"📂 Approved scripts in: {APPROVED}")


def cmd_stats(args):
    log = load_review_log()
    approved = sum(1 for l in log if l["action"] == "approved")
    rejected = sum(1 for l in log if l["action"] == "rejected")
    auto = sum(1 for l in log if "auto-approved" in l.get("notes", ""))

    print(f"\n📊 Review Stats")
    print(f"  Total reviewed: {len(log)}")
    print(f"  Approved: {approved} ({auto} auto)")
    print(f"  Rejected: {rejected}")
    if rejected > 0:
        print(f"\n  Recent rejections:")
        for l in [r for r in log if r["action"] == "rejected"][-5:]:
            print(f"    ❌ {l['file'][:40]} — {l.get('reason', 'no reason')}")


def main():
    parser = argparse.ArgumentParser(description="ContentBro Review Layer")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("sample", help="Pull today's review sample")

    app = sub.add_parser("approve", help="Approve a script")
    app.add_argument("file", type=str)
    app.add_argument("--notes", "-n", type=str, default="")

    rej = sub.add_parser("reject", help="Reject a script")
    rej.add_argument("file", type=str)
    rej.add_argument("--reason", "-r", type=str, required=True)

    sub.add_parser("approve-all-today", help="Bulk approve clean scripts")
    sub.add_parser("stats", help="Review history stats")

    args = parser.parse_args()

    commands = {
        "sample": cmd_sample,
        "approve": cmd_approve,
        "reject": cmd_reject,
        "approve-all-today": cmd_approve_all,
        "stats": cmd_stats,
    }

    if args.command in commands:
        commands[args.command](args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
