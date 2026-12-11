#!/usr/bin/env python3
"""Build Framed's scored race card for a given day.

Data sources (local, already cached by the racing-scripts pipeline):
  * racing-scripts/cache/sl-rc-<race_id>.html  -> full Sporting Life racecard JSON
  * racing-scripts/ult_store/<date>.json       -> historical results for stable/jockey form
  * racing-scripts/drafts/<date>/raw.json      -> meeting list (optional, for labels)

The 10 "paper" points are auto-scored from the card. The 2 paddock points are
deliberately manual: they are set in the app, ten minutes before the off.

Usage:
  python3 tools/build_data.py [YYYY-MM-DD]
"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path("/home/dave/racing-scripts/cache")
ULT = Path("/home/dave/racing-scripts/ult_store")
DRAFTS = Path("/home/dave/racing-scripts/drafts")
TODAY = sys.argv[1] if len(sys.argv) > 1 else "2026-12-11"
UK_COUNTRIES = {"ENG", "WAL", "WALE", "SCO", "SCOT", "NIR", "NIRE"}
UK_LONG = {"England", "Wales", "Scotland", "Northern Ireland"}

SECTION_MAX = {"hard": 4, "intent": 3, "shape": 3, "paddock": 2}

CRITERIA = [
    # key, section, label, short label
    ("form", "hard", "Recent Form", "Form"),
    ("track", "hard", "Track & Trip", "Track"),
    ("ground", "hard", "Ground Fit", "Ground"),
    ("weight", "hard", "Weight / Rating", "Weight"),
    ("stable", "intent", "Hot Stable", "Stable"),
    ("jockey", "intent", "Jockey Signal", "Jockey"),
    ("routine", "intent", "Stable Routine", "Routine"),
    ("pace", "shape", "Pace Fit", "Pace"),
    ("air", "shape", "Clean Air", "Air"),
    ("gear", "shape", "Aid / Headgear", "Gear"),
    ("cool", "paddock", "Cool & Glossy", "Cool"),
    ("settled", "paddock", "Settled with Handler", "Settled"),
]


def parse_distance(value: str | None) -> float | None:
    """Return a distance in furlongs, e.g. '2m 128y' -> 16.58."""
    if not value:
        return None
    s = value.lower().replace(",", " ")
    m = re.search(r"(?:(\d+(?:\.\d+)?)\s*m)?\s*(?:(\d+(?:\.\d+)?)\s*f)?\s*(?:(\d+)\s*y)?", s)
    if not m:
        return None
    miles = float(m.group(1) or 0)
    furlongs = float(m.group(2) or 0)
    yards = float(m.group(3) or 0)
    total = miles * 8 + furlongs + yards / 220.0
    return total or None


def parse_weight_lbs(value: str | None) -> int | None:
    """'9-11' or '11-4' -> pounds."""
    if not value:
        return None
    m = re.match(r"\s*(\d+)\s*-\s*(\d+)\s*$", str(value))
    if not m:
        return None
    return int(m.group(1)) * 14 + int(m.group(2))


def parse_odds(value: str | None) -> float | None:
    if not value:
        return None
    s = str(value).upper().replace("F", "").replace("J", "").replace("C", "").strip()
    if s in {"EVS", "EVENS"}:
        return 2.0
    m = re.match(r"(\d+)\s*/\s*(\d+)", s)
    if m:
        return round(int(m.group(1)) / int(m.group(2)) + 1, 2)
    try:
        return float(s)
    except ValueError:
        return None


def normal_course(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def normal_going(value: str | None) -> str:
    s = (value or "").lower()
    s = re.sub(r"\(.*?\)", "", s).strip()
    s = s.replace("–", "-").replace("—", "-")
    s = re.sub(r"\s+", " ", s)
    aliases = {
        "std": "Standard",
        "standard": "Standard",
        "standard / slow": "Standard / Slow",
        "standard/slow": "Standard / Slow",
        "good to firm": "Good to Firm",
        "good to soft": "Good to Soft",
        "good": "Good",
        "soft": "Soft",
        "heavy": "Heavy",
        "firm": "Firm",
    }
    for key, label in aliases.items():
        if s == key or s.startswith(key + " ") or s.startswith(key + "-"):
            return label
    return s.title() if s else "Unknown"


def going_options(raw: str | None, race_name: str) -> tuple[str, list[str]]:
    """Return a display going and the going labels that count as proven today."""
    s = (raw or "").lower()
    if "standard" in s:
        if "slow" in s:
            return "Standard / Slow", ["Standard / Slow"]
        return "Standard", ["Standard"]

    if "hurdle:" in s and "chase:" in s:
        hurdle = s.split("hurdle:", 1)[1].split(";", 1)[0]
        chase = s.split("chase:", 1)[1]
        is_chase = "chase" in race_name.lower()
        part = chase if is_chase else hurdle
        opts: list[str] = []
        if "good to soft" in part or "good" in part:
            opts.append("Good to Soft")
        if "soft" in part and "good to soft" not in part:
            opts.append("Soft")
        if is_chase and "soft" in part:
            opts.append("Soft")
        if not is_chase and "good" in part:
            opts.append("Good")
        # de-dupe, keep a sensible primary first
        opts = list(dict.fromkeys(opts))
        display = "Good to Soft" if "Good to Soft" in opts else (opts[0] if opts else "Good")
        return display, opts or ["Good to Soft"]

    if "good" in s and "soft" in s:
        return "Good", ["Good", "Good to Soft"]
    if "good to soft" in s:
        return "Good to Soft", ["Good to Soft"]
    if "good to firm" in s:
        return "Good to Firm", ["Good to Firm"]
    if "soft" in s:
        return "Soft", ["Soft"]
    if "heavy" in s:
        return "Heavy", ["Heavy"]
    if "good" in s:
        return "Good", ["Good"]
    return normal_going(raw), [normal_going(raw)]


FRONT_RE = re.compile(
    r"\b(led|make all|made all|set steady|set the pace|took them along|"
    r"disputed lead|soon led|went clear|dictated|set a steady|set a strong|"
    r"set a good|set a modest)\b"
)
PROM_RE = re.compile(
    r"\b(prominent|tracked leader|chased leader|pressed leader|tracked leaders|"
    r"chased leaders|raced prominently|handy|close up|in touch|tracked pace)\b"
)
HOLD_RE = re.compile(
    r"\b(held up|hold up|rear|behind|midfield|mid-division|mid division|"
    r"towards rear|in rear|waited with|off the pace|last of|dropped out|"
    r"towards the back)\b"
)


def running_style(previous: list[dict]) -> str:
    scores = Counter()
    for run in previous[:4]:
        d = (run.get("ride_description") or "").lower()
        if not d:
            continue
        if FRONT_RE.search(d):
            scores["front"] += 3
        elif PROM_RE.search(d):
            scores["prominent"] += 2
        elif HOLD_RE.search(d):
            scores["hold-up"] += 1
    if not scores:
        return "unknown"
    return scores.most_common(1)[0][0]


def form_figures(previous: list[dict], form_text: str | None) -> list[str]:
    figs = []
    for run in previous[:3]:
        pos = int(run.get("position") or 0)
        figs.append(str(pos) if pos else "0")
    return figs


def has_excuse(form_text: str | None) -> str | None:
    if not form_text:
        return None
    recent = form_text[-3:].upper()
    for char in recent:
        if char in {"U", "B", "F", "P", "R"}:
            return char
    return None


def load_card_pages(day: str) -> list[dict]:
    pages = []
    for path in sorted(CACHE.glob("sl-rc-*.html")):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', text, re.S)
        if not m:
            continue
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        pp = data.get("props", {}).get("pageProps", {})
        race = pp.get("race") or {}
        summary = race.get("race_summary") or {}
        if summary.get("date") != day:
            continue
        meeting = (pp.get("meeting") or [{}])[0]
        meeting_summary = meeting.get("meeting_summary") or {}
        pages.append(
            {
                "race": race,
                "summary": summary,
                "meeting": meeting_summary,
                "course": (meeting_summary.get("course") or {}),
            }
        )
    return pages


def load_history(day: str):
    """Compute trainer/jockey form from the local results store."""
    end = date.fromisoformat(day) - timedelta(days=1)
    start_14 = end - timedelta(days=13)
    start_180 = end - timedelta(days=179)

    trainer_14 = defaultdict(lambda: {"runs": 0, "wins": 0, "places": 0})
    trainer_jockey = defaultdict(Counter)
    jockey_180 = defaultdict(lambda: {"runs": 0, "wins": 0, "places": 0})
    combo = defaultdict(lambda: {"runs": 0, "wins": 0})
    trainer_total = Counter()
    settled_days = 0

    for path in sorted(ULT.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        dstr = payload.get("date") or path.stem
        try:
            d = date.fromisoformat(dstr)
        except ValueError:
            continue
        if d > end:
            continue
        settled_days += 1
        for race in payload.get("races", []):
            for runner in race.get("runners", []):
                pos = int(runner.get("pos") or 0)
                if pos <= 0:
                    continue
                tr = (runner.get("trainer") or "").strip()
                jk = (runner.get("jockey") or "").strip()
                if not tr or not jk:
                    continue
                trainer_total[tr] += 1
                trainer_jockey[tr][jk] += 1
                if start_14 <= d <= end:
                    row = trainer_14[tr]
                    row["runs"] += 1
                    if pos == 1:
                        row["wins"] += 1
                    if pos <= 3:
                        row["places"] += 1
                if start_180 <= d <= end:
                    row = jockey_180[jk]
                    row["runs"] += 1
                    if pos == 1:
                        row["wins"] += 1
                    if pos <= 3:
                        row["places"] += 1
                    row = combo[(tr, jk)]
                    row["runs"] += 1
                    if pos == 1:
                        row["wins"] += 1
    return {
        "trainer_14": trainer_14,
        "trainer_jockey": trainer_jockey,
        "jockey_180": jockey_180,
        "combo": combo,
        "trainer_total": trainer_total,
        "settled_days": settled_days,
        "window": {"from": start_14.isoformat(), "to": end.isoformat()},
    }


def build(day: str) -> dict:
    history = load_history(day)
    pages = load_card_pages(day)
    if not pages:
        raise SystemExit(f"No cached racecards found for {day}")

    # Meeting context: number of runners per trainer on the card.
    meeting_trainer = defaultdict(Counter)
    meeting_going = {}
    for p in pages:
        meeting_name = p["summary"].get("course_name") or "Unknown"
        going = (p["meeting"] or {}).get("going")
        meeting_going[meeting_name] = going
        for ride in p["race"].get("rides", []):
            if ride.get("ride_status") in {"RUNNER", "DOUBTFUL"}:
                tr = (ride.get("trainer") or {}).get("name", "")
                meeting_trainer[meeting_name][tr] += 1

    races = []
    for p in pages:
        race = p["race"]
        summary = p["summary"]
        meeting_name = summary.get("course_name") or "Unknown"
        country_obj = p["course"].get("country") or {}
        country = country_obj.get("short_name") or ""
        country_long = country_obj.get("long_name") or ""
        is_uk = country in UK_COUNTRIES or country_long in UK_LONG
        race_name = summary.get("name") or ""
        going_display, going_opts = going_options(meeting_going.get(meeting_name), race_name)
        distance = summary.get("distance")
        distance_f = parse_distance(distance)
        field_size = summary.get("ride_count") or 0

        runners = []
        for ride in race.get("rides", []):
            status = ride.get("ride_status") or "RUNNER"
            if status == "NONRUNNER":
                continue
            horse = ride.get("horse") or {}
            trainer = (ride.get("trainer") or {}).get("name", "")
            jockey = (ride.get("jockey") or {}).get("name", "")
            if jockey.strip().lower() in {"non runner", "non-runner", "nonrunner"}:
                continue
            if (horse.get("name") or "").strip().lower() in {"non runner", "non-runner"}:
                continue
            previous = horse.get("previous_results") or []
            form_text = (horse.get("formsummary") or {}).get("display_text") or ""
            days = horse.get("last_ran_days")
            if days is None:
                days = None
            else:
                try:
                    days = int(days)
                except (TypeError, ValueError):
                    days = None
            or_rating = ride.get("official_rating")
            weight = ride.get("handicap")
            weight_lbs = parse_weight_lbs(weight)
            odds = (ride.get("betting") or {}).get("current_odds")
            odds_dec = parse_odds(odds)
            headgear = ride.get("headgear") or []
            insights = [i.get("type") for i in (ride.get("insights") or []) if i.get("type")]
            style = running_style(previous)

            # ------------------------------------------------------------
            # 1. HARD FORM & CONDITIONS
            # ------------------------------------------------------------
            form_figs_ = form_figures(previous, form_text)
            top3_recent = any(1 <= int(r.get("position") or 0) <= 3 for r in previous[:3])
            excuse = has_excuse(form_text)
            if top3_recent:
                form_pt = 1
                form_ev = f"Last 3: {'-'.join(form_figs_)} — top-three finish."
            elif excuse:
                form_pt = 1
                form_ev = f"Last 3: {'-'.join(form_figs_)} — valid excuse ({excuse})."
            else:
                form_pt = 0
                form_ev = f"Last 3: {'-'.join(form_figs_)} — no top-three finish or valid excuse."

            course_key = normal_course(meeting_name)
            course_runs = [r for r in previous if normal_course(r.get("course_name")) == course_key]
            course_wins = [r for r in course_runs if int(r.get("position") or 0) == 1]
            course_places = [r for r in course_runs if 1 <= int(r.get("position") or 0) <= 3]
            trip_runs = []
            if distance_f:
                for r in previous:
                    rf = parse_distance(r.get("distance"))
                    if rf is not None and abs(rf - distance_f) <= 0.75:
                        trip_runs.append(r)
            trip_wins = [r for r in trip_runs if int(r.get("position") or 0) == 1]
            trip_places = [r for r in trip_runs if 1 <= int(r.get("position") or 0) <= 3]

            if course_wins or trip_wins:
                track_pt = 1
                bits = []
                if course_wins:
                    bits.append(f"course winner ({course_wins[0].get('date')})")
                if trip_wins:
                    bits.append(f"trip winner ({trip_wins[0].get('date')})")
                track_ev = "Proven: " + "; ".join(bits) + "."
            elif course_places and trip_places:
                track_pt = 1
                track_ev = "Suited: placed at this course and over this trip."
            else:
                track_pt = 0
                if course_places:
                    track_ev = "Course placed, but no course/trip win and not placed over this exact trip."
                elif trip_places:
                    track_ev = "Trip placed, but no course win and not placed at this course."
                else:
                    track_ev = "No course or trip win/place on record."

            ground_matches = []
            for r in previous:
                if normal_going(r.get("going")) in going_opts and 1 <= int(r.get("position") or 0) <= 3:
                    ground_matches.append(r)
            ground_wins = [r for r in ground_matches if int(r.get("position") or 0) == 1]
            if ground_wins:
                ground_pt = 1
                gr = ground_wins[0]
                ground_ev = f"Won on {normal_going(gr.get('going'))} ({gr.get('course_name')}, {gr.get('distance')})."
            elif ground_matches:
                ground_pt = 1
                gr = ground_matches[0]
                ground_ev = f"Placed on {normal_going(gr.get('going'))} ({gr.get('course_name')}, {gr.get('distance')})."
            else:
                ground_pt = 0
                ground_ev = f"No win/place on today's going ({going_display})."

            # Weight/rating is scored after the field median is known (below).
            weight_pt = 0
            weight_ev = ""

            # ------------------------------------------------------------
            # 2. YARD & JOCKEY INTENT
            # ------------------------------------------------------------
            tr14 = history["trainer_14"].get(trainer, {"runs": 0, "wins": 0, "places": 0})
            tr_runs = tr14["runs"]
            tr_win_pct = 100 * tr14["wins"] / tr_runs if tr_runs else 0.0
            tr_place_pct = 100 * tr14["places"] / tr_runs if tr_runs else 0.0
            hot_trainer_insight = "HOT_TRAINER" in insights
            if hot_trainer_insight or (tr_runs >= 5 and (tr_win_pct >= 18 or tr_place_pct >= 50)):
                stable_pt = 1
                if hot_trainer_insight:
                    stable_ev = "Sporting Life hot-trainer flag."
                    if tr_runs:
                        stable_ev += f" 14d: {tr14['wins']}/{tr_runs} ({tr_win_pct:.0f}%), {tr14['places']} placed."
                else:
                    stable_ev = f"14d: {tr14['wins']}/{tr_runs} ({tr_win_pct:.0f}%), {tr14['places']} placed ({tr_place_pct:.0f}%)."
            else:
                stable_pt = 0
                if tr_runs:
                    stable_ev = f"14d: {tr14['wins']}/{tr_runs} ({tr_win_pct:.0f}%), {tr14['places']} placed ({tr_place_pct:.0f}%)."
                else:
                    stable_ev = "No recent local stable form and no hot-trainer flag."

            tj = history["trainer_jockey"].get(trainer)
            stable_no1 = False
            stable_no1_rides = 0
            trainer_rides = history["trainer_total"].get(trainer, 0)
            if tj:
                top_jk, top_rides = tj.most_common(1)[0]
                stable_no1_rides = top_rides
                stable_no1 = (
                    top_jk == jockey
                    and top_rides >= 10
                    and (trainer_rides == 0 or top_rides / trainer_rides >= 0.25)
                )
            jk180 = history["jockey_180"].get(jockey, {"runs": 0, "wins": 0, "places": 0})
            jk_win_pct = 100 * jk180["wins"] / jk180["runs"] if jk180["runs"] else 0.0
            elite_jockey = (jk180["runs"] >= 50 and jk_win_pct >= 20) or (
                jk180["runs"] >= 30 and jk_win_pct >= 25
            )
            hot_jockey_insight = "HOT_JOCKEY" in insights
            combo_stats = history["combo"].get((trainer, jockey), {"runs": 0, "wins": 0})
            combo_win_pct = 100 * combo_stats["wins"] / combo_stats["runs"] if combo_stats["runs"] else 0.0
            good_combo = combo_stats["runs"] >= 8 and combo_win_pct >= 30

            if stable_no1 or hot_jockey_insight or elite_jockey or good_combo:
                jockey_pt = 1
                reasons = []
                if stable_no1:
                    reasons.append(f"stable #1 rider ({stable_no1_rides} rides for this yard)")
                if hot_jockey_insight:
                    reasons.append("hot-jockey flag")
                if elite_jockey:
                    reasons.append(f"{jk180['wins']}/{jk180['runs']} ({jk_win_pct:.0f}%) last 180d")
                if good_combo:
                    reasons.append(f"{combo_stats['wins']}/{combo_stats['runs']} for this trainer")
                jockey_ev = "Jockey signal: " + "; ".join(dict.fromkeys(reasons)) + "."
            else:
                jockey_pt = 0
                if jk180["runs"]:
                    jockey_ev = f"No standout signal: {jk180['wins']}/{jk180['runs']} ({jk_win_pct:.0f}%) last 180d."
                else:
                    jockey_ev = "No standout stable/jockey signal in the local data."

            companions = meeting_trainer[meeting_name].get(trainer, 0) - 1
            fit_return = days is not None and 14 <= days <= 60
            fresh_return = days is not None and 61 <= days <= 120
            if fit_return:
                routine_pt = 1
                routine_ev = f"Fit return: {days} days since last run."
                if companions > 0:
                    routine_ev += f" Yard also has {companions + 1} runners on the card."
            elif companions >= 2:
                routine_pt = 1
                routine_ev = f"Yard has {companions + 1} runners on the card (travelling companions)."
                if fresh_return:
                    routine_ev += f" Fresh {days}-day return."
            elif fresh_return and companions > 0:
                routine_pt = 1
                routine_ev = f"Fresh {days}-day return with a stable companion on the card."
            elif days is None:
                routine_pt = 0
                routine_ev = "First run / no days-off data, and no strong stable-companion signal."
            elif days < 14:
                routine_pt = 0
                routine_ev = f"Quick turnaround ({days} days) — no freshness edge."
            elif days > 120:
                routine_pt = 0
                routine_ev = f"Long absence ({days} days) — fitness question."
            elif companions == 1:
                routine_pt = 0
                routine_ev = f"{days}-day break, only one stablemate on the card — routine edge is limited."
            else:
                routine_pt = 0
                routine_ev = f"{days}-day break, no stable companion on the card."

            # ------------------------------------------------------------
            # 3. PACK TACTICS & RACE SHAPE (per-horse parts; pace part later)
            # ------------------------------------------------------------
            # pace/air are scored after the field shape is known.
            pace_pt = 0
            pace_ev = ""
            air_pt = 0
            air_ev = ""

            gear_symbols = [h.get("symbol") for h in headgear if h.get("symbol") in {"b", "p", "t"}]
            if gear_symbols:
                gear_pt = 1
                gear_bits = []
                for h in headgear:
                    sym = h.get("symbol")
                    if sym not in {"b", "p", "t"}:
                        continue
                    name = h.get("name") or sym
                    count = h.get("count")
                    first = f"FIRST_TIME_{name.upper().replace(' ', '_')}" in insights
                    if first:
                        gear_bits.append(f"{name} (first time)")
                    elif count and int(count) >= 2:
                        gear_bits.append(f"{name} (proven, {count})")
                    else:
                        gear_bits.append(name)
                gear_ev = "Headgear: " + "; ".join(gear_bits) + "."
            else:
                gear_pt = 0
                gear_ev = "No blinkers, cheekpieces or tongue-tie."

            # Paddock points are manual.
            cool_pt, cool_ev = 0, "Manual check 10 minutes before the off."
            settled_pt, settled_ev = 0, "Manual check 10 minutes before the off."

            runner = {
                "id": str(ride.get("ride_reference", {}).get("id", f"{summary.get('race_summary_reference', {}).get('id')}-{ride.get('cloth_number')}")),
                "name": horse.get("name") or "Unknown",
                "cloth": ride.get("cloth_number"),
                "draw": ride.get("draw_number") or 0,
                "status": status,
                "trainer": trainer,
                "jockey": jockey,
                "age": horse.get("age"),
                "sex": ((horse.get("sex") or {}).get("type") or "").upper(),
                "or": or_rating,
                "weight": weight,
                "weightLbs": weight_lbs,
                "headgear": [
                    {"symbol": h.get("symbol"), "name": h.get("name"), "count": h.get("count")}
                    for h in headgear
                ],
                "stars": ride.get("timeform_stars") or 0,
                "odds": odds,
                "oddsDec": odds_dec,
                "form": form_text,
                "days": days,
                "comment": ride.get("commentary") or "",
                "insights": insights,
                "style": style,
                "previous": [
                    {
                        "date": r.get("date"),
                        "course": r.get("course_name"),
                        "distance": r.get("distance"),
                        "pos": r.get("position"),
                        "going": normal_going(r.get("going")),
                        "desc": (r.get("ride_description") or "")[:220],
                    }
                    for r in previous[:5]
                ],
                "auto": {
                    "form": {"points": form_pt, "evidence": form_ev},
                    "track": {"points": track_pt, "evidence": track_ev},
                    "ground": {"points": ground_pt, "evidence": ground_ev},
                    "weight": {"points": weight_pt, "evidence": weight_ev},
                    "stable": {"points": stable_pt, "evidence": stable_ev},
                    "jockey": {"points": jockey_pt, "evidence": jockey_ev},
                    "routine": {"points": routine_pt, "evidence": routine_ev},
                    "pace": {"points": pace_pt, "evidence": pace_ev},
                    "air": {"points": air_pt, "evidence": air_ev},
                    "gear": {"points": gear_pt, "evidence": gear_ev},
                    "cool": {"points": cool_pt, "evidence": cool_ev},
                    "settled": {"points": settled_pt, "evidence": settled_ev},
                },
            }
            runners.append(runner)

        # Field-level weight/rating scoring.
        rated = [r for r in runners if r["or"] and r["weightLbs"]]
        median_or = sorted(r["or"] for r in rated)[len(rated) // 2] if rated else None
        offsets = sorted(r["weightLbs"] - r["or"] for r in rated)
        median_offset = offsets[len(offsets) // 2] if offsets else None
        for r in runners:
            if r["or"] and r["weightLbs"] and median_or is not None and median_offset is not None:
                offset = r["weightLbs"] - r["or"]
                if summary.get("has_handicap"):
                    fair = (offset <= median_offset - 1 and r["or"] >= median_or) or (
                        offset <= median_offset and r["or"] >= median_or + 2
                    )
                    r["auto"]["weight"] = {
                        "points": 1 if fair else 0,
                        "evidence": (
                            f"OR {r['or']}, carries {r['weight']} ({r['weightLbs']}lb). "
                            f"Weight-for-rating {offset} vs field median {median_offset}; "
                            f"OR vs median {median_or}. "
                            + ("Fair/well-treated." if fair else "Not ahead of the field on both counts.")
                        ),
                    }
                else:
                    fair = r["or"] >= median_or
                    r["auto"]["weight"] = {
                        "points": 1 if fair else 0,
                        "evidence": (
                            f"OR {r['or']} vs field median {median_or} in a non-handicap. "
                            + ("Above-median class." if fair else "Below-median class.")
                        ),
                    }
            elif "AHEAD_OF_THE_HANDICAPPER" in r["insights"]:
                r["auto"]["weight"] = {
                    "points": 1,
                    "evidence": "No OR/weight pair; Sporting Life flags ahead of the handicapper.",
                }
            elif not r["or"] and r["stars"] >= 4:
                r["auto"]["weight"] = {
                    "points": 1,
                    "evidence": f"No OR; Timeform {r['stars']}* — top-rated class proxy.",
                }
            elif not r["or"]:
                r["auto"]["weight"] = {
                    "points": 0,
                    "evidence": "No OR/weight pair; no claim data; not a top Timeform rating.",
                }

        # Race shape.
        front_count = sum(1 for r in runners if r["style"] == "front")
        prom_count = sum(1 for r in runners if r["style"] == "prominent")
        hold_count = sum(1 for r in runners if r["style"] == "hold-up")
        if front_count >= 4:
            pace_label = "Contested early pace"
        elif front_count <= 1:
            pace_label = "Modest early pace"
        else:
            pace_label = "Balanced early pace"

        for r in runners:
            style = r["style"]
            if style == "front":
                if front_count == 0:
                    r["auto"]["pace"] = {
                        "points": 1,
                        "evidence": f"Front-runner; no other confirmed front-runner in the field — uncontested lead likely.",
                    }
                elif front_count == 1 and field_size <= 10:
                    r["auto"]["pace"] = {
                        "points": 1,
                        "evidence": f"Front-runner; only one pace rival in a {field_size}-runner field — can control it.",
                    }
                elif field_size <= 8:
                    r["auto"]["pace"] = {
                        "points": 1,
                        "evidence": f"Front-runner in an {field_size}-runner field — can control it.",
                    }
                else:
                    r["auto"]["pace"] = {
                        "points": 0,
                        "evidence": f"Front-runner in a {field_size}-runner field with {front_count} pace rivals — competition for the lead.",
                    }
            elif style == "prominent":
                if front_count == 0 and field_size <= 12:
                    r["auto"]["pace"] = {
                        "points": 1,
                        "evidence": f"Prominent racer; no confirmed front-runner in a {field_size}-runner field — can sit handy.",
                    }
                elif field_size <= 8:
                    r["auto"]["pace"] = {
                        "points": 1,
                        "evidence": f"Prominent racer in an {field_size}-runner field — good position.",
                    }
                else:
                    r["auto"]["pace"] = {
                        "points": 0,
                        "evidence": f"Prominent racer in a {field_size}-runner field with {front_count} pace rivals — may be caught wide.",
                    }
            elif style == "hold-up":
                if front_count >= 4:
                    r["auto"]["pace"] = {
                        "points": 1,
                        "evidence": f"Hold-up horse; {front_count} front-runners — strong pace to close into.",
                    }
                elif field_size >= 16:
                    r["auto"]["pace"] = {
                        "points": 1,
                        "evidence": f"Hold-up horse in a {field_size}-runner field — cover and a target.",
                    }
                else:
                    r["auto"]["pace"] = {
                        "points": 0,
                        "evidence": f"Hold-up horse; only {front_count} front-runner(s) and {field_size} runners — slow pace likely.",
                    }
            else:
                if field_size <= 8:
                    r["auto"]["pace"] = {
                        "points": 1,
                        "evidence": f"Neutral/unclassified style in a {field_size}-runner field — no obvious tactical disadvantage.",
                    }
                else:
                    r["auto"]["pace"] = {
                        "points": 0,
                        "evidence": f"Neutral/unclassified style in a {field_size}-runner field — no clear tactical edge.",
                    }

            draw = r["draw"] or 0
            if draw:
                threshold = max(5, math.ceil(field_size * 0.35))
                if draw <= threshold:
                    r["auto"]["air"] = {
                        "points": 1,
                        "evidence": f"Draw {draw} of {field_size}; inside third (threshold {threshold}) — clean-air slot.",
                    }
                else:
                    r["auto"]["air"] = {
                        "points": 0,
                        "evidence": f"Draw {draw} of {field_size}; outside third (threshold {threshold}) — traffic risk.",
                    }
            else:
                if field_size <= 8:
                    r["auto"]["air"] = {
                        "points": 1,
                        "evidence": f"No draw (jumps); {field_size}-runner field — enough space.",
                    }
                elif style in {"front", "prominent"} and field_size <= 12:
                    r["auto"]["air"] = {
                        "points": 1,
                        "evidence": f"No draw (jumps); front/prominent style can get clean air in a {field_size}-runner field.",
                    }
                else:
                    r["auto"]["air"] = {
                        "points": 0,
                        "evidence": f"No draw (jumps); hold-up/neutral in a {field_size}-runner field — crowding risk.",
                    }

            paper = sum(r["auto"][key]["points"] for key, _, _, _ in CRITERIA)
            r["paper"] = paper
            r["paddock"] = 0
            r["total"] = paper

        runners.sort(
            key=lambda r: (
                -r["total"],
                -r["stars"],
                r["oddsDec"] if r["oddsDec"] is not None else 999,
                r["cloth"] or 99,
            )
        )
        for rank, r in enumerate(runners, 1):
            r["rank"] = rank
            r["medal"] = {1: "gold", 2: "silver", 3: "bronze"}.get(rank)

        races.append(
            {
                "id": str(summary.get("race_summary_reference", {}).get("id", "")),
                "meeting": meeting_name,
                "country": country,
                "countryLong": country_long,
                "uk": is_uk,
                "time": summary.get("time"),
                "name": race_name,
                "class": summary.get("race_class"),
                "distance": distance,
                "surface": ((summary.get("course_surface") or {}).get("surface") or "").title(),
                "age": summary.get("age"),
                "going": going_display,
                "goingRaw": meeting_going.get(meeting_name),
                "goingOptions": going_opts,
                "fieldSize": len(runners),
                "hasHandicap": bool(summary.get("has_handicap")),
                "verdict": summary.get("verdict_text") or "",
                "paceLabel": pace_label,
                "frontCount": front_count,
                "promCount": prom_count,
                "holdCount": hold_count,
                "runners": runners,
            }
        )

    races.sort(key=lambda r: (r["time"] or "", r["meeting"]))
    meetings = []
    for name in sorted({r["meeting"] for r in races}, key=lambda n: min(x["time"] for x in races if x["meeting"] == n)):
        sample = next(r for r in races if r["meeting"] == name)
        meetings.append(
            {
                "name": name,
                "country": sample["country"],
                "countryLong": next((r.get("countryLong") for r in races if r["meeting"] == name), ""),
                "uk": sample["uk"],
                "going": sample["going"],
                "goingRaw": sample["goingRaw"],
                "races": sum(1 for r in races if r["meeting"] == name),
                "runners": sum(r["fieldSize"] for r in races if r["meeting"] == name),
            }
        )

    uk_races = [r for r in races if r["uk"]]
    all_runners = [x for r in races for x in r["runners"]]
    uk_runners = [x for r in uk_races for x in r["runners"]]
    qualifiers = [x for x in all_runners if x["paper"] >= 6]

    return {
        "date": day,
        "generated": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": "Sporting Life racecards (cached) + local results store",
        "sourceNote": "Cards cached from Sporting Life on the morning of the meeting; going from the meeting summary. Dundalk is included but filtered out of the UK view by default.",
        "thresholds": {"shortlist": 6, "back": 8},
        "sectionMax": SECTION_MAX,
        "criteria": [{"key": k, "section": s, "label": l, "short": sh} for k, s, l, sh in CRITERIA],
        "meetings": meetings,
        "races": races,
        "stats": {
            "races": len(races),
            "ukRaces": len(uk_races),
            "runners": len(all_runners),
            "ukRunners": len(uk_runners),
            "qualifiers": len(qualifiers),
            "historyDays": history["settled_days"],
        },
    }


def main():
    data = build(TODAY)
    out_json = ROOT / "data" / f"races-{TODAY}.json"
    out_json.write_text(json.dumps(data, indent=1), encoding="utf-8")
    out_js = ROOT / "data" / f"races-{TODAY}.js"
    out_js.write_text(
        "window.FRAMED_DATA = " + json.dumps(data, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    latest = ROOT / "data" / "latest.js"
    latest.write_text(
        "window.FRAMED_DATA = " + json.dumps(data, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_json} ({out_json.stat().st_size/1024:.0f} KB)")
    print(f"Wrote {out_js} ({out_js.stat().st_size/1024:.0f} KB)")
    print(
        f"{data['stats']['races']} races, {data['stats']['runners']} runners "
        f"({data['stats']['ukRaces']} UK races, {data['stats']['ukRunners']} UK runners); "
        f"{data['stats']['qualifiers']} paper qualifiers."
    )


if __name__ == "__main__":
    main()
