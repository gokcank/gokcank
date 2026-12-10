#!/usr/bin/env python3
"""Generate pure SVG GitHub profile stats and top-languages cards from public repos."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

GRAPHQL_URL = "https://api.github.com/graphql"
ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "generated"

GRAPHQL_QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    followers {
      totalCount
    }
    contributionsCollection {
      totalCommitContributions
      totalIssueContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
    }
    repositories(
      first: 100
      after: $cursor
      ownerAffiliations: OWNER
      isFork: false
      privacy: PUBLIC
    ) {
      totalCount
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        name
        stargazerCount
        forkCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""

# Matches the profile README dark/cyan-pink aesthetic (no <foreignObject> for GitHub SVG compatibility).
BG_COLOR = "#141321"
BORDER_COLOR = "#2d2b45"
TITLE_COLOR = "#25EAB1"
ACCENT_PINK = "#FE428E"
ACCENT_GOLD = "#F8D847"
TEXT_COLOR = "#E6EDF3"
MUTED_COLOR = "#9AA4B2"
TRACK_COLOR = "#242238"
FONT_FAMILY = "'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif"


def fetch_graphql(token: str, login: str, cursor: str | None = None) -> dict:
    """Execute one GitHub GraphQL request and return the parsed data payload."""
    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"login": login, "cursor": cursor}}
    ).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{login}-profile-stats",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL HTTP {err.code}: {detail}") from err

    if body.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors: {body['errors']}")
    return body["data"]


def collect_public_stats(token: str, login: str) -> dict:
    """Aggregate public repository counts, stars, contributions, and language bytes."""
    cursor: str | None = None
    repos: list[dict] = []
    user_meta: dict | None = None

    while True:
        data = fetch_graphql(token, login, cursor)
        user = data.get("user")
        if not user:
            raise RuntimeError(f"GitHub user '{login}' not found")
        if user_meta is None:
            user_meta = user
        repo_conn = user["repositories"]
        repos.extend(repo_conn["nodes"])
        if not repo_conn["pageInfo"]["hasNextPage"]:
            break
        cursor = repo_conn["pageInfo"]["endCursor"]

    total_stars = sum(r["stargazerCount"] for r in repos)
    total_forks = sum(r["forkCount"] for r in repos)
    lang_totals: dict[str, dict] = {}
    for repo in repos:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            color = edge["node"].get("color") or "#8b949e"
            entry = lang_totals.setdefault(name, {"size": 0, "color": color})
            entry["size"] += edge["size"]

    contrib = user_meta["contributionsCollection"]
    return {
        "login": login,
        "public_repos": user_meta["repositories"]["totalCount"],
        "followers": user_meta["followers"]["totalCount"],
        "stars": total_stars,
        "forks": total_forks,
        "commits_1y": contrib["totalCommitContributions"],
        "prs_1y": contrib["totalPullRequestContributions"],
        "issues_1y": contrib["totalIssueContributions"],
        "languages": lang_totals,
    }


def format_count(value: int) -> str:
    """Format integer counts compactly (e.g., 1,240 or 1.2k)."""
    if value >= 10000:
        return f"{value / 1000:.1f}k"
    return f"{value:,}"


def render_stats_svg(stats: dict) -> str:
    """Render the GitHub Stats pure SVG card."""
    width, height = 450, 195
    rows = [
        ("Commits (Last 12m)", format_count(stats["commits_1y"]), TITLE_COLOR),
        ("Public Repositories", format_count(stats["public_repos"]), ACCENT_GOLD),
        ("Pull Requests (12m)", format_count(stats["prs_1y"]), ACCENT_PINK),
        ("Stars Earned", format_count(stats["stars"]), ACCENT_GOLD),
        ("Followers", format_count(stats["followers"]), TITLE_COLOR),
    ]

    row_svg: list[str] = []
    start_y = 66
    step_y = 25
    for idx, (label, val, dot_color) in enumerate(rows):
        y = start_y + idx * step_y
        row_svg.append(
            f'  <circle cx="30" cy="{y - 4}" r="4" fill="{dot_color}" />\n'
            f'  <text x="44" y="{y}" font-family="{FONT_FAMILY}" font-size="13.5" '
            f'fill="{TEXT_COLOR}">{escape(label)}</text>\n'
            f'  <text x="275" y="{y}" font-family="{FONT_FAMILY}" font-size="13.5" '
            f'font-weight="700" fill="{TEXT_COLOR}" text-anchor="end">{escape(val)}</text>'
        )

    # Decorative right-side summary ring showing total public commits + PRs.
    total_activity = stats["commits_1y"] + stats["prs_1y"] + stats["issues_1y"]
    cx, cy, r = 365, 108, 42
    ring_svg = (
        f'  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{TRACK_COLOR}" stroke-width="8" />\n'
        f'  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{TITLE_COLOR}" stroke-width="8" '
        f'stroke-linecap="round" stroke-dasharray="215 264" transform="rotate(-90 {cx} {cy})" />\n'
        f'  <text x="{cx}" y="{cy - 2}" font-family="{FONT_FAMILY}" font-size="18" '
        f'font-weight="700" fill="{TEXT_COLOR}" text-anchor="middle">{escape(format_count(total_activity))}</text>\n'
        f'  <text x="{cx}" y="{cy + 16}" font-family="{FONT_FAMILY}" font-size="10.5" '
        f'fill="{MUTED_COLOR}" text-anchor="middle">12m activity</text>'
    )

    title = escape(f"{stats['login']}'s Public GitHub Stats")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{title}">\n'
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" '
        f'fill="{BG_COLOR}" stroke="{BORDER_COLOR}" />\n'
        f'  <text x="24" y="34" font-family="{FONT_FAMILY}" font-size="17" font-weight="700" '
        f'fill="{TITLE_COLOR}">{title}</text>\n'
        f'  <line x1="24" y1="45" x2="{width - 24}" y2="45" stroke="{BORDER_COLOR}" stroke-width="1" />\n'
        + "\n".join(row_svg)
        + "\n"
        + ring_svg
        + "\n"
        + f'  <text x="24" y="{height - 12}" font-family="{FONT_FAMILY}" font-size="10" '
        f'fill="{MUTED_COLOR}">Public non-fork repositories</text>\n'
        f"</svg>\n"
    )


def render_languages_svg(languages: dict[str, dict], login: str) -> str:
    """Render the Top Languages pure SVG card from aggregated language byte sizes."""
    width, height = 450, 195
    total_bytes = sum(item["size"] for item in languages.values()) or 1
    sorted_langs = sorted(
        languages.items(), key=lambda kv: kv[1]["size"], reverse=True
    )

    top_items = sorted_langs[:5]
    other_bytes = sum(item["size"] for _, item in sorted_langs[5:])
    display_langs: list[tuple[str, int, str]] = [
        (name, item["size"], item["color"]) for name, item in top_items
    ]
    if other_bytes > 0:
        display_langs.append(("Other", other_bytes, "#8B949E"))

    bar_x, bar_y, bar_w, bar_h = 24, 58, width - 48, 10
    segments: list[str] = []
    cur_x = float(bar_x)
    for idx, (name, size, color) in enumerate(display_langs):
        seg_w = (size / total_bytes) * bar_w
        if idx == len(display_langs) - 1:
            seg_w = max(0.0, (bar_x + bar_w) - cur_x)
        segments.append(
            f'    <rect x="{cur_x:.2f}" y="{bar_y}" width="{seg_w:.2f}" '
            f'height="{bar_h}" fill="{escape(color)}" />'
        )
        cur_x += seg_w

    legend_svg: list[str] = []
    col_x = [24, 240]
    row_start_y = 95
    row_gap = 27
    for idx, (name, size, color) in enumerate(display_langs):
        col = idx % 2
        row = idx // 2
        x = col_x[col]
        y = row_start_y + row * row_gap
        pct = (size / total_bytes) * 100
        legend_svg.append(
            f'  <circle cx="{x + 5}" cy="{y - 4}" r="5" fill="{escape(color)}" />\n'
            f'  <text x="{x + 17}" y="{y}" font-family="{FONT_FAMILY}" font-size="13" '
            f'fill="{TEXT_COLOR}">{escape(name)}</text>\n'
            f'  <text x="{x + 186}" y="{y}" font-family="{FONT_FAMILY}" font-size="12.5" '
            f'fill="{MUTED_COLOR}" text-anchor="end">{pct:.1f}%</text>'
        )

    title = "Most Used Languages"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(login)} {title}">\n'
        f"  <defs>\n"
        f'    <clipPath id="lang-bar-clip">\n'
        f'      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5" />\n'
        f"    </clipPath>\n"
        f"  </defs>\n"
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="10" '
        f'fill="{BG_COLOR}" stroke="{BORDER_COLOR}" />\n'
        f'  <text x="24" y="34" font-family="{FONT_FAMILY}" font-size="17" font-weight="700" '
        f'fill="{TITLE_COLOR}">{title}</text>\n'
        f'  <line x1="24" y1="45" x2="{width - 24}" y2="45" stroke="{BORDER_COLOR}" stroke-width="1" />\n'
        f'  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5" fill="{TRACK_COLOR}" />\n'
        f'  <g clip-path="url(#lang-bar-clip)">\n'
        + "\n".join(segments)
        + "\n  </g>\n"
        + "\n".join(legend_svg)
        + "\n"
        + f'  <text x="24" y="{height - 12}" font-family="{FONT_FAMILY}" font-size="10" '
        f'fill="{MUTED_COLOR}">Calculated across public non-fork repositories</text>\n'
        f"</svg>\n"
    )


def main() -> int:
    """Fetch public stats and write both SVG cards under generated/."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        print("Error: GITHUB_TOKEN or GH_TOKEN environment variable is required.", file=sys.stderr)
        return 1

    login = os.environ.get("GITHUB_LOGIN", "gokcank")
    stats = collect_public_stats(token, login)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "stats.svg").write_text(render_stats_svg(stats), encoding="utf-8")
    (OUT_DIR / "top-langs.svg").write_text(
        render_languages_svg(stats["languages"], login), encoding="utf-8"
    )
    print(f"Generated stats.svg and top-langs.svg for {login} ({stats['public_repos']} public repos).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
