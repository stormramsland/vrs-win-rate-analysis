# How well do VRS points predict BO1, BO3 and BO5 matches?

Valve's Regional Standings (VRS) give every CS2 team a points rating, and the gap between two
teams' points implies a win probability. Valve checked that probability against real results
in the [readme of their standings model](https://github.com/ValveSoftware/counter-strike_regional_standings)
("Evaluating the Model") and found `observed = 0.7986 × expected + 0.126`: favourites win less
often than the model says.

This project repeats Valve's check separately for **best-of-one, best-of-three and best-of-five**
matches: 3,498 matches rated 1 star or more on HLTV.org, from January 2024 to November 2026.

> **Not betting advice.** This is a hobby analysis of a public ranking model. The numbers
> describe how VRS points relate to past results; they are not predictions or recommendations.
> Gambling involves risk of loss; only bet what you can afford to lose, and check that betting
> is legal where you live.

> **Built with AI.** The code, analysis and documentation in this project were written by
> [Claude Code](https://claude.com/claude-code) (Anthropic's Claude), working from my
> instructions: I chose what to build, picked the data sources and the method, and reviewed
> the results. The VRS rating update and win probability come from the port of Valve's
> open-source standings model in cs2-vrs-swiss-monte-carlo, which was checked against it.

## Findings

| Format | Matches | Fitted line (observed vs. expected) | R² |
|---|---:|---|---:|
| **BO1** | 622 | y = 0.4717x + 0.276 | 0.88 |
| **BO3** | 2,798 | y = 0.6089x + 0.211 | 0.96 |
| **BO5** | 78 | y = 0.8559x + 0.093 | 0.74 |
| Valve's check (all matches) | | y = 0.7986x + 0.126 | |

A perfectly calibrated model would give y = x (slope 1, intercept 0). The lower the slope,
the more the model overrates favourites.

1. **VRS is overconfident in BO1 and BO3, and much more so in BO1.** In BO1 the slope is
   0.47, far below Valve's 0.80. On average the model gave the favourite an 82% chance in
   these BO1s, but favourites won 66%.
2. **BO3 is better calibrated than BO1 but still flatter than Valve's line.** The slope is
   0.61, with a very good fit (R² 0.96; every bin holds 237 or more team-sides). The model
   gave favourites 77% on average; they won 66.5%.
3. **BO5 can't be judged yet.** 78 matches spread over 20 bins leaves some bins with a single
   team-side. The unweighted slope is 0.86, and weighting bins by size gives 1.00. Favourites
   were given 66.5% and won 66.7%, so there is no sign of overconfidence, but the sample is
   too small to confirm it.

| BO1 | BO3 | BO5 |
|:---:|:---:|:---:|
| ![BO1](results/expected_vs_observed_bo1.png) | ![BO3](results/expected_vs_observed_bo3.png) | ![BO5](results/expected_vs_observed_bo5.png) |

## What it means in practice

Because every match is counted from both sides, each fitted line reaches 50% observed at
x = 0.475 on the bin-start axis, which is the bin centred on 50% expected. Measured from bin
centres instead of bin starts, every line therefore reads

    real win chance ≈ 50% + slope × (VRS win chance − 50%)

so the slope is a ready-made **calibration factor**: it shrinks the VRS win chance towards 50%.

| VRS says the favourite wins | BO1 (×0.47) | BO3 (×0.61) | BO5 (×0.86) | Valve's slope (×0.80) |
|---:|---:|---:|---:|---:|
| 60% | 55% | 56% | 59% | 58% |
| 70% | 59% | 62% | 67% | 66% |
| 80% | 64% | 68% | 76% | 74% |
| 90% | 69% | 74% | 84% | 82% |

- **Don't read VRS probabilities at face value, least of all in BO1.** A team VRS gives 90%
  wins a BO1 about 69% of the time, not 90%. A single map is much more random than a series,
  and VRS points don't account for that.
- **Use a different calibration per format.** One factor for all matches (like Valve's 0.80)
  still overrates favourites in BO1 and BO3. For a simulation such as
  [cs2-vrs-swiss-monte-carlo](https://github.com/stormramsland/cs2-vrs-swiss-monte-carlo),
  that means a calibration slope of about 0.47 for BO1 matches and 0.61 for BO3. Major Swiss
  stages mix the two (BO1 for most rounds, BO3 for matches that decide advancement or
  elimination), so one value for the whole stage is a compromise.
- **If you compare VRS probabilities with bookmaker odds**, the raw model will find "value" on
  BO1 favourites that mostly isn't there. Calibrate first.
- **The model still ranks teams well.** In every format, a higher VRS chance means a higher
  real win rate (R² 0.88–0.96 for BO1 and BO3). The problem is the size of the probabilities,
  not their order.

## Method

1. **Matches.** Match results rated 1 star or more on HLTV.org, split by series format
   (BO1, BO3, BO5), as of 27 November 2026.
   - **Kept:** matches from 2024-01-02 on, because the daily VRS rankings used below start on
     2024-01-01.
   - **Removed:** showmatches (1 BO1), and matches where either team had no VRS points
     (21 BO1, 37 BO3, 0 BO5), mostly small teams in open qualifiers.
2. **VRS points before each match.** A match on day D uses the daily Valve ranking for day D−1
   (UTC), which already includes every match played on D−1.
   - **Several matches in one day:** a team's first match that day uses the D−1 points; each
     later match starts from the points after its previous one. These are computed with
     `update_ratings()` from [`vrs_match.py`](https://github.com/stormramsland/cs2-vrs-swiss-monte-carlo/blob/main/src/cs2_vrs_swiss/vrs_match.py),
     a Python port of the Glicko update in Valve's model.
   - **Team names:** teams are matched by name. Sometimes two rosters are ranked under the
     same name. In those cases the lineup that played decides: the roster sharing at least
     3 of 5 players (VRS's own roster rule) is used, and a lineup matching neither counts as
     unranked.
3. **Expected win rate.** `expected_win_probability()` from `vrs_match.py`, Valve's formula,
   uncalibrated.
4. **Evaluation**, as in Valve's readme:
   - each match counts twice: team1 with p and team2 with 1 − p, so the result doesn't depend
     on which team is listed first;
   - expected win rates go into 5% bins, and each bin's observed win rate is plotted at the
     bin's start (0, 0.05, …, 0.95), as on Valve's chart;
   - a straight line is fitted through the bins by least squares, with every bin counting
     equally. `results/regression_summary.csv` also has the fit weighted by bin size: within
     0.05 of the unweighted slope for BO1 and BO3, and 1.00 for BO5.

### Differences from Valve's check, and limitations

- **Selection.** Valve evaluated all matches in its dataset; this uses 1-star matches only,
  which leans towards bigger events and closer teams.
- **Timing.** Valve used the preceding *week's* standings; this uses the preceding *day's*
  ranking plus same-day updates, which is fresher. It also uses daily rankings as listed on
  HLTV.org rather than the standings files Valve publishes.
- **Rosters.** Team names are only checked against lineups when two rosters share a name. A
  team that replaced its whole roster before the new roster was ranked would carry the old
  roster's points.
- **Uncertainty.** BO1 bins hold 26–138 team-sides, so a single bin can be off by roughly
  ±5–10 percentage points. The two observations from one match aren't independent, and no
  confidence intervals are computed. Treat the slopes as estimates (BO5 especially).

## What's in this repository

| File | Contents |
|---|---|
| `results/regression_summary.csv` | slope, intercept and R² per format, unweighted and weighted by bin size |
| `results/bins_bo1.csv`, `bins_bo3.csv`, `bins_bo5.csv` | per 5% bin: team-sides, wins, observed win rate, mean expected win rate |
| `results/expected_vs_observed_*.png` | the charts above |
| `regression.py` | the evaluation and charts |
| `add_vrs.py` | VRS points before each match, same-day updates and win probability |
| `build_series.py` | match selection and the roster rule for BO3 and BO5 |

The match-level data the analysis was run on is not included.

## Running it on your own data

`regression.py` reads one CSV per format (file names are set in `FORMATS` at the top of the
script) with at least these columns:

| Column | Meaning |
|---|---|
| `date_utc` | match date (UTC), `YYYY-MM-DD` |
| `team1`, `winner` | the team the probability refers to, and the winning team |
| `team1_vrs_win_prob` | VRS chance that team1 wins |

`add_vrs.py` can fill in the VRS columns for a match file that has `match_id`, `date_utc`,
`time_utc`, `team1`, `team2` and `winner`, given a lookup CSV of `vrs_date,team,vrs_points`
for the day before each match. It needs `vrs_match.py` from the sibling project.

```bash
git clone https://github.com/stormramsland/cs2-vrs-swiss-monte-carlo ../cs2-vrs-swiss-monte-carlo
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

python3 add_vrs.py --matches my_matches.csv --vrs my_vrs_lookup.csv
.venv/bin/python regression.py
```

`add_vrs.py` uses only the Python standard library plus `vrs_match.py`, which it expects in a
sibling folder `../cs2-vrs-swiss-monte-carlo`. `regression.py` needs pandas, numpy and
matplotlib.

## Credits and license

- The evaluation method and the VRS model are Valve's
  ([counter-strike_regional_standings](https://github.com/ValveSoftware/counter-strike_regional_standings)).
- Match results and daily VRS standings as listed on HLTV.org. The underlying data is not
  redistributed.

The MIT license covers the code and results in this repository. The VRS model and the
evaluation method remain Valve's, and the match data is not included.

Licensed under the [MIT License](LICENSE).
