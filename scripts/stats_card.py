#!/usr/bin/env python3
"""Builds a self-hosted activity card (SVG) from the GitHub contribution calendar.

Runs inside GitHub Actions with the built-in GITHUB_TOKEN, so it doesn't depend
on any public stats service that can be rate-limited. Usage:
    GITHUB_TOKEN=... python3 scripts/stats_card.py <username> <out.svg>
"""
import datetime as dt
import json
import os
import sys
import urllib.request

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def fetch_days(login, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-stats-card"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    if "errors" in data:
        sys.exit(f"GraphQL error: {data['errors']}")
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    days = [(d["date"], d["contributionCount"]) for w in cal["weeks"] for d in w["contributionDays"]]
    return cal["totalContributions"], days


def summarize(total, days):
    today = dt.date.today().isoformat()
    days = [d for d in days if d[0] <= today]
    longest = run = 0
    for _, n in days:
        run = run + 1 if n else 0
        longest = max(longest, run)
    current = 0
    tail = list(reversed(days))
    if tail and tail[0][1] == 0:  # today may not have activity yet
        tail = tail[1:]
    for _, n in tail:
        if not n:
            break
        current += 1
    active = sum(1 for _, n in days if n)
    best_date, best = max(days, key=lambda d: d[1]) if days else ("", 0)
    return {"total": total, "current": current, "longest": longest,
            "active": active, "best": best, "best_date": best_date,
            "recent": [n for _, n in days[-30:]]}


def card(login, s):
    W, H = 495, 210
    accent, accent2, text, muted = "#3fb950", "#58a6ff", "#e6edf3", "#8b949e"
    best = dt.date.fromisoformat(s["best_date"]).strftime("%d %b %Y") if s["best_date"] else "—"
    tiles = [
        ("Contributions · past year", f"{s['total']:,}", accent),
        ("Current streak", f"{s['current']} day{'s' if s['current'] != 1 else ''}", accent2),
        ("Longest streak", f"{s['longest']} day{'s' if s['longest'] != 1 else ''}", accent2),
        ("Active days", f"{s['active']}", accent),
    ]
    parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="GitHub activity for {login}">
<style>
  .t {{ font: 600 15px 'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif; fill: {text}; }}
  .l {{ font: 400 11.5px 'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif; fill: {muted}; }}
  .v {{ font: 700 22px 'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif; }}
  .m {{ font: 400 11px 'JetBrains Mono', Consolas, 'Courier New', monospace; fill: {muted}; }}
  .fade {{ opacity: 0; animation: in .6s ease-out forwards; }}
  @keyframes in {{ to {{ opacity: 1; }} }}
</style>
<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="10" fill="#0d1117" stroke="#30363d"/>
<text x="20" y="32" class="t">⚡ Activity — @{login}</text>
<text x="{W-20}" y="32" class="m" text-anchor="end">updated {dt.date.today().strftime('%d %b %Y')}</text>''']
    for k, (label, value, color) in enumerate(tiles):
        x = 20 + (k % 2) * 230
        y = 58 + (k // 2) * 52
        parts.append(f'<g class="fade" style="animation-delay:{0.15 * k:.2f}s">'
                     f'<rect x="{x}" y="{y}" width="215" height="44" rx="7" fill="#161b22" stroke="#21262d"/>'
                     f'<rect x="{x}" y="{y + 10}" width="3" height="24" rx="1.5" fill="{color}"/>'
                     f'<text x="{x + 14}" y="{y + 17}" class="l">{label}</text>'
                     f'<text x="{x + 14}" y="{y + 38}" class="v" fill="{color}">{value}</text></g>')
    recent = s["recent"]
    peak = max(recent) if recent and max(recent) else 1
    bw, gap, base = 13, 2.5, H - 14
    parts.append(f'<text x="20" y="{base - 20}" class="l">Last 30 days · best day {s["best"]} on {best}</text>')
    for k, n in enumerate(recent):
        h = 2 + 12 * n / peak
        x = W - 20 - (len(recent) - k) * (bw + gap) + gap
        fill = accent if n else "#21262d"
        parts.append(f'<rect x="{x:.1f}" y="{base - h:.1f}" width="{bw}" height="{h:.1f}" rx="2" fill="{fill}"/>')
    parts.append("</svg>")
    return "\n".join(parts)


def main():
    login, out = sys.argv[1], sys.argv[2]
    token = os.environ.get("GITHUB_TOKEN")
    if os.environ.get("STATS_FAKE"):  # local preview without network
        total, days = json.loads(os.environ["STATS_FAKE"])
    else:
        total, days = fetch_days(login, token)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(card(login, summarize(total, days)))


if __name__ == "__main__":
    main()
