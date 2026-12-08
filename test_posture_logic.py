"""
Tests for the posture coach logic. No webcam needed.
Run with:  python test_posture_logic.py
"""
import os
import tempfile
from types import SimpleNamespace

from posture_coach import (STRETCH_TIPS, BadPostureTimer, Calibrator, Coach, CsvLogger,
                           FatigueTracker, StretchReminder, check_posture, get_features,
                           sensitivity)

W, H = 640, 480


def make_pose(scale=1.0, ear_drop=0.0, shoulder_dy=0.0, head_dy=0.0, visibility=0.99):
    """Fake BlazePose points for someone facing the camera.
    scale > 1 = closer to the camera. ear_drop = how much the head sinks (picture height)."""
    pts = [SimpleNamespace(x=0.5, y=0.5, visibility=visibility) for _ in range(33)]
    cx, sh_y = 0.5, 0.60
    half = 0.15 * scale
    ear_y = sh_y - 0.20 * scale + ear_drop
    pts[11] = SimpleNamespace(x=cx - half, y=sh_y - shoulder_dy / 2, visibility=visibility)
    pts[12] = SimpleNamespace(x=cx + half, y=sh_y + shoulder_dy / 2, visibility=visibility)
    pts[7] = SimpleNamespace(x=cx - 0.07, y=ear_y - head_dy / 2, visibility=visibility)
    pts[8] = SimpleNamespace(x=cx + 0.07, y=ear_y + head_dy / 2, visibility=visibility)
    pts[0] = SimpleNamespace(x=cx, y=ear_y + 0.03, visibility=visibility)
    return pts


def features_of(**kwargs):
    return get_features(make_pose(**kwargs), W, H)


# ---------------------------------------------------------------- posture checks

def test_same_posture_is_good():
    base = features_of()
    score, _ = check_posture(features_of(), base)
    assert score < 0.05, score


def test_head_sinks():
    base = features_of()
    score, reason = check_posture(features_of(ear_drop=0.08), base)
    assert reason == "head_sinks" and score > 1, (reason, score)


def test_leans_in():
    base = features_of()
    score, reason = check_posture(features_of(scale=1.3), base)
    assert reason == "leans_in" and score > 1, (reason, score)


def test_shoulders_uneven():
    base = features_of()
    score, reason = check_posture(features_of(shoulder_dy=0.06), base)
    assert reason == "shoulders_uneven" and score > 1, (reason, score)


def test_head_tilted():
    base = features_of()
    score, reason = check_posture(features_of(head_dy=0.04), base)
    assert reason == "head_tilted" and score > 1, (reason, score)


def test_small_moves_are_still_good():
    base = features_of()
    score, _ = check_posture(features_of(ear_drop=0.01, shoulder_dy=0.01), base)
    assert score < 0.8, score


def test_cannot_see_returns_none():
    assert features_of(visibility=0.1) is None


# ---------------------------------------------------------------- calibration and warning timer

def test_calibration_steps():
    cal = Calibrator(countdown=3, record=5)
    good = features_of()
    assert cal.phase(0) == "none"
    cal.begin(0)
    t = 0.0
    seen = set()
    while t < 10:
        seen.add(cal.update(good, t))
        t += 1 / 30
    assert seen == {"countdown", "recording", "ready"}, seen
    assert abs(cal.baseline["neck"] - good["neck"]) < 1e-6


def test_calibration_fails_when_not_seen():
    cal = Calibrator(countdown=1, record=2)
    cal.begin(0)
    t = 0.0
    while t < 5:
        cal.update(None, t)
        t += 1 / 30
    assert cal.baseline is None and cal.message


def run_timer(timer, score, start, seconds):
    t, alert = start, False
    while t < start + seconds:
        _, _, alert = timer.update(score, t)
        t += 1 / 30
    return t, alert


def test_short_dip_gives_no_alert():
    timer = BadPostureTimer(seconds=10)
    t, _ = run_timer(timer, 0.1, 0, 5)
    t, alert = run_timer(timer, 2.0, t, 4)   # 4 seconds of bad posture (a coffee)
    assert not alert
    t, alert = run_timer(timer, 0.1, t, 5)
    assert not alert


def test_long_bad_posture_gives_alert():
    timer = BadPostureTimer(seconds=10)
    t, _ = run_timer(timer, 0.1, 0, 3)
    t, alert = run_timer(timer, 2.0, t, 12)
    assert alert
    t, alert = run_timer(timer, 0.1, t, 3)   # sits straight again
    assert not alert


# ---------------------------------------------------------------- tiredness

def feed(tracker, start_min, end_min, score_of_minute):
    """Give the tracker one picture per second."""
    t = start_min * 60.0
    while t < end_min * 60:
        tracker.update(t, score_of_minute(t / 60))
        t += 1.0
    return t


def test_fresh_start_is_not_tired():
    tr = FatigueTracker()
    tr.reset(0)
    t = feed(tr, 0, 2, lambda m: 0.1)
    assert tr.state(t)["fatigue"] < 0.05


def test_steady_good_posture_stays_low():
    tr = FatigueTracker()
    tr.reset(0)
    t = feed(tr, 0, 40, lambda m: 0.1)
    s = tr.state(t)
    assert s["drift"] == 0 and s["bad_share"] == 0, s
    assert s["fatigue"] <= 0.4, s   # only the sitting time counts


def test_slouch_growing_raises_tiredness():
    tr = FatigueTracker()
    tr.reset(0)
    posture = lambda m: 0.1 if m < 5 else min(1.2, 0.1 + (m - 5) * 0.03)
    t = feed(tr, 0, 20, posture)
    f20 = tr.state(t)["fatigue"]
    t = feed(tr, 20, 45, posture)
    f45 = tr.state(t)["fatigue"]
    assert f20 < f45 and f45 > 0.7, (f20, f45)


def test_break_starts_a_new_block():
    tr = FatigueTracker()
    tr.reset(0)
    t = feed(tr, 0, 40, lambda m: 0.1)
    for i in range(90):                      # away from the camera for 90 seconds
        tr.update(t + i, None)
    t += 90
    tr.update(t, 0.1)
    assert tr.state(t)["sitting_minutes"] < 0.1


def test_short_absence_is_not_a_break():
    tr = FatigueTracker()
    tr.reset(0)
    t = feed(tr, 0, 10, lambda m: 0.1)
    for i in range(30):                      # away for 30 seconds only
        tr.update(t + i, None)
    t += 30
    tr.update(t, 0.1)
    assert tr.state(t)["sitting_minutes"] > 10


def test_sensitivity_grows_with_tiredness():
    assert sensitivity(0) == 1.0
    assert abs(sensitivity(1) - 1 / 0.6) < 1e-9
    assert sensitivity(0.3) < sensitivity(0.6)
    assert 0.7 * sensitivity(1) > 1.0        # a "not yet bad" posture becomes bad when very tired


# ---------------------------------------------------------------- stretch reminders

def test_stretch_after_30_minutes_sitting():
    s = StretchReminder()
    assert s.update(10 * 60, 10 * 60, 0.1) is None
    assert s.update(30 * 60, 30 * 60, 0.2) in STRETCH_TIPS
    assert s.update(31 * 60, 31 * 60, 0.2) is None       # too soon: cooldown
    assert s.update(41 * 60, 41 * 60, 0.2) is not None   # again after the cooldown


def test_stretch_when_very_tired():
    s = StretchReminder()
    assert s.update(5 * 60, 5 * 60, 0.8) in STRETCH_TIPS


# ---------------------------------------------------------------- fake full sessions (the whole Coach)

def run_session(minutes, ear_drop_of_minute, fps=10, calibrate=True):
    """Run the Coach on a fake session. Returns the list of (minute, status)."""
    coach = Coach(bad_seconds=10)
    log, t = [], 0.0
    if calibrate:
        coach.start_calibration(t)
        while t < 9:                                      # 3 s countdown + 5 s hold + a little
            coach.step(t, features_of())
            t += 1 / fps
    start = t
    while t - start < minutes * 60:
        minute = (t - start) / 60
        log.append((minute, coach.step(t, features_of(ear_drop=ear_drop_of_minute(minute)))))
        t += 1 / fps
    return log


def test_session_good_posture_has_no_alert_but_gets_a_stretch_tip():
    log = run_session(40, lambda m: 0.0)
    assert not any(s.alert for _, s in log)
    assert any(s.tip for _, s in log)                     # sitting 30+ minutes
    first_tip = min(m for m, s in log if s.tip)
    assert 29 < first_tip < 32, first_tip


def test_session_slow_slouch_gives_alert_and_more_tiredness():
    # head slowly sinks, from minute 5 on
    log = run_session(40, lambda m: 0.0 if m < 5 else min(0.06, (m - 5) * 0.002))
    fatigue_at = lambda minute: next(s.fatigue for m, s in log if m >= minute)
    assert fatigue_at(10) < fatigue_at(30) < fatigue_at(39.9)
    assert any(s.alert for _, s in log)
    assert any(s.tip for _, s in log)


def test_session_short_coffee_dip_gives_no_alert():
    def posture(m):
        return 0.08 if 10.0 <= m < 10.0 + 5 / 60 else 0.0   # 5 seconds with the head down
    log = run_session(15, posture)
    assert not any(s.alert for _, s in log)


def test_session_without_calibration_stays_quiet():
    log = run_session(2, lambda m: 0.08, calibrate=False)
    assert all(s.phase == "none" and not s.alert and not s.tip for _, s in log)


# ---------------------------------------------------------------- adaptive vs fixed threshold

def test_clear_slouch_warns_in_both_systems():
    log = run_session(3, lambda m: 0.0 if m < 1 else 0.06)
    assert any(s.alert for _, s in log) and any(s.fixed_alert for _, s in log)


def test_mild_slouch_when_tired_warns_only_in_adaptive():
    # head sinks a little, stays under the normal limit; tiredness makes the adaptive one stricter
    log = run_session(45, lambda m: 0.0 if m < 5 else min(0.025, (m - 5) * 0.002))
    assert not any(s.fixed_alert for _, s in log)
    assert any(s.alert for _, s in log)
    first_alert = min(m for m, s in log if s.alert)
    assert first_alert > 15, first_alert                  # only once tiredness has built up


def test_compare_counts_false_alerts_and_delays():
    from compare_log import compare

    def row(t, alert, fixed, marked):
        return {"t": float(t), "alert": str(alert), "fixed_alert": str(fixed), "marked_bad": str(marked)}

    rows = [row(t, 0, 0, 0) for t in range(0, 10)]
    rows += [row(t, int(t >= 14), int(t >= 18), 1) for t in range(10, 20)]   # bad from t=10
    rows += [row(t, 0, 0, 0) for t in range(20, 30)]
    rows += [row(t, 0, 1, 0) for t in range(30, 33)]                         # fixed warns while good
    rows += [row(t, 0, 0, 0) for t in range(33, 40)]
    results, n_marked, n_rows = compare(rows)
    assert n_marked == 1 and n_rows == 40
    a, f = results["adaptive"], results["fixed"]
    assert a["caught"] == 1 and a["mean_delay"] == 4 and a["false_alerts"] == 0, a
    assert f["caught"] == 1 and f["mean_delay"] == 8 and f["false_alerts"] == 1, f
    assert abs(f["false_alert_share"] - 3 / 30) < 1e-9, f


# ---------------------------------------------------------------- log file

def test_logger_keeps_an_old_file_with_other_columns():
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "posture_log.csv")
        with open(path, "w") as f:
            f.write("time,calibrated,neck\n2026-10-29T10:00:00,1,0.5\n")
        logger = CsvLogger(path)
        status = SimpleNamespace(phase="ready", score=0.5, reason="head_sinks", alert=False,
                                 fatigue=0.2, sitting_min=3, sitting_minutes=3, sensitivity=1.1, tip=None,
                                 fixed_score=0.5, fixed_alert=False, marked_bad=False)
        logger.log(0.0, features_of(), status)
        logger.close()
        names = sorted(os.listdir(folder))
        assert len(names) == 2 and any("_old_" in n for n in names), names
        with open(path) as f:
            lines = f.read().strip().splitlines()
        assert lines[0].startswith("time,calibrated,neck,size") and len(lines) == 2


if __name__ == "__main__":
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)]
    for name, fn in tests:
        fn()
        print("ok  ", name)
    print(f"\nAll {len(tests)} tests passed.")
