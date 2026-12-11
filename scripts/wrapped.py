"""Builds site/wrapped.json: a "Wrapped" recap for every finished month, year and NIU semester.

generate_stats.py calls build_wrapped() on every run, so all past periods are always rebuilt from
the full commit history (that's how older months got their Wrapped retroactively), and a new period
appears the day after it ends. Periods that haven't ended yet are left out.

Word dates come from two places: the commit history (every word added after BASELINE_DATE), and
Word_Dates.json, made by the bot's !scanhistory command from the Discord channel's message history
(for older words). Words with no date from either count as "already there" before the first dated day,
and the first month, semester and year after that day are marked partial.

NIU semester dates come from NIU's official undergraduate academic calendar (full-semester dates,
first day of classes through the last day of finals). ADD NEW SEMESTERS HERE each year once NIU
publishes them: a semester without dates simply gets no Wrapped.
"""

import re
from collections import Counter
from datetime import date, datetime, timedelta

NIU_SEMESTERS = [
    # (id, label, first day, last day)
    ("fall-2025", "Fall 2025", "2025-08-25", "2025-12-13"),
    ("spring-2026", "Spring 2026", "2026-01-12", "2026-05-08"),
    ("summer-2026", "Summer 2026", "2026-06-15", "2026-08-09"),
    ("fall-2026", "Fall 2026", "2026-08-24", "2026-12-12"),
    ("spring-2027", "Spring 2027", "2027-01-11", "2027-05-07"),
    ("summer-2027", "Summer 2027", "2027-06-14", "2027-08-08"),
]

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _d(s):
    return date.fromisoformat(s)


def _periods(first_day, today):
    """Every finished month, year and semester that overlaps the dated history."""
    out = []
    # months
    y, m = first_day.year, first_day.month
    while True:
        start = date(y, m, 1)
        end = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        if end >= today:
            break
        out.append({"id": f"month-{y}-{m:02d}", "kind": "month", "label": f"{MONTHS[m - 1]} {y}",
                    "start": start, "end": end})
        y, m = y + (m == 12), m % 12 + 1
    # years
    for y in range(first_day.year, today.year + 1):
        start, end = date(y, 1, 1), date(y, 12, 31)
        if end < today:
            out.append({"id": f"year-{y}", "kind": "year", "label": str(y), "start": start, "end": end})
    # semesters
    for sid, label, s, e in NIU_SEMESTERS:
        start, end = _d(s), _d(e)
        if end < today and end >= first_day:
            out.append({"id": sid, "kind": "semester", "label": label, "start": start, "end": end})
    return out


def _streak(days):
    """Longest run of back-to-back days in a set of dates. Returns (length, first day, last day)."""
    best = (0, None, None)
    for d in sorted(days):
        if d - timedelta(days=1) in days:
            continue
        n, e = 1, d
        while e + timedelta(days=1) in days:
            e += timedelta(days=1)
            n += 1
        if n > best[0]:
            best = (n, d, e)
    return best


def _letters(term):
    return len(re.sub(r"[^A-Za-z]", "", term))


def build_wrapped(adds, raw_rows, commits, total_entries, baseline_date, categories, to_central, word_dates=None):
    """adds: [{"date": "YYYY-MM-DD", "term": str, "timestamp": iso}] for words still in the dictionary.
    raw_rows: parsed entries (term, sections, etymology, primary).
    commits: GitHub commit list (for zoog adds and removals).
    categories: [{"name": ..., "words": [...]}] from site/categories.json.
    to_central: turns a commit timestamp into a Central-time datetime.
    word_dates: {"term": {"timestamp": iso}} from Word_Dates.json, used for words added before the baseline."""
    today = datetime.now(to_central("2000-01-01T00:00:00Z").tzinfo).date()
    entry = {}
    for r in raw_rows:
        entry.setdefault(r["term"].strip().lower(), r)

    dated, seen = [], set()
    for a in adds:   # words added after the baseline: the commit date is exact
        if a["date"] > baseline_date:
            dt = to_central(a["timestamp"])
            dated.append({"term": a["term"], "day": dt.date(), "hour": dt.hour, "ts": a["timestamp"]})
            seen.add(a["term"].strip().lower())
    current = {r["term"].strip().lower() for r in raw_rows if r.get("primary")}
    for term, info in (word_dates or {}).items():   # older words: dates found in the Discord channel
        if term.strip().lower() in seen or term.strip().lower() not in current or not info.get("timestamp"):
            continue
        dt = to_central(info["timestamp"])
        dated.append({"term": term, "day": dt.date(), "hour": dt.hour, "ts": info["timestamp"]})
        seen.add(term.strip().lower())
    dated.sort(key=lambda a: a["ts"])
    if not dated:
        return {"generated": today.isoformat(), "periods": []}
    first_day = dated[0]["day"]
    before_baseline = total_entries - len(dated)   # words that were already there when dates begin

    zoog_events = []
    for c in commits:
        msg = c["commit"]["message"]
        day = _d(to_central(c["commit"]["author"]["date"]).strftime("%Y-%m-%d"))
        if msg.startswith("Add to Zoogliography:"):
            zoog_events.append(("added", day))
        elif msg.startswith(("Remove from Zoogliography:", "De-zoog coined word:")):
            zoog_events.append(("removed", day))

    former_zoog_day = {}
    coined_day = {a["term"].strip().lower(): a["day"] for a in dated}
    for c in categories:
        if c["name"] != "Former Zoogs":
            continue
        for w in c.get("words", []):
            info = next((v for k, v in (word_dates or {}).items() if k.lower() == w.lower()), {})
            if info.get("defined"):
                former_zoog_day[w] = to_central(info["defined"]).date()
            elif w.strip().lower() in coined_day:
                former_zoog_day[w] = coined_day[w.strip().lower()]

    cat_of = {}
    for c in categories:
        for w in c.get("words", []):
            cat_of.setdefault(w.lower(), []).append(c["name"])

    results = []
    by_kind_prev = {}
    for p in _periods(first_day, today):
        start, end = p["start"], p["end"]
        words = [a for a in dated if start <= a["day"] <= end]
        days = Counter(a["day"] for a in words)
        stats = {"words": len(words)}
        if words:
            busiest_day, busiest_n = max(days.items(), key=lambda kv: (kv[1], -kv[0].toordinal()))
            weekday = Counter(WEEKDAYS[a["day"].weekday()] for a in words).most_common(1)[0]
            hour = Counter(a["hour"] for a in words).most_common(1)[0]
            streak = _streak(set(days))
            longest = max(words, key=lambda a: (_letters(a["term"]), a["ts"]))
            shortest = min(words, key=lambda a: (_letters(a["term"]) or 99, a["ts"]))
            pos = Counter()
            longest_def = (0, None)
            with_ety = 0
            letters = Counter()
            cats = Counter()
            for a in words:
                e = entry.get(a["term"].strip().lower())
                first = re.sub(r"[^A-Za-z0-9]", "", a["term"])[:1].upper()
                if first:
                    letters["#" if first.isdigit() else first] += 1
                for name in cat_of.get(a["term"].lower(), []):
                    if name != "Former Zoogs":   # shown on its own card instead
                        cats[name] += 1
                if not e:
                    continue
                if e.get("etymology"):
                    with_ety += 1
                for sec in e.get("sections") or []:
                    if sec.get("pos"):
                        pos[sec["pos"]] += 1
                    for d in sec.get("defs") or []:
                        n = len((d.get("text") or "").split())
                        if n > longest_def[0]:
                            longest_def = (n, a["term"])
            stats.update({
                "active_days": len(days),
                "total_days": (end - max(start, first_day)).days + 1,
                "busiest_day": {"date": busiest_day.isoformat(), "count": busiest_n,
                                "terms": [a["term"] for a in words if a["day"] == busiest_day]},
                "busiest_weekday": {"name": weekday[0], "count": weekday[1]},
                "busiest_hour": {"hour": hour[0], "count": hour[1]},
                "longest_streak": {"days": streak[0], "from": streak[1].isoformat(), "to": streak[2].isoformat()},
                "first_word": words[0]["term"],
                "last_word": words[-1]["term"],
                "longest_word": {"term": longest["term"], "letters": _letters(longest["term"])},
                "shortest_word": {"term": shortest["term"], "letters": _letters(shortest["term"])},
                "longest_definition": {"term": longest_def[1], "words": longest_def[0]} if longest_def[1] else None,
                "parts_of_speech": pos.most_common(5),
                "top_letter": letters.most_common(1)[0] if letters else None,
                "top_categories": cats.most_common(3),
                "with_etymology": with_ety,
                "terms": [a["term"] for a in words],

            })
        size_start = before_baseline + sum(1 for a in dated if a["day"] < start)
        size_end = size_start + len(words)
        stats["size_start"], stats["size_end"] = size_start, size_end
        stats["milestones"] = [m for m in range(100, size_end + 1, 100) if m > size_start]
        # former zoogs that got their definition this period (by their "defined" date when known,
        # otherwise the date they were added to the dictionary)
        stats["former_zoogs"] = [t for t, d in former_zoog_day.items() if start <= d <= end]
        stats["zoogs_added"] = sum(1 for kind, d in zoog_events if kind == "added" and start <= d <= end)
        stats["zoogs_removed"] = sum(1 for kind, d in zoog_events if kind == "removed" and start <= d <= end)
        prev = by_kind_prev.get(p["kind"])
        if prev is not None and prev["stats"]["words"]:
            stats["change_vs_previous"] = {"label": prev["label"],
                                           "percent": round((len(words) - prev["stats"]["words"]) * 100 / prev["stats"]["words"])}
        result = {"id": p["id"], "kind": p["kind"], "label": p["label"],
                  "start": start.isoformat(), "end": end.isoformat(),
                  "partial_from": first_day.isoformat() if start < first_day else None,
                  "stats": stats}
        by_kind_prev[p["kind"]] = result   # compared with the previous month / year / semester
        results.append(result)
    results.sort(key=lambda r: r["end"], reverse=True)
    return {"generated": today.isoformat(), "periods": results}
