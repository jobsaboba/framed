#!/usr/bin/env python3
"""Build a readable markdown podium list from the Framed dataset."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEDALS = ("gold", "silver", "bronze")
MEDAL_ICON = {"gold": "🥇", "silver": "🥈", "bronze": "🥉"}


def rank_key(runner: dict) -> tuple:
    odds = runner.get("oddsDec")
    return (
        -int(runner.get("paper") or 0),
        -int(runner.get("stars") or 0),
        odds if odds is not None else 999.0,
        int(runner.get("cloth") or 99),
    )


def minutes(time_text: str) -> int:
    hours, mins = time_text.split(":")
    return int(hours) * 60 + int(mins)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("date", nargs="?", default=date.today().isoformat())
    args = parser.parse_args()

    data_path = ROOT / "data" / f"races-{args.date}.json"
    if not data_path.exists():
        print(f"Missing {data_path}", file=sys.stderr)
        return 1
    data = json.loads(data_path.read_text())
    threshold = int(data["thresholds"]["shortlist"])

    races = [r for r in data["races"] if r.get("uk")]
    races.sort(key=lambda r: (minutes(r["time"]), r["meeting"]))
    # Group all races at a meeting together even when another meeting starts
    # in between; meetings are ordered by their first race.
    grouped: dict[str, dict] = {}
    for race in races:
        meeting = grouped.setdefault(
            race["meeting"],
            {
                "name": race["meeting"],
                "country": race.get("countryLong", ""),
                "going": race.get("goingRaw", race.get("going", "")),
                "races": [],
                "first": minutes(race["time"]),
            },
        )
        meeting["races"].append(race)
    ordered_meetings = sorted(grouped.values(), key=lambda m: (m["first"], m["name"]))
    for meeting in ordered_meetings:
        meeting["races"].sort(key=lambda r: minutes(r["time"]))

    all_ranked = []
    for race in races:
        ranked = sorted(race["runners"], key=rank_key)
        all_ranked.append((race, ranked))

    golds = [(race, ranked[0]) for race, ranked in all_ranked if ranked]
    gold_scores = Counter(runner["paper"] for _, runner in golds)
    shortlist_count = sum(
        1 for race in races for runner in race["runners"] if runner["paper"] >= threshold
    )

    lines: list[str] = []
    lines.append(f"# Framed — UK podium list, {args.date}")
    lines.append("")
    lines.append(
        "Every UK runner scored against the 12-point frame: four hard form/conditions points, "
        "three yard/jockey-intent points, three race-shape points, and two live paddock points. "
        "This is the **initial paper ranking** (out of 10). Add the two paddock points in the app "
        f"to produce the final 12-point score. Paper shortlist: {threshold}+/10; back: 8+/12 after the paddock check."
    )
    lines.append("")
    gold_at_threshold = sum(1 for _, g in golds if g["paper"] >= threshold)
    lines.append(
        f"**{len(races)} races · {len(ordered_meetings)} meetings · "
        f"{sum(len(r['runners']) for r in races)} runners · {shortlist_count} paper shortlists · "
        f"{len(golds)} gold picks · {gold_at_threshold} at {threshold}+**"
    )
    lines.append("")
    lines.append("> Dundalk (Ireland) is excluded. Rankings are by score, then Timeform stars, then odds, then cloth number.")
    lines.append("")

    lines.append("## Day board")
    lines.append("")
    lines.append("| Gold paper score | Races |")
    lines.append("|---:|---:|")
    for score in range(10, -1, -1):
        if gold_scores.get(score):
            lines.append(f"| {score}/10 | {gold_scores[score]} |")
    lines.append("")

    top_golds = sorted(
        golds,
        key=lambda item: (
            -item[1]["paper"],
            -int(item[1].get("stars") or 0),
            minutes(item[0]["time"]),
            item[0]["meeting"],
        ),
    )[:8]
    lines.append("### Top of the frame")
    lines.append("")
    lines.append("| Race | Gold pick | Paper | Odds |")
    lines.append("|---|---|---:|---|")
    for race, runner in top_golds:
        lines.append(
            f"| {race['time']} {race['meeting']} | **{runner['name']}** | {runner['paper']}/10 | {runner.get('odds') or '—'} |"
        )
    lines.append("")

    for meeting in ordered_meetings:
        lines.append(f"## {meeting['name']} — {meeting['country']}")
        lines.append("")
        lines.append(f"*Going: {meeting['going']} · {len(meeting['races'])} races*")
        lines.append("")
        for race in meeting["races"]:
            ranked = sorted(race["runners"], key=rank_key)
            podium = ranked[:3]
            meta = [
                f"Class {race.get('class') or '—'}",
                str(race.get("distance") or "").strip() or "—",
                f"{len(ranked)} runners",
                f"Going: {race.get('going') or '—'}",
            ]
            if race.get("hasHandicap"):
                meta.append("Handicap")
            lines.append(f"### {race['time']} — {race['name']}")
            lines.append("")
            lines.append(" · ".join(meta))
            lines.append("")
            for index, runner in enumerate(podium):
                medal = MEDALS[index]
                form = runner.get("form") or "—"
                days = runner.get("days")
                days_text = f"{days}d" if days is not None else "—"
                lines.append(
                    f"- {MEDAL_ICON[medal]} **{runner['name']}** — {runner['paper']}/10 — "
                    f"{runner.get('odds') or '—'} — {runner.get('jockey') or '—'} / {runner.get('trainer') or '—'} "
                    f"— form {form}, {days_text}"
                )
            lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(
        "*For information and entertainment only; not betting advice. A score orders the evidence, "
        "it does not guarantee a result. 18+.*"
    )
    lines.append("")

    out_path = ROOT / f"PODIUM-{args.date}.md"
    out_path.write_text("\n".join(lines))
    print(f"Wrote {out_path} ({len(lines)} lines, {len(races)} races)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
