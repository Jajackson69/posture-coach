"""
Smart Posture Coach (webcam + MediaPipe BlazePose)

How it works, in simple steps:
  1. BlazePose finds body points (ears, shoulders...) in each webcam picture.
  2. You sit straight for a few seconds. The app remembers YOUR good posture.
  3. Then it compares you to your own good posture with 4 checks.
  4. It measures "posture drift" (sitting time + posture getting worse). This is NOT tiredness:
     in the research, tiredness only comes from what the person reports (see docs/IMPROVEMENT_PLAN.md).
     The code still calls it fatigue/tiredness inside, so old logs keep working.
  5. The more drift, the more sensitive the warning becomes.
  6. When it is time for a break, it suggests a short stretch.

Keys:  c = start calibration   r = forget calibration   s = I did my stretch
       b = I start / stop sitting badly on purpose (for the experiment)
       q or Esc = quit
"""
import argparse
import csv
import math
import os
import sys
import time
import urllib.request
from collections import deque
from dataclasses import dataclass
from datetime import datetime

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_{name}/float16/latest/pose_landmarker_{name}.task"
)

# Numbers of the BlazePose points we use
NOSE = 0
L_EAR, R_EAR = 7, 8
L_SHOULDER, R_SHOULDER = 11, 12
MIN_VISIBILITY = 0.5  # ignore a point if BlazePose is not sure it sees it

# How far from YOUR good posture counts as "bad".
# These are first guesses. Tune them with real data from posture_log.csv.
LIMITS = {
    "head_sinks": 0.15,        # head gets 15% lower (compared to shoulder width)
    "leans_in": 0.20,          # shoulders look 20% wider = you came closer to the screen
    "shoulders_uneven": 8.0,   # degrees
    "head_tilted": 10.0,       # degrees
}
REASON_TEXT = {
    "head_sinks": "head is sinking down",
    "leans_in": "you lean toward the screen",
    "shoulders_uneven": "shoulders are uneven",
    "head_tilted": "head is tilted",
}

# Tiredness, sensitivity and stretch settings. Also first guesses: tune them.
# All times here are in seconds, unless the name says minutes.
FATIGUE_WINDOW = 600.0         # look at the last 10 minutes
EARLY_SECONDS = 300.0          # the first 5 minutes of a sitting block = your "fresh" posture
MIN_TREND_SECONDS = 120.0      # need at least 2 minutes of data to see a trend
BREAK_SECONDS = 60.0           # out of the picture this long = you took a break
SIT_LIMIT_MIN = 45.0           # after 45 minutes without a break, the sitting part is at maximum
DRIFT_LIMIT = 0.4              # how much worse than "fresh" counts as the maximum
BAD_SHARE_LIMIT = 0.5          # half of the last 10 minutes in bad posture = the maximum
FATIGUE_WEIGHTS = (0.4, 0.4, 0.2)   # sitting time, posture drift, time in bad posture
SENSITIVITY_GAIN = 0.4         # at full tiredness the limits are 40% tighter (about x1.7)
ALERT_FASTER = 0.5             # at full tiredness the warning comes in half the time
STRETCH_EVERY_MIN = 30.0       # suggest a stretch after this many minutes without a break
STRETCH_FATIGUE = 0.7          # or when tiredness reaches this level
STRETCH_COOLDOWN_MIN = 10.0    # do not remind more often than this
STRETCH_SHOW_SECONDS = 20.0    # how long the banner stays (real seconds)
STRETCH_TIPS = [
    "Roll your shoulders back, 10 times",
    "Tilt your head to each side, 15 s each",
    "Stand up and reach your arms to the sky",
    "Hands behind your back, open your chest",
    "Look far away for 20 seconds",
]

GREEN, YELLOW, ORANGE, RED = (80, 200, 80), (60, 220, 240), (0, 140, 255), (60, 60, 230)
BLUE = (150, 100, 20)


# ---------------------------------------------------------------------------
# The posture math (no webcam needed, so it is easy to test)
# ---------------------------------------------------------------------------

def line_tilt(a, b):
    """Angle in degrees of the line between two points. 0 = flat."""
    if a[0] > b[0]:
        a, b = b, a
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def get_features(landmarks, width, height):
    """Turn BlazePose points into 4 simple numbers. Returns None if we cannot see enough."""
    for i in (L_EAR, R_EAR, L_SHOULDER, R_SHOULDER):
        v = landmarks[i].visibility
        if v is not None and v < MIN_VISIBILITY:
            return None

    def point(i):
        return np.array([landmarks[i].x * width, landmarks[i].y * height])

    l_ear, r_ear = point(L_EAR), point(R_EAR)
    l_sh, r_sh = point(L_SHOULDER), point(R_SHOULDER)
    shoulder_width = float(np.linalg.norm(l_sh - r_sh))
    if shoulder_width < 1:
        return None
    ear_mid = (l_ear + r_ear) / 2
    sh_mid = (l_sh + r_sh) / 2
    return {
        # how high the ears are above the shoulders (smaller = head sinks)
        "neck": float(sh_mid[1] - ear_mid[1]) / shoulder_width,
        # how big the shoulders look in the picture (bigger = closer to the screen)
        "size": shoulder_width / width,
        "shoulder_tilt": line_tilt(l_sh, r_sh),
        "head_tilt": line_tilt(l_ear, r_ear),
    }


def check_posture(features, baseline):
    """Compare with your good posture.
    Returns (score, reason). Score 0 = same as good posture, 1 = at the bad limit, above 1 = worse."""
    deviations = {
        "head_sinks": (baseline["neck"] - features["neck"]) / baseline["neck"],
        "leans_in": features["size"] / baseline["size"] - 1,
        "shoulders_uneven": abs(features["shoulder_tilt"] - baseline["shoulder_tilt"]),
        "head_tilted": abs(features["head_tilt"] - baseline["head_tilt"]),
    }
    ratios = {name: max(0.0, value) / LIMITS[name] for name, value in deviations.items()}
    reason = max(ratios, key=ratios.get)  # the check that is the worst right now
    return ratios[reason], reason


class Calibrator:
    """Watches you while you sit straight, then keeps the median as your good posture."""

    def __init__(self, countdown=3.0, record=5.0, min_frames=20):
        self.countdown = countdown
        self.record = record
        self.min_frames = min_frames
        self.start = None
        self.samples = []
        self.baseline = None
        self.message = ""

    def begin(self, now):
        self.start, self.samples, self.baseline, self.message = now, [], None, ""

    def reset(self):
        self.start, self.samples, self.baseline, self.message = None, [], None, ""

    def phase(self, now):
        if self.baseline is not None:
            return "ready"
        if self.start is None:
            return "none"
        return "countdown" if now - self.start < self.countdown else "recording"

    def seconds_left(self, now):
        if self.start is None:
            return 0.0
        if now - self.start < self.countdown:
            return self.countdown - (now - self.start)
        return max(0.0, self.countdown + self.record - (now - self.start))

    def update(self, features, now):
        """Call once per frame. Returns the phase: none, countdown, recording or ready."""
        if self.phase(now) == "recording":
            if features is not None:
                self.samples.append(features)
            if now - self.start >= self.countdown + self.record:
                if len(self.samples) >= self.min_frames:
                    self.baseline = {
                        key: float(np.median([s[key] for s in self.samples]))
                        for key in self.samples[0]
                    }
                else:
                    self.start = None
                    self.message = "I could not see your shoulders and ears. Try again (press c)."
        return self.phase(now)


class BadPostureTimer:
    """Warns only when posture stays bad for several seconds in a row.
    A short moment (like picking up a coffee) does not count."""

    def __init__(self, seconds=10.0, tau=0.5):
        self.seconds = seconds
        self.tau = tau  # smoothing time in seconds
        self.reset()

    def reset(self):
        self.smooth = None
        self.last_time = None
        self.bad_since = None

    def update(self, score, now):
        """score=None means 'cannot see you'. Returns (smooth_score, seconds_bad, alert)."""
        if score is None:
            self.bad_since = None
            return self.smooth, 0.0, False
        if self.smooth is None or self.last_time is None:
            self.smooth = score
        else:
            alpha = 1 - math.exp(-max(now - self.last_time, 0.0) / self.tau)
            self.smooth += alpha * (score - self.smooth)
        self.last_time = now
        if self.smooth >= 1.0 and self.bad_since is None:
            self.bad_since = now
        elif self.smooth < 0.8:  # a little gap, so the state does not flicker
            self.bad_since = None
        seconds_bad = 0.0 if self.bad_since is None else now - self.bad_since
        return self.smooth, seconds_bad, seconds_bad >= self.seconds


# ---------------------------------------------------------------------------
# Tiredness, sensitivity and stretch reminders
# ---------------------------------------------------------------------------

class FatigueTracker:
    """Estimates tiredness (0 to 1) from three simple signals:
      1. sitting time without a break
      2. posture drift: is your posture worse than in your first minutes?
      3. share of the last 10 minutes spent in bad posture
    This is a simple estimate from posture and time. It is not a medical measure.
    The caller gives all times on ONE clock, in seconds."""

    def __init__(self):
        self.reset(0.0)

    def reset(self, t):
        """Start a new sitting block (after calibration, a break, or a stretch)."""
        self.block_start = t
        self.recent = deque()       # (time, score) for the last FATIGUE_WINDOW seconds
        self.early = []             # scores from the first minutes of the block
        self.early_mean = None      # your "fresh" posture level
        self.away_since = None
        self.next_sample = t

    def update(self, t, score):
        """Call every frame. score=None means 'cannot see you'."""
        if score is None:
            if self.away_since is None:
                self.away_since = t
            return
        if self.away_since is not None and t - self.away_since >= BREAK_SECONDS:
            self.reset(t)  # you were away long enough: that was a break
        self.away_since = None
        if t < self.next_sample:  # one sample per second is enough
            return
        self.next_sample = t + 1.0
        self.recent.append((t, score))
        while self.recent and t - self.recent[0][0] > FATIGUE_WINDOW:
            self.recent.popleft()
        if self.early_mean is None:
            if t - self.block_start < EARLY_SECONDS:
                self.early.append(score)
            elif len(self.early) >= 10:
                self.early_mean = sum(self.early) / len(self.early)

    def state(self, t):
        sitting = max(0.0, t - self.block_start)
        drift = bad_share = 0.0
        enough_data = (
            self.early_mean is not None
            and len(self.recent) >= 10
            and self.recent[-1][0] - self.recent[0][0] >= MIN_TREND_SECONDS
        )
        if enough_data:
            scores = [s for _, s in self.recent]
            drift = max(0.0, sum(scores) / len(scores) - self.early_mean)
            bad_share = sum(1 for s in scores if s >= 1.0) / len(scores)
        parts = (
            min(sitting / (SIT_LIMIT_MIN * 60), 1.0),
            min(drift / DRIFT_LIMIT, 1.0),
            min(bad_share / BAD_SHARE_LIMIT, 1.0),
        )
        fatigue = min(sum(w * p for w, p in zip(FATIGUE_WEIGHTS, parts)), 1.0)
        return {"fatigue": fatigue, "sitting_minutes": sitting / 60,
                "drift": drift, "bad_share": bad_share}


def sensitivity(fatigue):
    """How much stricter the app is. 1.0 = normal. 1.67 = at full tiredness."""
    return 1.0 / (1.0 - SENSITIVITY_GAIN * fatigue)


class StretchReminder:
    """Says when it is time to stretch: after a long time without a break, or when very tired."""

    def __init__(self, every_min=STRETCH_EVERY_MIN):
        self.every = every_min * 60
        self.reset()

    def reset(self):
        self.last = None
        self.tip_index = 0

    def update(self, t, sitting_seconds, fatigue):
        """Returns a stretch tip (text) when it is time, else None."""
        if self.last is not None and t - self.last < STRETCH_COOLDOWN_MIN * 60:
            return None
        if sitting_seconds >= self.every or fatigue >= STRETCH_FATIGUE:
            self.last = t
            tip = STRETCH_TIPS[self.tip_index % len(STRETCH_TIPS)]
            self.tip_index += 1
            return tip
        return None


@dataclass
class Status:
    """What the app knows after one picture."""
    phase: str            # none, countdown, recording or ready
    reason: str           # which of the 4 checks is the worst
    score: float          # smoothed posture score, already made stricter by tiredness
    bad_seconds: float    # how long the posture has been bad
    alert: bool           # show the red warning?
    fatigue: float        # 0 to 1
    sitting_minutes: float
    sensitivity: float
    tip: str              # stretch tip to show, or None
    fixed_score: float = None   # the fixed system: same baseline, but never stricter when tired
    fixed_alert: bool = False   # would the fixed system warn now? (not shown, only logged)
    marked_bad: bool = False    # you pressed B: "I am sitting badly on purpose now"


class Coach:
    """All the decisions of the app in one place. No webcam in here, so it can be tested.
    Next to the adaptive coach, it runs a fixed-threshold coach in the background
    (same calibration, same checks, but the limits and the warning time never change).
    Both are logged, so the two can be compared later (see compare_log.py)."""

    def __init__(self, bad_seconds=10.0, speed=1.0, stretch_every_min=STRETCH_EVERY_MIN):
        self.bad_seconds = bad_seconds
        self.speed = speed  # demo: 60 = one real second counts as one minute for tiredness
        self.calibrator = Calibrator()
        self.alert_timer = BadPostureTimer(seconds=bad_seconds)
        self.fixed_timer = BadPostureTimer(seconds=bad_seconds)
        self.marked_bad = False
        self.tiredness = FatigueTracker()
        self.stretcher = StretchReminder(stretch_every_min)
        self.prev_phase = "none"
        self.tip = None
        self.tip_until = 0.0

    def start_calibration(self, now):
        self.calibrator.begin(now)
        self.alert_timer.reset()
        self.fixed_timer.reset()

    def forget_calibration(self):
        self.calibrator.reset()
        self.alert_timer.reset()
        self.fixed_timer.reset()

    def toggle_marked_bad(self):
        """You press B when you start and stop sitting badly on purpose (for the experiment)."""
        self.marked_bad = not self.marked_bad

    def stretched(self, now):
        """The person says: I did my stretch."""
        self.tiredness.reset(now * self.speed)
        self.tip = None

    def step(self, now, features):
        """Call once per picture. `features` is None when we cannot see the person."""
        sim_t = now * self.speed
        phase = self.calibrator.update(features, now)
        raw_score = reason = None
        if phase == "ready" and features is not None:
            raw_score, reason = check_posture(features, self.calibrator.baseline)

        if phase == "ready" and self.prev_phase != "ready":  # calibration just finished
            self.tiredness.reset(sim_t)
            self.stretcher.reset()
        self.prev_phase = phase

        if phase == "ready":
            self.tiredness.update(sim_t, raw_score)  # tiredness uses the plain score
        info = self.tiredness.state(sim_t)
        fatigue = info["fatigue"] if phase == "ready" else 0.0

        # More tired = stricter limits and a faster warning
        sens = sensitivity(fatigue)
        score = None if raw_score is None else raw_score * sens
        self.alert_timer.seconds = self.bad_seconds * (1 - ALERT_FASTER * fatigue)
        smooth, bad_seconds, alert = self.alert_timer.update(score, now)
        # The fixed system gets the plain score and keeps its normal warning time
        fixed_smooth, _, fixed_alert = self.fixed_timer.update(raw_score, now)

        if phase == "ready" and features is not None:
            tip = self.stretcher.update(sim_t, info["sitting_minutes"] * 60, fatigue)
            if tip:
                self.tip, self.tip_until = tip, now + STRETCH_SHOW_SECONDS
        if self.tip and now >= self.tip_until:
            self.tip = None

        return Status(phase, reason, smooth, bad_seconds, alert, fatigue,
                      info["sitting_minutes"] if phase == "ready" else 0.0, sens, self.tip,
                      fixed_smooth, fixed_alert, self.marked_bad)


class CsvLogger:
    """Saves one line per second. This data is useful to study tiredness later."""
    COLUMNS = ["time", "calibrated", "neck", "size", "shoulder_tilt", "head_tilt",
               "score", "reason", "alert", "tiredness", "sitting_min", "sensitivity", "stretch_banner",
               "fixed_score", "fixed_alert", "marked_bad"]

    def __init__(self, path):
        if os.path.exists(path):  # an old file with other columns? keep it, start a new one
            with open(path, newline="") as f:
                first_line = f.readline().strip()
            if first_line and first_line != ",".join(self.COLUMNS):
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                os.replace(path, path.replace(".csv", f"_old_{stamp}.csv"))
        is_new = not os.path.exists(path) or os.path.getsize(path) == 0
        self.file = open(path, "a", newline="")
        self.writer = csv.writer(self.file)
        if is_new:
            self.writer.writerow(self.COLUMNS)
        self.next_time = 0.0

    def log(self, now, features, status):
        if features is None or now < self.next_time:
            return
        self.next_time = now + 1.0
        ready = status.phase == "ready"
        self.writer.writerow([
            datetime.now().isoformat(timespec="seconds"), int(ready),
            round(features["neck"], 3), round(features["size"], 3),
            round(features["shoulder_tilt"], 2), round(features["head_tilt"], 2),
            "" if not ready else round(status.score, 3), status.reason or "", int(status.alert),
            "" if not ready else round(status.fatigue, 3),
            "" if not ready else round(status.sitting_minutes, 2),
            "" if not ready else round(status.sensitivity, 3), int(status.tip is not None),
            "" if not ready or status.fixed_score is None else round(status.fixed_score, 3),
            int(status.fixed_alert), int(status.marked_bad),
        ])
        self.file.flush()

    def close(self):
        self.file.close()


# ---------------------------------------------------------------------------
# Drawing on the video
# ---------------------------------------------------------------------------

def put_text(frame, text, y, color=(255, 255, 255), scale=0.7):
    cv2.putText(frame, text, (15, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(frame, text, (15, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)


def draw_body(frame, landmarks, color):
    h, w = frame.shape[:2]

    def xy(i):
        return int(landmarks[i].x * w), int(landmarks[i].y * h)

    for i, lm in enumerate(landmarks):
        if lm.visibility is None or lm.visibility >= MIN_VISIBILITY:
            cv2.circle(frame, xy(i), 2, (200, 200, 200), -1)
    ear_mid = ((xy(L_EAR)[0] + xy(R_EAR)[0]) // 2, (xy(L_EAR)[1] + xy(R_EAR)[1]) // 2)
    sh_mid = ((xy(L_SHOULDER)[0] + xy(R_SHOULDER)[0]) // 2, (xy(L_SHOULDER)[1] + xy(R_SHOULDER)[1]) // 2)
    cv2.line(frame, xy(L_EAR), xy(R_EAR), color, 3)
    cv2.line(frame, xy(L_SHOULDER), xy(R_SHOULDER), color, 3)
    cv2.line(frame, ear_mid, sh_mid, color, 3)
    for i in (NOSE, L_EAR, R_EAR, L_SHOULDER, R_SHOULDER):
        cv2.circle(frame, xy(i), 6, color, -1)


def draw_bar(frame, score):
    h, w = frame.shape[:2]
    x0, y0, bar_w, bar_h = 15, h - 40, w - 30, 18
    cv2.rectangle(frame, (x0, y0), (x0 + bar_w, y0 + bar_h), (60, 60, 60), -1)
    fill = int(bar_w * min(score, 1.5) / 1.5)
    color = GREEN if score < 0.8 else (YELLOW if score < 1.0 else RED)
    cv2.rectangle(frame, (x0, y0), (x0 + fill, y0 + bar_h), color, -1)
    limit_x = x0 + int(bar_w / 1.5)  # the "bad" limit
    cv2.line(frame, (limit_x, y0 - 4), (limit_x, y0 + bar_h + 4), (255, 255, 255), 2)


def draw_stretch_banner(frame, tip):
    h, w = frame.shape[:2]
    cv2.rectangle(frame, (0, h - 140), (w, h - 55), BLUE, -1)
    cv2.putText(frame, "Time to stretch!  (press S when done)", (15, h - 107),
                cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(frame, tip, (15, h - 74), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)


# ---------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------

def ensure_model(name):
    """Download the BlazePose model file the first time."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"pose_landmarker_{name}.task")
    if os.path.exists(path):
        return path
    url = MODEL_URL.format(name=name)
    print(f"Downloading the BlazePose model ({name}), only the first time...")
    try:
        urllib.request.urlretrieve(url, path + ".part")
        os.replace(path + ".part", path)
    except Exception as error:
        print(f"Could not download the model: {error}")
        print(f"Download it by hand from:\n  {url}\nand put it next to this script.")
        sys.exit(1)
    return path


def main():
    parser = argparse.ArgumentParser(description="Smart Posture Coach")
    parser.add_argument("--camera", type=int, default=0, help="webcam number (try 1 if 0 does not work)")
    parser.add_argument("--bad-seconds", type=float, default=10.0,
                        help="seconds of bad posture before the warning (when not tired)")
    parser.add_argument("--stretch-every", type=float, default=STRETCH_EVERY_MIN,
                        help="minutes without a break before a stretch reminder")
    parser.add_argument("--speed", type=float, default=1.0,
                        help="DEMO: 60 = one real second counts as one minute for tiredness and sitting time")
    parser.add_argument("--model", choices=["lite", "full", "heavy"], default="lite",
                        help="lite is fastest, heavy is most exact")
    parser.add_argument("--no-log", action="store_true", help="do not write posture_log.csv")
    args = parser.parse_args()

    options = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=ensure_model(args.model)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
    )
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print("Could not open the webcam. Try --camera 1, and close other apps that use the camera.")
        return 1

    coach = Coach(args.bad_seconds, args.speed, args.stretch_every)
    logger = None if args.no_log else CsvLogger("posture_log.csv")
    last_ts = 0
    print("Window open. Press c to calibrate, s after a stretch, b to mark bad posture, q to quit.")

    with vision.PoseLandmarker.create_from_options(options) as landmarker:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("The webcam stopped giving pictures.")
                break
            frame = cv2.flip(frame, 1)  # mirror, like a real mirror
            h, w = frame.shape[:2]
            now = time.monotonic()

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            last_ts = max(last_ts + 1, int(now * 1000))
            result = landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), last_ts)
            landmarks = result.pose_landmarks[0] if result.pose_landmarks else None
            features = get_features(landmarks, w, h) if landmarks else None

            status = coach.step(now, features)

            # ----- what to show -----
            ready = status.phase == "ready"
            body_color = GREEN
            if ready:
                body_color = GREEN if status.score < 0.8 else (YELLOW if status.score < 1.0 else ORANGE)
                if status.alert:
                    body_color = RED
            if landmarks and features is not None:
                draw_body(frame, landmarks, body_color)

            if status.phase == "none":
                put_text(frame, "Press C, then sit up straight", 35)
                if coach.calibrator.message:
                    put_text(frame, coach.calibrator.message, 70, ORANGE, 0.6)
            elif status.phase == "countdown":
                put_text(frame, f"Sit up straight... {coach.calibrator.seconds_left(now):.0f}", 35, YELLOW)
            elif status.phase == "recording":
                put_text(frame, f"Hold still: {coach.calibrator.seconds_left(now):.0f}s", 35, YELLOW)
            elif features is None:
                put_text(frame, "I cannot see your ears and shoulders. Sit a bit back.", 35, ORANGE, 0.6)
            else:
                if status.score < 0.8:
                    put_text(frame, "Good posture", 35, GREEN)
                elif status.score < 1.0:
                    put_text(frame, f"Careful: {REASON_TEXT[status.reason]}", 35, YELLOW)
                else:
                    put_text(frame, f"Bad posture ({status.bad_seconds:.0f}s): {REASON_TEXT[status.reason]}",
                             35, ORANGE)
                put_text(frame, f"Posture drift {status.fatigue * 100:.0f}%   Sitting {status.sitting_minutes:.0f} min"
                                f"   Strictness x{status.sensitivity:.1f}", 65, (255, 255, 255), 0.55)
                if args.speed != 1.0:
                    put_text(frame, f"DEMO speed x{args.speed:g}", 92, YELLOW, 0.55)
                if status.marked_bad:
                    put_text(frame, "Marked: sitting badly on purpose (B to stop)", 119, ORANGE, 0.55)
                draw_bar(frame, status.score)
                if status.tip:
                    draw_stretch_banner(frame, status.tip)
                if status.alert:
                    cv2.rectangle(frame, (0, h // 2 - 40), (w, h // 2 + 40), RED, -1)
                    cv2.putText(frame, "Straighten up!", (w // 2 - 130, h // 2 + 12),
                                cv2.FONT_HERSHEY_SIMPLEX, 1.1, (255, 255, 255), 3, cv2.LINE_AA)

            if logger:
                logger.log(now, features, status)

            cv2.imshow("Smart Posture Coach", frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord("c"):
                coach.start_calibration(now)
            if key == ord("r"):
                coach.forget_calibration()
            if key == ord("s"):
                coach.stretched(now)
            if key == ord("b"):
                coach.toggle_marked_bad()

    cap.release()
    cv2.destroyAllWindows()
    if logger:
        logger.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
