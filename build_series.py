"""
Build hltv_<format>_1star_vrs.csv (bo3 or bo5) from saved match data.

The input (data/raw/hltv_<format>_dump.json, not included in this repository) holds:
  results   1-star matches of that format back to 2024-01-02
            (id, unix time, teams, winner, event, format, link)
  rankings  the daily Valve ranking for each day before a match day:
            date -> teams [name, team_id, points, rank, player_ids]
  lineups   for matches where a team has two rosters ranked under the same name:
            match_id -> [[team name, team_id, player_ids], ...]

Steps:
  1. Keep matches from 2024-01-02 on (HLTV's daily VRS starts 2024-01-01), drop showmatches.
  2. For each match day D, look up both teams' points on day D-1 (data/vrs_prev_day_<format>.csv).
     If a name has two ranked rosters, pick the one sharing at least 3 of 5 players with the
     lineup that played; otherwise the team counts as unranked.
  3. Run add_vrs.py (same-day updates with vrs_match.py, win probability).
  4. Drop matches where a team has no VRS points.

Usage:
    python3 build_series.py bo3
    python3 build_series.py bo5
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIRST_MATCH_DAY = "2024-01-02"
SHOWMATCH = re.compile(r"show ?match|all[- ]?star|exhibition|charity|celebrity", re.I)
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def prev_day(iso: str) -> str:
    return (date.fromisoformat(iso) - timedelta(days=1)).isoformat()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("format", choices=["bo3", "bo5"])
    fmt = p.parse_args().format
    dump_path = HERE / "data" / "raw" / f"hltv_{fmt}_dump.json"
    out = HERE / f"hltv_{fmt}_1star_vrs.csv"
    lookup_path = HERE / "data" / f"vrs_prev_day_{fmt}.csv"

    dump = json.loads(dump_path.read_text(encoding="utf-8"))
    rankings, lineups = dump["rankings"], dump["lineups"]

    # 1. matches ---------------------------------------------------------------------------
    seen, rows, showmatches = set(), [], []
    for r in dump["results"]:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        dt = datetime.fromtimestamp(r["unix"], tz=timezone.utc)
        day = dt.strftime("%Y-%m-%d")
        if day < FIRST_MATCH_DAY:
            continue
        assert r["fmt"] == fmt, r
        assert r["w"] in (1, 2) and r["t1"] != r["t2"], r
        assert (int(r["s1"]) > int(r["s2"])) == (r["w"] == 1), r
        if SHOWMATCH.search(f"{r['event']} {r['t1']} {r['t2']}"):
            showmatches.append(r)
            continue
        winner, loser = (r["t1"], r["t2"]) if r["w"] == 1 else (r["t2"], r["t1"])
        rows.append({"match_id": r["id"], "date_utc": day, "time_utc": dt.strftime("%H:%M"),
                     "team1": r["t1"], "team2": r["t2"], "winner": winner, "loser": loser,
                     "match_url": "https://www.hltv.org" + r["href"], "_unix": r["unix"]})

    # 2. VRS lookup for day D-1 ----------------------------------------------------------------
    for vd, page in rankings.items():
        y, m, d = map(int, vd.split("-"))
        if f"{MONTHS[m - 1]} {d}" not in page["headline"] or str(y) not in page["headline"]:
            raise SystemExit(f"Ranking page for {vd} has headline {page['headline']!r}")

    first_match = {}  # (vrs_date, team) -> earliest match that day with that team
    for r in sorted(rows, key=lambda r: (r["_unix"], int(r["match_id"]))):
        for side in ("team1", "team2"):
            first_match.setdefault((prev_day(r["date_utc"]), r[side]), r)

    lookup, notes = {}, defaultdict(int)
    for (vd, team), m in sorted(first_match.items()):
        if vd not in rankings:
            raise SystemExit(f"Missing ranking page for {vd}")
        entries = [t for t in rankings[vd]["teams"] if t[0] == team]
        if not entries:
            lookup[(vd, team)] = ("", "not in ranking")
        elif len(entries) == 1:
            lookup[(vd, team)] = (str(entries[0][2]), "")
        else:
            lu = lineups.get(m["match_id"])
            if not lu:
                raise SystemExit(f"No lineup for match {m['match_id']} ({team})")
            mine = [l for l in lu if l[0] == team] or [lu[0 if m["team1"] == team else 1]]
            played = set(mine[0][2].split(","))
            overlap = [len(played & set(e[4].split(","))) for e in entries]
            best = max(overlap)
            if best >= 3 and overlap.count(best) == 1:
                pick = entries[overlap.index(best)]
                lookup[(vd, team)] = (str(pick[2]), "two rosters ranked under this name; "
                                      f"picked the one that played (lineup match {best}/5)")
            else:
                lookup[(vd, team)] = ("", "mixed roster (under 3 of 5 players from any ranked roster)")
        notes[lookup[(vd, team)][1].split(";")[0] or "found"] += 1

    lookup_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lookup_path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["vrs_date", "team", "vrs_points", "note"])
        for (vd, team), (pts, note) in sorted(lookup.items()):
            w.writerow([vd, team, pts, note])

    fields = ["match_id", "date_utc", "time_utc", "team1", "team2", "winner", "loser", "match_url"]
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    # 3. same-day updates + win probability ------------------------------------------------------
    subprocess.run([sys.executable, str(HERE / "add_vrs.py"), "--matches", str(out), "--vrs", str(lookup_path)],
                   check=True)

    # 4. drop matches where a team has no VRS points ----------------------------------------------
    with open(out, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        out_fields, done = reader.fieldnames, list(reader)
    missing = [r for r in done if not r["team1_vrs"] or not r["team2_vrs"]]
    keep = [r for r in done if r["team1_vrs"] and r["team2_vrs"]]
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=out_fields)
        w.writeheader()
        w.writerows(keep)

    print(f"\n{fmt.upper()} matches from {FIRST_MATCH_DAY}: {len(rows) + len(showmatches)}")
    print(f"  showmatches removed: {len(showmatches)} {[(r['t1'], r['t2'], r['event']) for r in showmatches]}")
    print(f"  team-day lookups: {dict(notes)}")
    print(f"  removed, a team without VRS: {len(missing)} "
          f"{[(r['date_utc'], r['team1'], r['team2']) for r in missing] if len(missing) <= 10 else ''}")
    print(f"  kept: {len(keep)} -> {out.name}")


if __name__ == "__main__":
    main()
