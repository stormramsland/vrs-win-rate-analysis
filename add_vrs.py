"""
Add each team's VRS points before the match to a match CSV (default hltv_bo1_1star_vrs.csv;
build_series.py runs it on the BO3 and BO5 files with --matches and --vrs).

Rules:
  - A match played on day D uses HLTV's Valve ranking for day D-1 (that page already
    includes every match played on D-1). Days are UTC dates.
  - If a team plays more than once on the same day, its first match uses the D-1 points,
    and each later match that day starts from the points after its previous match,
    computed with update_ratings() from vrs-swiss-monte-carlo/vrs_match.py.
  - Matches are processed oldest -> newest.
  - HLTV's daily rankings start on 2024-01-01, so matches before 2024-01-02 get no points.
    Teams missing from the D-1 ranking get no points, and a match where either team has
    no points can't update the other team's points.
  - team1_vrs_win_prob is the VRS model's chance that team1 beats team2, from
    expected_win_probability() in vrs_match.py (raw model, no calibration).

Input:  hltv_bo1_1star_vrs.csv, data/vrs_prev_day.csv (vrs_date,team,vrs_points,note)
Output: the VRS columns are written back into hltv_bo1_1star_vrs.csv (re-running replaces them)

Usage:
    python3 add_vrs.py [--vrs-repo ../vrs-swiss-monte-carlo]
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIRST_VRS_DAY = "2024-01-01"
# sibling folder with vrs_match.py; the old project name is still accepted
VRS_REPO_NAMES = ("vrs-swiss-monte-carlo", "cs2-vrs-swiss-monte-carlo")
NEW_FIELDS = ["vrs_date", "team1_vrs", "team2_vrs", "team1_vrs_win_prob",
              "team1_vrs_same_day_updates", "team2_vrs_same_day_updates"]


def prev_day(iso: str) -> str:
    return (date.fromisoformat(iso) - timedelta(days=1)).isoformat()


def default_vrs_repo() -> Path:
    for name in VRS_REPO_NAMES:
        if (HERE.parent / name / "src").is_dir():
            return HERE.parent / name
    return HERE.parent / VRS_REPO_NAMES[0]


def fmt(v: float | None) -> str:
    if v is None:
        return ""
    return f"{v:.1f}".rstrip("0").rstrip(".")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--matches", default=HERE / "hltv_bo1_1star_vrs.csv", type=Path)
    p.add_argument("--vrs", default=HERE / "data" / "vrs_prev_day.csv", type=Path)
    p.add_argument("--out", default=None, type=Path, help="Default: overwrite --matches")
    p.add_argument("--vrs-repo", default=default_vrs_repo(), type=Path,
                   help="Path to the vrs-swiss-monte-carlo project (for vrs_match.py; "
                        "default: ../vrs-swiss-monte-carlo)")
    args = p.parse_args()

    sys.path.insert(0, str(args.vrs_repo / "src"))
    from cs2_vrs_swiss.vrs_match import expected_win_probability, update_ratings  # noqa: E402

    with open(args.matches, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fields = [c for c in reader.fieldnames if c not in NEW_FIELDS]  # drop columns from an earlier run
        matches = list(reader)
    out_path = args.out or args.matches

    base: dict[tuple[str, str], float | None] = {}
    with open(args.vrs, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            base[(r["vrs_date"], r["team"])] = float(r["vrs_points"]) if r["vrs_points"] else None

    # running points within a day: (date, team) -> points after that team's latest match today
    running: dict[tuple[str, str], float | None] = {}
    updates_today: dict[tuple[str, str], int] = {}
    stats = {"no_vrs_era": 0, "both": 0, "one_missing": 0, "both_missing": 0, "same_day_updated": 0}

    # oldest -> newest; match_id breaks ties for identical timestamps
    order = sorted(range(len(matches)),
                   key=lambda i: (matches[i]["date_utc"], matches[i]["time_utc"], int(matches[i]["match_id"])))
    out_extra: dict[int, dict[str, str]] = {}

    for i in order:
        m = matches[i]
        day = m["date_utc"]
        vrs_date = prev_day(day)
        if vrs_date < FIRST_VRS_DAY:
            stats["no_vrs_era"] += 1
            out_extra[i] = {k: "" for k in NEW_FIELDS}
            continue

        pts, n_upd = {}, {}
        for side in ("team1", "team2"):
            team = m[side]
            key = (day, team)
            if key in running:
                pts[side] = running[key]
            else:
                if (vrs_date, team) not in base:
                    raise SystemExit(f"No VRS lookup row for {vrs_date} / {team} (match {m['match_id']})")
                pts[side] = base[(vrs_date, team)]
            n_upd[side] = updates_today.get(key, 0)

        known = [pts["team1"] is not None, pts["team2"] is not None]
        # VRS model's chance that team1 beats team2 (uncalibrated, from vrs_match.py)
        win_prob = expected_win_probability(pts["team1"], pts["team2"]) if all(known) else None

        out_extra[i] = {
            "vrs_date": vrs_date,
            "team1_vrs": fmt(pts["team1"]),
            "team2_vrs": fmt(pts["team2"]),
            "team1_vrs_win_prob": "" if win_prob is None else f"{win_prob:.4f}",
            "team1_vrs_same_day_updates": str(n_upd["team1"]),
            "team2_vrs_same_day_updates": str(n_upd["team2"]),
        }
        if n_upd["team1"] or n_upd["team2"]:
            stats["same_day_updated"] += 1

        stats["both" if all(known) else "both_missing" if not any(known) else "one_missing"] += 1

        if m["winner"] not in (m["team1"], m["team2"]) or m["team1"] == m["team2"]:
            raise SystemExit(f"Can't tell the winner of match {m['match_id']}")
        winner_side = "team1" if m["winner"] == m["team1"] else "team2"
        loser_side = "team2" if winner_side == "team1" else "team1"
        if all(known):
            new_w, new_l = update_ratings(pts[winner_side], pts[loser_side])
            for side, new in ((winner_side, new_w), (loser_side, new_l)):
                key = (day, m[side])
                running[key] = new
                updates_today[key] = updates_today.get(key, 0) + 1
        else:
            # can't compute an update without both ratings: carry the points unchanged
            for side in ("team1", "team2"):
                running[(day, m[side])] = pts[side]

    with open(out_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields + NEW_FIELDS, extrasaction="ignore")
        w.writeheader()
        for i, m in enumerate(matches):
            w.writerow({**m, **out_extra[i]})

    print(f"Wrote {out_path.name}: {len(matches)} matches")
    print(f"  played on or before {FIRST_VRS_DAY} (no VRS data): {stats['no_vrs_era']}")
    print(f"  both teams have points:   {stats['both']}")
    print(f"  one team missing points:  {stats['one_missing']}")
    print(f"  both teams missing:       {stats['both_missing']}")
    print(f"  matches using same-day updated points: {stats['same_day_updated']}")


if __name__ == "__main__":
    main()
