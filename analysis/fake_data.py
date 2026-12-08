"""
FAKE study data, only to check that analyze.py works. Never use these numbers as results.

    python analysis/fake_data.py <folder> [--people 10] [--no-effect]

Writes files exactly like the web page uploads them: sessions/<code>/<start>/<seconds>s-<n>.csv.gz,
one part every 5 minutes. With the effect on, the head slowly sinks and the person moves more after
their (random) T press. With --no-effect, posture has nothing to do with the T press.
"""
import argparse
import gzip
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
POINTS = ["nose", "l_eye", "r_eye", "l_ear", "r_ear", "l_shoulder", "r_shoulder", "l_elbow", "r_elbow", "l_wrist", "r_wrist"]
COLUMNS = ["participant", "t", "event", "value"] + [f"{p}_{a}" for p in POINTS for a in "xyzv"]
# Upright positions (x, y) as fractions of the picture, roughly a person facing a laptop webcam
BASE = {"nose": (0.50, 0.40), "l_eye": (0.53, 0.36), "r_eye": (0.47, 0.36), "l_ear": (0.57, 0.38), "r_ear": (0.43, 0.38),
        "l_shoulder": (0.66, 0.66), "r_shoulder": (0.34, 0.66), "l_elbow": (0.72, 0.90), "r_elbow": (0.28, 0.90),
        "l_wrist": (0.62, 0.98), "r_wrist": (0.38, 0.98)}
HEAD = {"nose", "l_eye", "r_eye", "l_ear", "r_ear"}


def session(code, minutes, effect, rng):
    hz, n = 10, minutes * 60 * 10
    t = np.arange(n) / hz
    tired_at = rng.uniform(12, 32) * 60 if rng.random() < 0.8 else None    # 1 in 5 never press T
    after = np.clip((t - tired_at) / 600, 0, 1) if (effect and tired_at) else np.zeros(n)  # grows over 10 min
    sink = 0.035 * after * rng.uniform(0.6, 1.4)                             # head sinks a little
    wobble = 0.004 + 0.006 * after                                           # more fidgeting
    drift = np.cumsum(rng.normal(0, 1, (n, 2)), axis=0) * 0.00003            # slow random drift for everyone
    rows = [[code, 0.0, "start", ""] + [""] * 44, [code, 8.0, "calibrated", ""] + [""] * 44]
    for i in range(n):
        vals = []
        for p in POINTS:
            x, y = BASE[p]
            dy = sink[i] if p in HEAD else 0
            vals += [round(x + drift[i, 0] + rng.normal(0, wobble[i]), 5), round(y + dy + drift[i, 1] + rng.normal(0, wobble[i]), 5),
                     round(rng.normal(-0.2, 0.02), 5), 0.99]
        rows.append([code, round(8 + t[i], 2), "", ""] + vals)
    for k in range(0, minutes, 10):                                           # 1-9 answers every 10 minutes
        sleepy = 3 + (4 if tired_at and k * 60 > tired_at else 0) + rng.integers(-1, 2)
        rows.append([code, 8 + k * 60 + 1, "kss", int(np.clip(sleepy, 1, 9))] + [""] * 44)
    if tired_at:
        rows.append([code, round(8 + tired_at, 2), "tired", ""] + [""] * 44)
    rows.append([code, 8 + minutes * 60, "end", ""] + [""] * 44)
    rows.sort(key=lambda r: r[1])
    return rows


def write(folder, code, rows):
    stamp = "2026-12-01T10-00-00"
    d = os.path.join(folder, "sessions", code, stamp)
    os.makedirs(d, exist_ok=True)
    for start in range(0, int(rows[-1][1]) + 300, 300):                      # one part per 5 minutes
        part = [r for r in rows if start <= r[1] < start + 300]
        if part:
            text = ",".join(COLUMNS) + "\n" + "\n".join(",".join(map(str, r)) for r in part) + "\n"
            with gzip.open(os.path.join(d, f"{start:05d}s-1.csv.gz"), "wt") as fh:
                fh.write(text)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--people", type=int, default=10)
    ap.add_argument("--minutes", type=int, default=40)
    ap.add_argument("--no-effect", action="store_true")
    a = ap.parse_args()
    rng = np.random.default_rng(1)
    for i in range(a.people):
        code = "S-" + "".join(rng.choice(list("ABCDEFGHJKLMNPQRSTUVWXYZ23456789"), 4))
        write(a.folder, code, session(code, a.minutes, not a.no_effect, rng))
    print(f"wrote {a.people} FAKE sessions to {a.folder}")
