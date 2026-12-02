# Swim Data Analysis — FIT File Parser & Artifact Correction

A Python tool that parses raw pool-swimming **.FIT files** (Suunto, Garmin, and other sports watches), detects the sensor artifacts hiding inside them, and reports both the headline numbers and the corrected ones.

Watch apps show you a pace. The raw file shows you why that pace is lying.

## Why this exists

Pool-swim recordings depend on the watch guessing when you turned at the wall. Those guesses go wrong in characteristic ways:

- **Phantom lengths** — one real length gets split into two readings, inventing an extra pool length of distance. Distance goes up, pace looks faster than it was.
- **Merged lengths** — two lengths recorded as one long reading.
- **Stroke misclassification** — the automatic stroke labels are unreliable (in the example session below, a swimmer who swam 100% breaststroke was labelled 78% "freestyle").

This tool flags lengths whose duration is far from the session median, corrects the distance (phantom lengths invent distance, but their *time* is real — it belongs to the length that was split), and recomputes pace from the corrected distance.

## Example: a real session, before and after

One of my own sessions — Suunto export, 30 July 2024, 25 m pool, all breaststroke:

```
=== Swimming_2024-07-30T18_27_14.fit — 2024-07-30 11:27:14 ===
  Pool: 25 m | lengths: 87 active, 70 rest intervals
  Distance:  2175 m as recorded, 2000 m after artifact correction
  Time:      39:15 swimming, 1:18:20 resting, 1:57:14 total
  Pace:      1'48"/100m as recorded -> 1'58"/100m corrected
  SWOLF:     avg 37, best 21 (clean lengths only)
  Heart rate: avg 105 bpm, max 141 bpm | 697 kcal
  Artifacts: 7 phantom lengths, 3 merged lengths
  Stroke labels from watch: freestyle: 68, backstroke: 10, breaststroke: 9
```

The watch overstated the distance by 175 m (7 phantom lengths × 25 m), which flattered the pace by 10 seconds per 100 m.

![Per-length duration with artifacts marked, and SWOLF per length](examples/example_lengths.png)

![Heart rate across the session](examples/example_hr.png)

## Features

- Parses FIT `session`, `length`, and `record` messages (via [fitparse](https://github.com/dtcooper/python-fitparse))
- Per-length table: duration, strokes, cadence, SWOLF, artifact flags → CSV
- Artifact detection with median-based thresholds (phantom < 0.55× median duration, merged > 1.6×)
- Corrected distance & pace alongside the recorded ones
- SWOLF statistics computed on clean lengths only
- Heart-rate curve and per-length charts (matplotlib)
- Batch mode: pass several FIT files in one run

## Usage

```bash
pip install -r requirements.txt
python swim_analysis.py workout.fit [--outdir output]
```

Export a workout as `.fit` from your watch app (e.g. Suunto app → workout → share/export → FIT file) and point the tool at it.

Per input file, the output directory gets:

| File | Contents |
|---|---|
| `<name>_lengths.csv` | Per-length data with artifact flags |
| `<name>_lengths.png` | Duration per length (artifacts marked) + SWOLF per length |
| `<name>_hr.png` | Heart-rate curve |

## Tech stack

- **Python 3** — fitparse, pandas, matplotlib

## Project structure

```
.
├── swim_analysis.py   # Parser, artifact correction, reporting, charts
├── examples/          # Charts generated from a real session
├── requirements.txt
└── README.md
```

## Limitations & notes

- Pool swimming only (open-water GPS swims have a different data model).
- Detection thresholds are heuristics tuned on Suunto pool data; other watches may need different factors — they are named constants at the top of the script.
- **Raw .FIT files are git-ignored on purpose**: they contain personal health data (heart rate, timestamps). Bring your own export; the example charts in this repo are the shareable output.

## Author

**Jethro Bharata** — [@jethrobrt](https://github.com/jethrobrt)

## License

MIT — see [LICENSE](LICENSE).
