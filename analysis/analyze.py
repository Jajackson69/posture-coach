"""
Posture vs self-reported tiredness: the whole analysis.

    python analysis/analyze.py <data folder> [<results folder>]

<data folder> holds the study files as downloaded from Supabase (sessions/<code>/<start>/*.csv.gz),
or plain .csv files from the download fallback. Steps (AI Lecture 5 pipeline):
  1. load     join the upload parts per session, drop duplicates, keep the calibrated and visible part
  2. features per sample: posture numbers from the landmarks (same maths as the coach)
  3. windows  60 s windows: mean, spread and movement, compared with the person's own first 2 minutes (z-score)
  4. labels   from the self-report ONLY: before the first T press = not tired, after it = tired, 1 min either side left out
  5. stats    tired vs not tired per feature: Cohen's d and Mann-Whitney U; Spearman with the 1-9 answers
  6. models   dummy, time-only, posture-only, posture+time, tested leave-one-participant-out
"""
import glob
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import mannwhitneyu, spearmanr
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score,
                             precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import LeaveOneGroupOut, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

WINDOW = 60          # seconds per window
BASELINE = 120       # the first 2 minutes after calibration = the person's own reference
BUFFER = 60          # seconds left out on each side of the T press (the exact moment is fuzzy)
MIN_SEEN = 0.5       # a window needs a person in at least half of its samples
ASPECT = 4 / 3       # only for old files without the picture size; new files store it in the start event ("640x480")
FEATURES = ["neck", "size", "shoulder_tilt", "head_tilt", "head_side"]


# ---------------------------------------------------------------- 1. load

def load_sessions(folder):
    """Returns {session id: DataFrame}. A session = one code + one start time."""
    files = glob.glob(os.path.join(folder, "**", "*.csv*"), recursive=True)
    parts = {}
    for f in files:
        rel = os.path.relpath(f, folder).replace("\\", "/").split("/")
        sid = "/".join(rel[-3:-1]) if len(rel) >= 3 else os.path.basename(f).split(".")[0]
        parts.setdefault(sid, []).append(pd.read_csv(f, dtype={"event": str, "value": str}))
    sessions = {}
    for sid, dfs in parts.items():
        df = pd.concat(dfs).drop_duplicates().sort_values("t", kind="stable").reset_index(drop=True)
        sessions[sid] = df
    return sessions


def clean(df):
    """Keep samples after calibration and outside hidden periods. Returns (samples, events)."""
    events = df[df["event"].notna()][["t", "event", "value"]]
    cal = events.loc[events["event"] == "calibrated", "t"]
    start = cal.iloc[0] if len(cal) else df["t"].min()
    samples = df[df["event"].isna() & (df["t"] >= start)].copy()
    hidden = False
    keep = np.ones(len(samples), bool)
    marks = events[events["event"].isin(["hidden", "visible"])].values.tolist()
    for i, t in enumerate(samples["t"].values):  # drop samples while the page was hidden
        while marks and marks[0][0] <= t:
            hidden = marks.pop(0)[1] == "hidden"
        keep[i] = not hidden
    samples = samples[keep]
    samples["t"] -= start
    events = events.assign(t=events["t"] - start)
    return samples, events


# ---------------------------------------------------------------- 2. features per sample

def tilt(a, b):
    """Angle in degrees of the line between two points, measured from left to right. 0 = flat."""
    d = np.where((a[:, 0] <= b[:, 0])[:, None], b - a, a - b)
    return np.degrees(np.arctan2(d[:, 1], d[:, 0]))


def aspect_of(events):
    """Picture width / height from the start event; x and y are fractions of different lengths."""
    start = events.loc[events["event"] == "start", "value"].dropna()
    try:
        w, h = map(float, str(start.iloc[0]).split("x"))
        return w / h
    except (IndexError, ValueError):
        return ASPECT


def sample_features(s, aspect=ASPECT):
    """Posture numbers per sample, the same idea as the coach: distances divided by shoulder width."""
    def pt(name):
        return np.c_[s[f"{name}_x"] * aspect, s[f"{name}_y"]]
    l_sh, r_sh, l_ear, r_ear, nose = pt("l_shoulder"), pt("r_shoulder"), pt("l_ear"), pt("r_ear"), pt("nose")
    width = np.linalg.norm(l_sh - r_sh, axis=1)
    sh_mid, ear_mid = (l_sh + r_sh) / 2, (l_ear + r_ear) / 2
    seen = (s[["l_ear_v", "r_ear_v", "l_shoulder_v", "r_shoulder_v"]].min(axis=1) >= 0.5).values & (width > 0)
    f = pd.DataFrame({
        "t": s["t"].values,
        "neck": (sh_mid[:, 1] - ear_mid[:, 1]) / width,        # smaller = head sinks
        "size": width,                                          # bigger = closer to the screen
        "shoulder_tilt": tilt(l_sh, r_sh),
        "head_tilt": tilt(l_ear, r_ear),
        "head_side": (nose[:, 0] - sh_mid[:, 0]) / width,       # head moved left/right of the body
        "nose_x": nose[:, 0], "nose_y": nose[:, 1],
    })
    f.loc[~seen, FEATURES + ["nose_x", "nose_y"]] = np.nan
    return f


# ---------------------------------------------------------------- 3 + 4. windows and labels

def windows(f, events, participant):
    """One row per 60 s window: mean and spread of each feature as z-scores against the first 2 minutes."""
    base = f[f["t"] < BASELINE][FEATURES]
    mu, sd = base.mean(), base.std().replace(0, np.nan)
    tired = events.loc[events["event"] == "tired", "t"]
    tired_at = tired.iloc[0] if len(tired) else None
    kss = events[events["event"] == "kss"].assign(value=lambda d: d["value"].astype(float))
    rows = []
    for w0 in np.arange(BASELINE, f["t"].max() - WINDOW + 1e-9, WINDOW):
        w = f[(f["t"] >= w0) & (f["t"] < w0 + WINDOW)]
        if len(w) == 0 or w["neck"].notna().mean() < MIN_SEEN:
            continue
        if tired_at is None or w0 + WINDOW <= tired_at - BUFFER:
            label = 0
        elif w0 >= tired_at + BUFFER:
            label = 1
        else:
            continue                                   # too close to the T press: left out
        before = kss[kss["t"] <= w0 + WINDOW]
        row = {"participant": participant, "minute": (w0 + WINDOW / 2) / 60, "tired": label,
               "kss": before["value"].iloc[-1] if len(before) else np.nan}
        for c in FEATURES:
            row[f"{c}_z"] = (w[c].mean() - mu[c]) / sd[c]   # how far from the person's own start
            row[f"{c}_sd"] = w[c].std() / sd[c]             # how much it varies inside the window
        # movement: average distance the nose travels per second (fidgeting), relative to shoulder width
        per_s = w.groupby((w["t"] // 1))[["nose_x", "nose_y"]].mean()
        row["movement"] = np.linalg.norm(per_s.diff().values, axis=1)[1:].mean() / base_width(f)
        rows.append(row)
    return pd.DataFrame(rows), tired_at


def base_width(f):
    return f[f["t"] < BASELINE]["size"].mean()


# ---------------------------------------------------------------- 5. statistics

def cohens_d(a, b):
    """Difference in means divided by the pooled standard deviation."""
    pooled = np.sqrt(((len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)) / (len(a) + len(b) - 2))
    return (b.mean() - a.mean()) / pooled if pooled > 0 else np.nan


def feature_stats(data, cols):
    out = []
    for c in cols:
        a, b = data.loc[data["tired"] == 0, c].dropna(), data.loc[data["tired"] == 1, c].dropna()
        p = mannwhitneyu(a, b).pvalue if len(a) > 1 and len(b) > 1 else np.nan
        k = data[[c, "kss"]].dropna()
        rho = spearmanr(k[c], k["kss"]).statistic if len(k) > 2 else np.nan
        out.append({"feature": c, "mean not tired": a.mean(), "mean tired": b.mean(),
                    "Cohen's d": cohens_d(a, b), "Mann-Whitney p": p, "Spearman rho with KSS": rho})
    return pd.DataFrame(out)


# ---------------------------------------------------------------- 6. models

def evaluate(data, cols):
    """Leave-one-participant-out: train on everyone but one person, test on that person, repeat."""
    y, groups = data["tired"].values, data["participant"].values
    models = {
        "Dummy (always 'not tired')": (DummyClassifier(strategy="most_frequent"), ["minute"]),
        "Time only (minutes since start)": (make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced")), ["minute"]),
        "Posture: logistic regression": (make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=1000)), cols),
        "Posture: random forest": (RandomForestClassifier(n_estimators=300, min_samples_leaf=3, class_weight="balanced", random_state=0), cols),
        "Posture + time: logistic regression": (make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=1000)), cols + ["minute"]),
    }
    results, predictions = [], {}
    for name, (model, use) in models.items():
        Xm = data[use].fillna(0).values
        prob = cross_val_predict(model, Xm, y, groups=groups, cv=LeaveOneGroupOut(), method="predict_proba")[:, 1]
        pred = (prob >= 0.5).astype(int)
        predictions[name] = pred
        results.append({
            "model": name,
            "accuracy": accuracy_score(y, pred),
            "balanced accuracy": balanced_accuracy_score(y, pred),
            "precision": precision_score(y, pred, zero_division=0),
            "recall": recall_score(y, pred, zero_division=0),
            "F1": f1_score(y, pred, zero_division=0),
            "ROC AUC": roc_auc_score(y, prob) if len(set(y)) == 2 else np.nan,
        })
    return pd.DataFrame(results), predictions


# ---------------------------------------------------------------- figures + report

def table(df):
    """A DataFrame as a markdown table, numbers rounded to 3 decimals."""
    cell = lambda v: f"{v:.3f}" if isinstance(v, float) else str(v)
    rows = [list(df.columns), ["---"] * len(df.columns)] + [[cell(v) for v in r] for r in df.itertuples(index=False)]
    return "\n".join("| " + " | ".join(r) + " |" for r in rows)


def run(folder, out):
    os.makedirs(out, exist_ok=True)
    all_windows, timelines = [], {}
    for sid, df in sorted(load_sessions(folder).items()):
        samples, events = clean(df)
        if samples["t"].max() < 20 * 60:
            print(f"skip {sid}: shorter than 20 minutes")
            continue
        f = sample_features(samples, aspect_of(events))
        if f["neck"].notna().mean() < 0.7:
            print(f"skip {sid}: person not seen in more than 30% of samples")
            continue
        w, tired_at = windows(f, events, sid.split("/")[0])
        all_windows.append(w)
        timelines[sid] = (f, tired_at, events)
    data = pd.concat(all_windows, ignore_index=True)
    data.to_csv(os.path.join(out, "windows.csv"), index=False)
    cols = [c for c in data.columns if c.endswith(("_z", "_sd")) or c == "movement"]

    n_people = data["participant"].nunique()
    n_tired_people = int(data.groupby("participant")["tired"].max().sum())
    stats = feature_stats(data, cols)
    results, preds = evaluate(data, cols) if n_tired_people >= 2 else (pd.DataFrame(), {})

    # Figure 1: each person's neck number over time, with their T press
    fig, axes = plt.subplots(min(len(timelines), 6), 1, figsize=(9, 2 * min(len(timelines), 6)), sharex=True, squeeze=False)
    for ax, (sid, (f, tired_at, _)) in zip(axes[:, 0], list(timelines.items())[:6]):
        per_min = f.groupby(f["t"] // 60)["neck"].mean()
        ax.plot(per_min.index, per_min.values, color="#2b6cb0")
        if tired_at is not None:
            ax.axvline(tired_at / 60, color="#c53030", linestyle="--", label="T pressed")
            ax.legend(loc="upper right", fontsize=8)
        ax.set_ylabel(sid.split("/")[0], fontsize=8)
    axes[-1, 0].set_xlabel("minutes since calibration")
    fig.suptitle("Neck height (ear above shoulder, / shoulder width) per minute")
    fig.tight_layout(); fig.savefig(os.path.join(out, "timelines.png"), dpi=150); plt.close(fig)

    # Figure 2: tired vs not tired for each window feature
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.boxplot([data.loc[data["tired"] == k, c].dropna() for c in cols for k in (0, 1)], showfliers=False)
    ax.set_xticks(range(1, 2 * len(cols) + 1), [f"{c}\n{'tired' if k else 'not'}" for c in cols for k in (0, 1)],
                  rotation=90, fontsize=7)
    ax.axhline(0, color="grey", linewidth=0.5)
    ax.set_title("Window features: not tired vs tired (z = difference from the person's own first 2 minutes)")
    fig.tight_layout(); fig.savefig(os.path.join(out, "tired_vs_not.png"), dpi=150); plt.close(fig)

    # Figure 3: confusion matrix of the best posture model
    best = None
    if len(results):
        posture = results[results["model"].str.startswith("Posture:")]
        best = posture.sort_values("balanced accuracy").iloc[-1]["model"]
        cm = confusion_matrix(data["tired"], preds[best], labels=[0, 1])
        fig, ax = plt.subplots(figsize=(4, 3.5))
        ax.imshow(cm, cmap="Blues")
        for (i, j), v in np.ndenumerate(cm):
            ax.text(j, i, v, ha="center", va="center", fontsize=14)
        ax.set_xticks([0, 1], ["not tired", "tired"]); ax.set_yticks([0, 1], ["not tired", "tired"])
        ax.set_xlabel("predicted"); ax.set_ylabel("self-reported (truth)")
        ax.set_title(best, fontsize=9)
        fig.tight_layout(); fig.savefig(os.path.join(out, "confusion_matrix.png"), dpi=150); plt.close(fig)

    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write(f"# Results\n\nData folder: `{folder}`\n\n")
        fh.write(f"- Participants: **{n_people}**, of whom **{n_tired_people}** pressed T\n")
        fh.write(f"- Windows of {WINDOW} s: **{len(data)}** ({(data['tired'] == 1).sum()} tired, {(data['tired'] == 0).sum()} not tired)\n\n")
        fh.write("## Tired vs not tired per feature\n\n" + table(stats) + "\n\n")
        if len(results):
            fh.write("## Models, leave-one-participant-out\n\n" + table(results) + "\n\n")
            fh.write(f"Best posture model: **{best}**. Posture only counts as useful if it beats "
                     "*Time only* on balanced accuracy and ROC AUC.\n")
        else:
            fh.write("## Models\n\nNot run: fewer than 2 participants pressed T.\n")
    print(open(os.path.join(out, "summary.md"), encoding="utf-8").read())
    return data, stats, results


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "results")
