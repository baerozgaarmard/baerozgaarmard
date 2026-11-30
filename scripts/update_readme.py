"""
Auto-update script for baerozgaarmard/baerozgaarmard profile README.
Runs via GitHub Actions on a daily cron.

Replaces content between <!-- DYNAMIC:key:START --> and <!-- DYNAMIC:key:END -->
markers with live data fetched from the GitHub API.

Dynamic sections:
  - RECENT_ACTIVITY : last 8 public events
  - REPOS_UPDATED   : top 5 most recently pushed non-fork repos
  - STATS_SUMMARY   : one-liner with total repos, stars, contributions this year
  - TIMESTAMP        : last-updated footer
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

USERNAME = "baerozgaarmard"
TOKEN = os.environ.get("GH_TOKEN", "")
README = Path(__file__).resolve().parent.parent / "README.md"

HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": f"{USERNAME}-profile-readme-bot",
}
if TOKEN:
    HEADERS["Authorization"] = f"Bearer {TOKEN}"


# ── helpers ──────────────────────────────────────────────────────────────────

def api(endpoint: str) -> list | dict:
    """GET from api.github.com; returns parsed JSON."""
    url = f"https://api.github.com{endpoint}"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def graphql(query: str) -> dict:
    """POST a GraphQL query to the GitHub API."""
    url = "https://api.github.com/graphql"
    body = json.dumps({"query": query}).encode()
    req = urllib.request.Request(url, data=body, headers={**HEADERS, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def relative_time(iso: str) -> str:
    """Convert ISO timestamp to '3 days ago'-style string."""
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    delta = datetime.now(timezone.utc) - dt
    secs = int(delta.total_seconds())
    if secs < 60:
        return "just now"
    if secs < 3600:
        m = secs // 60
        return f"{m} min{'s' if m > 1 else ''} ago"
    if secs < 86400:
        h = secs // 3600
        return f"{h} hour{'s' if h > 1 else ''} ago"
    d = secs // 86400
    if d < 30:
        return f"{d} day{'s' if d > 1 else ''} ago"
    mo = d // 30
    return f"{mo} month{'s' if mo > 1 else ''} ago"


EVENT_ICONS = {
    "PushEvent": "⬆️",
    "CreateEvent": "🆕",
    "DeleteEvent": "🗑️",
    "IssuesEvent": "🐛",
    "IssueCommentEvent": "💬",
    "PullRequestEvent": "🔀",
    "PullRequestReviewEvent": "👀",
    "WatchEvent": "⭐",
    "ForkEvent": "🍴",
    "ReleaseEvent": "🚀",
    "PublicEvent": "📢",
}


def describe_event(ev: dict) -> str | None:
    """Human-readable one-liner for a GitHub event."""
    t = ev["type"]
    repo = ev["repo"]["name"]
    icon = EVENT_ICONS.get(t, "📌")
    payload = ev.get("payload", {})
    ts = relative_time(ev["created_at"])

    if t == "PushEvent":
        n = payload.get("size", 0)
        if n == 0:
            n = len(payload.get("commits", []))
        ref = payload.get("ref", "").split("/")[-1]
        commit_word = "commit" if n == 1 else "commits"
        return f"{icon} Pushed **{n} {commit_word}** to `{ref}` in [{repo}](https://github.com/{repo}) — *{ts}*"
    if t == "CreateEvent":
        ref_type = payload.get("ref_type", "repository")
        ref = payload.get("ref") or repo
        return f"{icon} Created {ref_type} `{ref}` in [{repo}](https://github.com/{repo}) — *{ts}*"
    if t == "IssuesEvent":
        action = payload.get("action", "opened")
        title = payload["issue"]["title"]
        return f"{icon} {action.capitalize()} issue **{title}** in [{repo}](https://github.com/{repo}) — *{ts}*"
    if t == "PullRequestEvent":
        action = payload.get("action", "opened")
        title = payload["pull_request"]["title"]
        return f"{icon} {action.capitalize()} PR **{title}** in [{repo}](https://github.com/{repo}) — *{ts}*"
    if t == "WatchEvent":
        return f"{icon} Starred [{repo}](https://github.com/{repo}) — *{ts}*"
    if t == "ForkEvent":
        return f"{icon} Forked [{repo}](https://github.com/{repo}) — *{ts}*"
    if t == "ReleaseEvent":
        tag = payload.get("release", {}).get("tag_name", "")
        return f"{icon} Released `{tag}` in [{repo}](https://github.com/{repo}) — *{ts}*"
    if t == "IssueCommentEvent":
        return f"{icon} Commented on issue in [{repo}](https://github.com/{repo}) — *{ts}*"
    if t == "PullRequestReviewEvent":
        return f"{icon} Reviewed PR in [{repo}](https://github.com/{repo}) — *{ts}*"
    return None


# ── section builders ─────────────────────────────────────────────────────────

def build_recent_activity(limit: int = 8) -> str:
    events = api(f"/users/{USERNAME}/events/public?per_page=50")
    lines: list[str] = []
    for ev in events:
        if len(lines) >= limit:
            break
        desc = describe_event(ev)
        if desc:
            lines.append(desc)
    if not lines:
        return "*No recent public activity.*"
    return "\n".join(f"{i+1}. {line}" for i, line in enumerate(lines))


def build_repos_updated(limit: int = 5) -> str:
    repos = api(f"/users/{USERNAME}/repos?sort=pushed&direction=desc&per_page=30")
    lines: list[str] = []
    for r in repos:
        if r["fork"] or r["name"] == USERNAME:
            continue
        if len(lines) >= limit:
            break
        lang = r.get("language") or "—"
        stars = r.get("stargazers_count", 0)
        star_str = f" ⭐ {stars}" if stars > 0 else ""
        desc = r.get("description") or ""
        if len(desc) > 80:
            desc = desc[:77] + "..."
        ts = relative_time(r["pushed_at"])
        lines.append(
            f"| [{r['name']}](https://github.com/{USERNAME}/{r['name']}) | `{lang}` | {desc}{star_str} | *{ts}* |"
        )
    header = "| Repository | Lang | Description | Last Push |\n| :--- | :---: | :--- | :--- |"
    return header + "\n" + "\n".join(lines)


def build_stats_summary() -> str:
    user = api(f"/users/{USERNAME}")
    repos = api(f"/users/{USERNAME}/repos?per_page=100")
    total_stars = sum(r.get("stargazers_count", 0) for r in repos)
    total_repos = user.get("public_repos", 0)
    followers = user.get("followers", 0)

    # Language breakdown from repos
    lang_count: dict[str, int] = {}
    for r in repos:
        lang = r.get("language")
        if lang:
            lang_count[lang] = lang_count.get(lang, 0) + 1
    top_langs = sorted(lang_count.items(), key=lambda x: -x[1])[:5]
    lang_bar = " · ".join(f"**{l}** ({n})" for l, n in top_langs)

    return (
        f"📦 **{total_repos}** public repos · "
        f"⭐ **{total_stars}** total stars · "
        f"👥 **{followers}** followers\n\n"
        f"🔤 Top languages: {lang_bar}"
    )


def build_timestamp() -> str:
    now = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    return f"<sub>🤖 This README auto-updates daily via [GitHub Actions](https://github.com/{USERNAME}/{USERNAME}/actions). Last refresh: **{now}**</sub>"


# ── marker replacement ───────────────────────────────────────────────────────

SECTION_BUILDERS = {
    "RECENT_ACTIVITY": build_recent_activity,
    "REPOS_UPDATED": build_repos_updated,
    "STATS_SUMMARY": build_stats_summary,
    "TIMESTAMP": build_timestamp,
}


def replace_markers(content: str) -> str:
    for key, builder in SECTION_BUILDERS.items():
        pattern = rf"(<!-- DYNAMIC:{key}:START -->).*?(<!-- DYNAMIC:{key}:END -->)"
        try:
            replacement_content = builder()
        except Exception as e:
            print(f"⚠ Failed to build {key}: {e}", file=sys.stderr)
            continue
        content = re.sub(
            pattern,
            rf"\1\n{replacement_content}\n\2",
            content,
            flags=re.DOTALL,
        )
    return content


def main() -> None:
    if not README.exists():
        print(f"❌ README not found at {README}", file=sys.stderr)
        sys.exit(1)

    original = README.read_text(encoding="utf-8")
    updated = replace_markers(original)

    if updated != original:
        README.write_text(updated, encoding="utf-8")
        print("✅ README updated with fresh data.")
    else:
        print("ℹ️  No changes needed.")


if __name__ == "__main__":
    main()
