#!/usr/bin/env python3
import argparse
import json
import os
import sys
import urllib.request

GITHUB_GRAPHQL = "https://api.github.com/graphql"

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""

THEMES = {
    "light": {
        "bg": "#F2F0EA",
        "panel": "#FFFFFF",
        "levels": ["#E8E2D3", "#AAB2B8", "#34495E", "#B87333", "#101820"],
        "head": "#101820",
        "body": "#B87333",
        "label": "#34495E",
    },
    "dark": {
        "bg": "#101820",
        "panel": "#1C2935",
        "levels": ["#1C2935", "#34495E", "#8A5A28", "#B87333", "#D6C5A5"],
        "head": "#F2F0EA",
        "body": "#B87333",
        "label": "#AAB2B8",
    },
}

STEP_SECONDS = 0.13
PAUSE_SECONDS = 4.0
START_LENGTH = 3
MAX_LENGTH = 40
FADE_SECONDS = 0.55
FLASH_SECONDS = 0.35
CELL = 11
GAP = 3
PAD = 18


def fetch_calendar(token, login):
    payload = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    req = urllib.request.Request(
        GITHUB_GRAPHQL,
        data=payload,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "User-Agent": "growing-snake",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    if "errors" in data:
        raise RuntimeError(data["errors"])
    weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = []
    for week in weeks:
        for day in week["contributionDays"]:
            days.append((day["date"], int(day["contributionCount"])))
    if not days:
        raise RuntimeError("empty contribution calendar")
    from datetime import date as date_cls
    from datetime import timedelta

    first = date_cls.fromisoformat(days[0][0])
    start = first - timedelta(days=first.weekday())
    last = date_cls.fromisoformat(days[-1][0])
    width = ((last - start).days // 7) + 1
    grid = [[0] * 7 for _ in range(width)]
    for date_str, count in days:
        d = date_cls.fromisoformat(date_str)
        offset = (d - start).days
        grid[offset // 7][offset % 7] = count
    return grid


def level_of(count):
    if count <= 0:
        return 0
    if count == 1:
        return 1
    if count <= 3:
        return 2
    if count <= 6:
        return 3
    return 4


def build_path(width):
    path = []
    for w in range(width):
        order = range(7) if w % 2 == 0 else range(6, -1, -1)
        for d in order:
            path.append((w, d))
    return path


def simulate(grid, path):
    counts = [grid[w][d] for (w, d) in path]
    steps = len(path)
    lengths = []
    cur = START_LENGTH
    for c in counts:
        if c > 0:
            cur = min(cur + 1, MAX_LENGTH)
        lengths.append(cur)
    enter = list(range(steps))
    exit_at = [steps - 1] * steps
    for i in range(steps):
        tail = max(0, i - lengths[i] + 1)
        for j in range(tail, i + 1):
            exit_at[j] = i
    return counts, lengths, enter, exit_at


def pct(seconds, total):
    return round(seconds / total * 100, 3)


def build_svg(grid, theme_name):
    theme = THEMES[theme_name]
    width = len(grid)
    height = 7
    path = build_path(width)
    counts, lengths, enter, exit_at = simulate(grid, path)
    steps = len(path)
    cycle = steps * STEP_SECONDS + PAUSE_SECONDS
    pitch = CELL + GAP
    svg_w = width * pitch - GAP + PAD * 2
    svg_h = height * pitch - GAP + PAD * 2

    keyframes = []
    cells = []
    step_pct = STEP_SECONDS / cycle * 100
    fade_pct = FADE_SECONDS / cycle * 100
    flash_pct = FLASH_SECONDS / cycle * 100

    for idx, (w, d) in enumerate(path):
        level_color = theme["levels"][level_of(counts[idx])]
        t_in = pct(enter[idx] * STEP_SECONDS, cycle)
        t_out = pct(exit_at[idx] * STEP_SECONDS, cycle)
        t_flash_end = min(pct(enter[idx] * STEP_SECONDS + FLASH_SECONDS, cycle), t_out)
        t_body = min(pct(enter[idx] * STEP_SECONDS + FLASH_SECONDS + 0.4, cycle), t_out)
        t_faded = min(t_out + fade_pct, 99.9)
        name = "c%d" % idx
        keyframes.append(
            "@keyframes %s{0%%,%s%%{fill:%s}%s%%{fill:%s}%s%%{fill:%s}%s%%{fill:%s}%s%%{fill:%s}100%%{fill:%s}}"
            % (
                name,
                f"{t_in:.3f}",
                level_color,
                f"{t_flash_end:.3f}",
                theme["head"],
                f"{t_body:.3f}",
                theme["body"],
                f"{t_out:.3f}",
                theme["body"],
                f"{t_faded:.3f}",
                level_color,
                level_color,
            )
        )
        x = PAD + w * pitch
        y = PAD + d * pitch
        cells.append(
            '<rect x="%d" y="%d" width="%d" height="%d" rx="2.5" fill="%s" '
            'style="animation:%s %.2fs linear infinite"/>'
            % (x, y, CELL, CELL, level_color, name, cycle)
        )

    body = "\n".join(cells)
    kf = "\n".join(keyframes)
    title = "Contribution snake — grows with every square it eats"

    return """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %(w)d %(h)d" width="%(w)d" height="%(h)d" role="img" aria-label="%(title)s">
<title>%(title)s</title>
<style>
%(kf)s
</style>
<rect width="%(w)d" height="%(h)d" rx="14" fill="%(bg)s"/>
<rect x="0.5" y="0.5" width="%(iw)d" height="%(ih)d" rx="13" fill="%(panel)s" fill-opacity="0.35" stroke="%(stroke)s" stroke-opacity="0.4"/>
%(cells)s
</svg>
""" % {
        "w": svg_w,
        "h": svg_h,
        "iw": svg_w - 1,
        "ih": svg_h - 1,
        "bg": theme["bg"],
        "panel": theme["panel"],
        "stroke": theme["body"],
        "kf": kf,
        "cells": body,
        "title": title,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", required=True)
    parser.add_argument("--out", default="dist")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        print("GITHUB_TOKEN is required", file=sys.stderr)
        sys.exit(1)

    grid = fetch_calendar(token, args.user)
    os.makedirs(args.out, exist_ok=True)

    outputs = {
        "github-contribution-grid-snake.svg": "light",
        "github-contribution-grid-snake-dark.svg": "dark",
    }
    total_days = sum(sum(col) for col in grid)
    green_days = sum(1 for col in grid for c in col if c > 0)
    for filename, theme_name in outputs.items():
        svg = build_svg(grid, theme_name)
        path = os.path.join(args.out, filename)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(svg)
        print("wrote %s (%d bytes)" % (path, len(svg)))
    print("grid %dx%d, green days %d, contributions %d" % (len(grid), 7, green_days, total_days))


if __name__ == "__main__":
    main()
