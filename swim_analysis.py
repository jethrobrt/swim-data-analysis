#!/usr/bin/env python3
"""Analyse pool-swimming .FIT exports (Suunto, Garmin, ...).

Watch-recorded swim data looks clean in the manufacturer's app, but the raw
file tells a more interesting story: length-detection artifacts inflate the
distance (and therefore flatter the pace), some lengths are two lengths
merged into one, and the automatic stroke classification is often wrong.

This tool parses the raw FIT file, detects and corrects those artifacts, and
reports both the headline numbers and the corrected ones, plus charts.

Usage:
    python swim_analysis.py workout.fit [more.fit ...] [--outdir output]

Outputs per input file (in --outdir):
    <name>_lengths.csv   per-length table (duration, strokes, SWOLF, flags)
    <name>_lengths.png   per-length duration & SWOLF chart, artifacts marked
    <name>_hr.png        heart-rate curve for the session
"""

import argparse
import os
import statistics
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from fitparse import FitFile

# A length whose duration is far below the session median is a "phantom":
# the watch split one real length into two, inventing an extra pool length
# of distance. A length far above the median is most likely two lengths the
# watch merged into one reading.
PHANTOM_FACTOR = 0.55
MERGED_FACTOR = 1.6


def fmt_pace(sec_per_100m: float) -> str:
    """Format seconds per 100 m as M'SS\"/100m."""
    m = int(sec_per_100m // 60)
    s = int(round(sec_per_100m % 60))
    return f"{m}'{s:02d}\"/100m"


def fmt_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def load_fit(path: str):
    """Return (session dict, lengths DataFrame, HR time Series) from a FIT file."""
    fit = FitFile(path)

    session = {}
    for msg in fit.get_messages("session"):
        session = {f.name: f.value for f in msg}

    rows = []
    for msg in fit.get_messages("length"):
        rows.append({f.name: f.value for f in msg})
    lengths = pd.DataFrame(rows)

    hr_points = []
    for msg in fit.get_messages("record"):
        d = {f.name: f.value for f in msg}
        if d.get("heart_rate") and d.get("timestamp"):
            hr_points.append((d["timestamp"], d["heart_rate"]))
    hr = pd.Series(
        [p[1] for p in hr_points],
        index=pd.to_datetime([p[0] for p in hr_points]),
        name="heart_rate",
    )
    return session, lengths, hr


def flag_artifacts(active: pd.DataFrame) -> pd.DataFrame:
    """Add an 'artifact' column: None, 'phantom', or 'merged' per length."""
    active = active.copy()
    median = active["total_timer_time"].median()
    active["artifact"] = None
    active.loc[active["total_timer_time"] < PHANTOM_FACTOR * median, "artifact"] = "phantom"
    active.loc[active["total_timer_time"] > MERGED_FACTOR * median, "artifact"] = "merged"
    active["swolf"] = active["total_timer_time"] + active["total_strokes"]
    return active


def summarize(session: dict, lengths: pd.DataFrame, hr: pd.Series, path: str) -> dict:
    pool = float(session.get("pool_length", 25.0))
    active = lengths[lengths["length_type"] == "active"].copy()
    idle = lengths[lengths["length_type"] == "idle"]
    active = flag_artifacts(active)

    swim_time = float(active["total_timer_time"].sum())
    raw_distance = float(session.get("total_distance", len(active) * pool))
    n_phantom = int((active["artifact"] == "phantom").sum())
    n_merged = int((active["artifact"] == "merged").sum())

    # Phantom lengths invent distance that was never swum, while their time
    # is real (it belongs to the length that was split). So the correction
    # removes the invented distance but keeps the time.
    corrected_distance = raw_distance - n_phantom * pool
    clean = active[active["artifact"].isna()]

    summary = {
        "file": os.path.basename(path),
        "date": session.get("start_time"),
        "pool_length_m": pool,
        "lengths_active": len(active),
        "lengths_idle": len(idle),
        "distance_raw_m": raw_distance,
        "distance_corrected_m": corrected_distance,
        "swim_time_s": swim_time,
        "rest_time_s": float(idle["total_timer_time"].sum()) if len(idle) else 0.0,
        "elapsed_s": float(session.get("total_elapsed_time", 0)),
        "pace_raw": swim_time / raw_distance * 100 if raw_distance else 0,
        "pace_corrected": swim_time / corrected_distance * 100 if corrected_distance else 0,
        "swolf_avg_clean": float(clean["swolf"].mean()) if len(clean) else 0.0,
        "swolf_best_clean": float(clean["swolf"].min()) if len(clean) else 0.0,
        "hr_avg": session.get("avg_heart_rate") or (int(statistics.mean(hr)) if len(hr) else None),
        "hr_max": session.get("max_heart_rate") or (int(max(hr)) if len(hr) else None),
        "calories": session.get("total_calories"),
        "phantom_lengths": n_phantom,
        "merged_lengths": n_merged,
        "stroke_labels": active["swim_stroke"].value_counts().to_dict()
        if "swim_stroke" in active
        else {},
    }
    return summary


def print_summary(s: dict) -> None:
    print(f"\n=== {s['file']} — {s['date']} ===")
    print(f"  Pool: {s['pool_length_m']:.0f} m | lengths: {s['lengths_active']} active, "
          f"{s['lengths_idle']} rest intervals")
    print(f"  Distance:  {s['distance_raw_m']:.0f} m as recorded, "
          f"{s['distance_corrected_m']:.0f} m after artifact correction")
    print(f"  Time:      {fmt_duration(s['swim_time_s'])} swimming, "
          f"{fmt_duration(s['rest_time_s'])} resting, {fmt_duration(s['elapsed_s'])} total")
    print(f"  Pace:      {fmt_pace(s['pace_raw'])} as recorded -> "
          f"{fmt_pace(s['pace_corrected'])} corrected")
    print(f"  SWOLF:     avg {s['swolf_avg_clean']:.0f}, best {s['swolf_best_clean']:.0f} "
          f"(clean lengths only)")
    print(f"  Heart rate: avg {s['hr_avg']} bpm, max {s['hr_max']} bpm | "
          f"{s['calories']} kcal")
    print(f"  Artifacts: {s['phantom_lengths']} phantom lengths, "
          f"{s['merged_lengths']} merged lengths")
    if s["stroke_labels"]:
        labels = ", ".join(f"{k}: {v}" for k, v in s["stroke_labels"].items())
        print(f"  Stroke labels from watch: {labels} "
              f"(automatic classification — treat with suspicion)")


def plot_lengths(active: pd.DataFrame, out_png: str, title: str) -> None:
    clean_mask = active["artifact"].isna()
    x = range(1, len(active) + 1)
    fig, axes = plt.subplots(2, 1, figsize=(11, 6), sharex=True)

    ax = axes[0]
    ax.plot(x, active["total_timer_time"], color="#888", lw=0.8, zorder=1)
    ax.scatter([i + 1 for i, ok in enumerate(clean_mask) if ok],
               active.loc[clean_mask, "total_timer_time"],
               s=14, color="#1f77b4", label="Length", zorder=2)
    for kind, color, marker, label in [
        ("phantom", "#d62728", "x", "Phantom length (split artifact)"),
        ("merged", "#ff7f0e", "s", "Merged lengths"),
    ]:
        sel = active["artifact"] == kind
        if sel.any():
            ax.scatter([i + 1 for i, f in enumerate(sel) if f],
                       active.loc[sel, "total_timer_time"],
                       s=46, color=color, marker=marker, label=label, zorder=3)
    ax.axhline(active["total_timer_time"].median(), color="#1f77b4", ls="--", lw=0.8)
    ax.set_ylabel("Seconds / length")
    ax.set_title(title)
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(alpha=0.3)

    ax = axes[1]
    ax.plot(x, active["swolf"], color="#2ca02c", lw=1.0)
    ax.set_ylabel("SWOLF")
    ax.set_xlabel("Length #")
    ax.set_title("SWOLF per length (lower = more efficient)")
    ax.grid(alpha=0.3)

    plt.tight_layout()
    plt.savefig(out_png, dpi=130)
    plt.close()


def plot_hr(hr: pd.Series, avg_hr, out_png: str, title: str) -> None:
    if not len(hr):
        return
    resampled = hr.resample("30s").mean()
    plt.figure(figsize=(11, 3.2))
    plt.plot(resampled.index, resampled.values, color="#c0392b", lw=1.0)
    if avg_hr:
        plt.axhline(avg_hr, color="#888", ls="--", lw=0.8)
    plt.ylabel("HR (bpm)")
    plt.title(title)
    plt.grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(out_png, dpi=130)
    plt.close()


def process(path: str, outdir: str) -> dict:
    session, lengths, hr = load_fit(path)
    summary = summarize(session, lengths, hr, path)
    print_summary(summary)

    os.makedirs(outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    active = flag_artifacts(lengths[lengths["length_type"] == "active"].copy())
    active.to_csv(os.path.join(outdir, f"{stem}_lengths.csv"), index=False)
    plot_lengths(active, os.path.join(outdir, f"{stem}_lengths.png"),
                 f"{stem} — duration per length")
    plot_hr(hr, summary["hr_avg"], os.path.join(outdir, f"{stem}_hr.png"),
            f"{stem} — heart rate")
    print(f"  Outputs in {outdir}/: {stem}_lengths.csv, {stem}_lengths.png, {stem}_hr.png")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyse pool-swim FIT files.")
    parser.add_argument("files", nargs="+", help="FIT file(s) exported from a sports watch")
    parser.add_argument("--outdir", default="output", help="output directory (default: output)")
    args = parser.parse_args()

    for path in args.files:
        if not os.path.exists(path):
            print(f"error: file not found: {path}", file=sys.stderr)
            return 1
        process(path, args.outdir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
