"""
Expected vs. observed win rate for BO1, BO3 and BO5, following the method Valve uses to
evaluate the VRS model (counter-strike_regional_standings readme, "Evaluating the Model"):

  1. Every match gets an expected win rate from the two teams' VRS points before it
     (team1_vrs_win_prob, from vrs_match.py's expected_win_probability).
  2. Each match is counted from both sides: team1 with p, team2 with 1 - p. That way the
     result doesn't depend on which team HLTV happens to list first.
  3. Expected win rates are split into 5% bins (0-5%, 5-10%, ..., 95-100%).
  4. The observed win rate of each bin is plotted against the bin's start (0, 0.05, ..., 0.95),
     as on Valve's chart, and a straight line is fitted through the bins (least squares,
     every bin counts equally, as in Valve's chart).

A perfectly calibrated model gives y = x. Valve's own result was y = 0.7986x + 0.126.

Outputs (results/):
  regression_summary.csv              slope, intercept, R² per format
  bins_<format>.csv                   the bins behind each chart
  expected_vs_observed_<format>.png   one chart per format

Usage:
    .venv/bin/python regression.py
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
matplotlib.rcParams["font.family"] = ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
FORMATS = {"bo1": "hltv_bo1_1star_vrs.csv", "bo3": "hltv_bo3_1star_vrs.csv", "bo5": "hltv_bo5_1star_vrs.csv"}
BIN = 0.05
VALVE = (0.7986, 0.126)

# chart colors (light surface)
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
GRID = "#e6e5e1"
AXIS = "#b8b7b1"
REFERENCE = "#9a9993"
SERIES = "#2a78d6"


def observations(df: pd.DataFrame) -> pd.DataFrame:
    """One row per team-side: expected win rate and whether that team won."""
    p = df["team1_vrs_win_prob"].astype(float)
    team1_won = (df["winner"] == df["team1"]).astype(int)
    return pd.concat([
        pd.DataFrame({"expected": p, "won": team1_won}),
        pd.DataFrame({"expected": 1 - p, "won": 1 - team1_won}),
    ], ignore_index=True)


def make_bins(obs: pd.DataFrame) -> pd.DataFrame:
    n_bins = round(1 / BIN)
    idx = np.minimum(np.floor(obs["expected"] / BIN + 1e-9).astype(int), n_bins - 1)
    bins = (obs.assign(bin=idx)
            .groupby("bin")
            .agg(n=("won", "size"), wins=("won", "sum"), mean_expected=("expected", "mean"))
            .reset_index())
    bins["bin_start"] = (bins["bin"] * BIN).round(2)
    bins["bin_end"] = ((bins["bin"] + 1) * BIN).round(2)
    bins["observed"] = bins["wins"] / bins["n"]
    return bins[["bin_start", "bin_end", "n", "wins", "observed", "mean_expected"]]


def fit(x: np.ndarray, y: np.ndarray, w: np.ndarray | None = None) -> tuple[float, float, float]:
    """Least-squares line y = slope * x + intercept, and R² (weighted when w is given)."""
    w = np.ones_like(x) if w is None else w
    slope, intercept = np.polyfit(x, y, 1, w=np.sqrt(w))
    pred = slope * x + intercept
    ybar = np.average(y, weights=w)
    r2 = 1 - np.sum(w * (y - pred) ** 2) / np.sum(w * (y - ybar) ** 2)
    return float(slope), float(intercept), float(r2)


def chart(fmt: str, bins: pd.DataFrame, n_matches: int, period: str,
          slope: float, intercept: float, r2: float, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(7.2, 7.7), dpi=200)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    fig.subplots_adjust(left=0.12, right=0.95, top=0.865, bottom=0.09)

    # recessive grid and axes
    ticks = np.round(np.arange(0, 1.01, 0.1), 1)
    ax.set_xticks(ticks)
    ax.set_yticks(ticks)
    ax.set_xticklabels([f"{t:g}" for t in ticks])
    ax.set_yticklabels([f"{t:g}" for t in ticks])
    ax.grid(color=GRID, linewidth=0.8, linestyle="-")
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(colors=TEXT_2, labelsize=9, length=0, pad=6)
    ax.set_xlim(-0.03, 1.03)
    ax.set_ylim(-0.03, 1.03)
    ax.set_aspect("equal")
    ax.set_xlabel("Expected win rate (start of 5% bin)", color=TEXT_2, fontsize=10, labelpad=8)
    ax.set_ylabel("Observed win rate", color=TEXT_2, fontsize=10, labelpad=8)

    # perfect calibration, fitted line, bins
    xs = np.array([0.0, 1.0])
    ax.plot(xs, xs, color=REFERENCE, linewidth=1, zorder=1)
    ax.plot(xs, slope * xs + intercept, color=SERIES, linewidth=2, zorder=2)
    ax.scatter(bins["bin_start"], bins["observed"], s=64, color=SERIES,
               edgecolors=SURFACE, linewidths=2, zorder=3)

    # fitted equation, bottom right (the empty corner of a calibration chart)
    ax.text(0.97, 0.13, f"y = {slope:.4f}x + {intercept:.3f}", ha="right", va="bottom",
            fontsize=13, color=TEXT, transform=ax.transData)
    ax.text(0.97, 0.07, f"R² = {r2:.3f}", ha="right", va="bottom",
            fontsize=10, color=TEXT_2, transform=ax.transData)
    ax.text(0.97, 0.01, f"Valve's check: y = {VALVE[0]}x + {VALVE[1]}", ha="right", va="bottom",
            fontsize=9, color=TEXT_2, transform=ax.transData)

    legend = [
        Line2D([], [], marker="o", linestyle="", markersize=8, markerfacecolor=SERIES,
               markeredgecolor=SURFACE, markeredgewidth=1.5, label="Observed win rate per 5% bin"),
        Line2D([], [], color=SERIES, linewidth=2, label="Linear fit"),
        Line2D([], [], color=REFERENCE, linewidth=1, label="Perfect calibration (y = x)"),
    ]
    leg = ax.legend(handles=legend, loc="upper left", frameon=False, fontsize=9, labelcolor=TEXT_2,
                    handlelength=1.8, borderaxespad=0.2)
    leg.set_zorder(4)

    fig.text(0.12, 0.952, f"{fmt.upper()}: expected vs. observed win rate", fontsize=15,
             fontweight="bold", color=TEXT, ha="left")
    fig.text(0.12, 0.922,
             f"{n_matches:,} HLTV 1-star {fmt.upper()} matches, {period} · each match counted from both "
             f"sides · {len(bins)} bins", fontsize=9, color=TEXT_2, ha="left")
    fig.text(0.12, 0.901,
             f"Bins hold {bins['n'].min():,}–{bins['n'].max():,} team-sides; expected win rate from "
             f"VRS points the day before", fontsize=9, color=TEXT_2, ha="left")

    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    summary = []
    for fmt, file in FORMATS.items():
        df = pd.read_csv(HERE / file)
        obs = observations(df)
        bins = make_bins(obs)
        bins.round({"observed": 4, "mean_expected": 4}).to_csv(RESULTS / f"bins_{fmt}.csv", index=False)

        x, y, n = bins["bin_start"].to_numpy(), bins["observed"].to_numpy(), bins["n"].to_numpy()
        slope, intercept, r2 = fit(x, y)
        w_slope, w_intercept, w_r2 = fit(x, y, n)
        period = f"{df['date_utc'].min()[:7]} to {df['date_utc'].max()[:7]}"
        chart(fmt, bins, len(df), period, slope, intercept, r2, RESULTS / f"expected_vs_observed_{fmt}.png")

        summary.append({"format": fmt.upper(), "matches": len(df), "team_sides": len(obs), "bins": len(bins),
                        "min_bin_n": int(n.min()), "slope": round(slope, 4), "intercept": round(intercept, 4),
                        "r2": round(r2, 4), "slope_weighted_by_n": round(w_slope, 4),
                        "intercept_weighted_by_n": round(w_intercept, 4), "r2_weighted_by_n": round(w_r2, 4)})

    out = pd.DataFrame(summary)
    out.to_csv(RESULTS / "regression_summary.csv", index=False)
    print(out.to_string(index=False))
    print(f"\nValve's check: slope {VALVE[0]}, intercept {VALVE[1]}")


if __name__ == "__main__":
    main()
