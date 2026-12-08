"""
Checks that the analysis finds a real effect, finds nothing when there is none, and ignores duplicate uploads.
Uses FAKE data only. Run with:  python analysis/test_analysis.py   (about 1 minute)
"""
import glob
import os
import shutil
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze
import fake_data


def make(folder, effect, people=6, minutes=25):
    rng = np.random.default_rng(7)
    for i in range(people):
        code = f"S-TST{'ABCDEFGH'[i]}"
        fake_data.write(folder, code, fake_data.session(code, minutes, effect, rng))


def balanced(results, model):
    return results.set_index("model").loc[model, "balanced accuracy"]


with tempfile.TemporaryDirectory() as tmp:
    real, none = os.path.join(tmp, "real"), os.path.join(tmp, "none")
    make(real, effect=True)
    make(none, effect=False)

    data, _, res = analyze.run(real, os.path.join(tmp, "out1"))
    assert balanced(res, "Posture: logistic regression") > 0.8, "a clear effect should be found"

    _, _, res0 = analyze.run(none, os.path.join(tmp, "out2"))
    assert balanced(res0, "Posture: logistic regression") < 0.65, "no effect: posture must stay near guessing (no leakage)"
    assert balanced(res0, "Dummy (always 'not tired')") == 0.5

    # the same part uploaded twice (a retry after a network error) must not change anything
    part = sorted(glob.glob(os.path.join(real, "sessions", "*", "*", "*.csv.gz")))[0]
    shutil.copy(part, part.replace("s-1.csv.gz", "s-2.csv.gz"))
    data2, _, _ = analyze.run(real, os.path.join(tmp, "out3"))
    assert len(data2) == len(data), "duplicate rows must be removed"

print("\nAll analysis checks passed.")
