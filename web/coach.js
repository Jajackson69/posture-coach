// Posture coach logic, ported from posture_coach.py. No browser code here, so it can be tested with node.
// All times are in seconds.

export const NOSE = 0, L_EAR = 7, R_EAR = 8, L_SHOULDER = 11, R_SHOULDER = 12;
const MIN_VISIBILITY = 0.5; // ignore a point if BlazePose is not sure it sees it

// How far from YOUR good posture counts as "bad". First guesses, same as the Python app.
export const LIMITS = {
  head_sinks: 0.15,       // head gets 15% lower (compared to shoulder width)
  leans_in: 0.20,         // shoulders look 20% wider = closer to the screen
  shoulders_uneven: 8.0,  // degrees
  head_tilted: 10.0,      // degrees
};
export const REASON_TEXT = {
  head_sinks: "head is sinking down",
  leans_in: "you lean toward the screen",
  shoulders_uneven: "shoulders are uneven",
  head_tilted: "head is tilted",
};
export const BREAK_SECONDS = 60;        // out of the picture this long = a break
export const STRETCH_EVERY_MIN = 30;    // stretch tip after this many minutes without a break
export const STRETCH_COOLDOWN_MIN = 10;
export const STRETCH_SHOW_SECONDS = 20;
export const STRETCH_TIPS = [
  "Roll your shoulders back, 10 times",
  "Tilt your head to each side, 15 s each",
  "Stand up and reach your arms to the sky",
  "Hands behind your back, open your chest",
  "Look far away for 20 seconds",
];

export function lineTilt(a, b) {
  if (a[0] > b[0]) [a, b] = [b, a];
  return (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI;
}

/** Turn BlazePose points into 4 numbers. Returns null if we cannot see enough. */
export function getFeatures(landmarks, width, height) {
  for (const i of [L_EAR, R_EAR, L_SHOULDER, R_SHOULDER]) {
    const v = landmarks[i].visibility;
    if (v != null && v < MIN_VISIBILITY) return null;
  }
  const p = (i) => [landmarks[i].x * width, landmarks[i].y * height];
  const lEar = p(L_EAR), rEar = p(R_EAR), lSh = p(L_SHOULDER), rSh = p(R_SHOULDER);
  const shoulderWidth = Math.hypot(lSh[0] - rSh[0], lSh[1] - rSh[1]);
  if (shoulderWidth < 1) return null;
  const earMidY = (lEar[1] + rEar[1]) / 2, shMidY = (lSh[1] + rSh[1]) / 2;
  return {
    neck: (shMidY - earMidY) / shoulderWidth,   // smaller = head sinks
    size: shoulderWidth / width,                // bigger = closer to the screen
    shoulder_tilt: lineTilt(lSh, rSh),
    head_tilt: lineTilt(lEar, rEar),
  };
}

/**
 * Live camera setup checks, shown before calibration, so every person is measured the same way.
 * Returns [{ ok, text }]. Shoulder width as a fraction of the picture tells the distance:
 * with a normal laptop webcam, 0.3–0.65 is about 50–90 cm away.
 */
export function setupChecks(landmarks, width, height) {
  if (!landmarks) return [{ ok: false, text: "Sit in front of the camera" }];
  const p = (i) => landmarks[i];
  const seen = [L_EAR, R_EAR, L_SHOULDER, R_SHOULDER].every((i) => (p(i).visibility ?? 1) >= MIN_VISIBILITY);
  const span = Math.abs(p(L_SHOULDER).x - p(R_SHOULDER).x);
  const centre = (p(L_SHOULDER).x + p(R_SHOULDER).x) / 2;
  const shY = (p(L_SHOULDER).y + p(R_SHOULDER).y) / 2, earY = (p(L_EAR).y + p(R_EAR).y) / 2;
  const level = Math.abs(lineTilt([p(L_SHOULDER).x * width, p(L_SHOULDER).y * height],
    [p(R_SHOULDER).x * width, p(R_SHOULDER).y * height]));
  return [
    { ok: seen, text: seen ? "Ears and shoulders visible" : "Show both ears and both shoulders (hair or a hood can hide them; light from the front)" },
    { ok: span >= 0.3 && span <= 0.65, text: span < 0.3 ? "Move closer to the screen" : span > 0.65 ? "Move back a little" : "Good distance" },
    { ok: Math.abs(centre - 0.5) <= 0.15, text: Math.abs(centre - 0.5) <= 0.15 ? "Centred" : "Move to the middle of the picture" },
    { ok: earY >= 0.12 && shY <= 0.85, text: earY < 0.12 ? "Head too high: tilt the screen back or lower the camera"
      : shY > 0.85 ? "Shoulders too low: tilt the screen forward or raise the laptop" : "Camera height OK" },
    { ok: level <= 6, text: level <= 6 ? "Camera level" : "Camera or body is tilted: sit square to the screen" },
  ];
}

/** Score 0 = same as good posture, 1 = at the bad limit, above 1 = worse. */
export function checkPosture(f, base) {
  const deviations = {
    head_sinks: (base.neck - f.neck) / base.neck,
    leans_in: f.size / base.size - 1,
    shoulders_uneven: Math.abs(f.shoulder_tilt - base.shoulder_tilt),
    head_tilted: Math.abs(f.head_tilt - base.head_tilt),
  };
  let reason = null, score = -1;
  for (const [name, value] of Object.entries(deviations)) {
    const ratio = Math.max(0, value) / LIMITS[name];
    if (ratio > score) [reason, score] = [name, ratio];
  }
  return { score, reason };
}

export function median(values) {
  const s = [...values].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

/** Watches you while you sit straight, then keeps the median as your good posture. */
export class Calibrator {
  constructor(countdown = 3, record = 5, minFrames = 20) {
    Object.assign(this, { countdown, record, minFrames });
    this.reset();
  }
  reset() { this.start = null; this.samples = []; this.baseline = null; this.message = ""; }
  begin(now) { this.reset(); this.start = now; }
  phase(now) {
    if (this.baseline) return "ready";
    if (this.start == null) return "none";
    return now - this.start < this.countdown ? "countdown" : "recording";
  }
  secondsLeft(now) {
    if (this.start == null) return 0;
    const end = now - this.start < this.countdown ? this.countdown : this.countdown + this.record;
    return Math.max(0, end - (now - this.start));
  }
  update(features, now) {
    if (this.phase(now) === "recording") {
      if (features) this.samples.push(features);
      if (now - this.start >= this.countdown + this.record) {
        if (this.samples.length >= this.minFrames) {
          this.baseline = Object.fromEntries(
            Object.keys(this.samples[0]).map((k) => [k, median(this.samples.map((s) => s[k]))]));
        } else {
          this.start = null;
          this.message = "I could not see your ears and shoulders. Sit a bit back and try again.";
        }
      }
    }
    return this.phase(now);
  }
}

/** Warns only when posture stays bad for several seconds in a row (a coffee sip does not count). */
export class BadPostureTimer {
  constructor(seconds = 10, tau = 0.5) { this.seconds = seconds; this.tau = tau; this.reset(); }
  reset() { this.smooth = null; this.lastTime = null; this.badSince = null; }
  update(score, now) {
    if (score == null) { this.badSince = null; return { smooth: this.smooth, badSeconds: 0, alert: false }; }
    if (this.smooth == null || this.lastTime == null) this.smooth = score;
    else this.smooth += (1 - Math.exp(-Math.max(now - this.lastTime, 0) / this.tau)) * (score - this.smooth);
    this.lastTime = now;
    if (this.smooth >= 1 && this.badSince == null) this.badSince = now;
    else if (this.smooth < 0.8) this.badSince = null; // a little gap, so the state does not flicker
    const badSeconds = this.badSince == null ? 0 : now - this.badSince;
    return { smooth: this.smooth, badSeconds, alert: badSeconds >= this.seconds };
  }
}

/** Minutes sitting since the last break. Out of the picture for BREAK_SECONDS = a break. */
export class SittingTracker {
  constructor() { this.reset(0); }
  reset(now) { this.blockStart = now; this.awaySince = null; }
  update(now, seen) {
    if (!seen) { if (this.awaySince == null) this.awaySince = now; return; }
    if (this.awaySince != null && now - this.awaySince >= BREAK_SECONDS) this.reset(now);
    this.awaySince = null;
  }
  minutes(now) { return Math.max(0, now - this.blockStart) / 60; }
}

export class StretchReminder {
  constructor(everyMin = STRETCH_EVERY_MIN) { this.every = everyMin * 60; this.reset(); }
  reset() { this.last = null; this.tipIndex = 0; }
  /** Returns a stretch tip when it is time, else null. */
  update(now, sittingSeconds) {
    if (this.last != null && now - this.last < STRETCH_COOLDOWN_MIN * 60) return null;
    if (sittingSeconds < this.every) return null;
    this.last = now;
    return STRETCH_TIPS[this.tipIndex++ % STRETCH_TIPS.length];
  }
}

/** All coach decisions in one place. step() is called once per camera picture. */
export class Coach {
  constructor(badSeconds = 10, stretchEveryMin = STRETCH_EVERY_MIN) {
    this.calibrator = new Calibrator();
    this.timer = new BadPostureTimer(badSeconds);
    this.sitting = new SittingTracker();
    this.stretcher = new StretchReminder(stretchEveryMin);
    this.prevPhase = "none";
    this.tip = null;
    this.tipUntil = 0;
  }
  startCalibration(now) { this.calibrator.begin(now); this.timer.reset(); }
  stretched(now) { this.sitting.reset(now); this.tip = null; }

  step(now, features) {
    const phase = this.calibrator.update(features, now);
    let raw = null, reason = null;
    if (phase === "ready" && features) ({ score: raw, reason } = checkPosture(features, this.calibrator.baseline));
    if (phase === "ready" && this.prevPhase !== "ready") { this.sitting.reset(now); this.stretcher.reset(); }
    this.prevPhase = phase;

    if (phase === "ready") this.sitting.update(now, features != null);
    const { smooth, badSeconds, alert } = this.timer.update(raw, now);
    if (phase === "ready" && features) {
      const tip = this.stretcher.update(now, this.sitting.minutes(now) * 60);
      if (tip) { this.tip = tip; this.tipUntil = now + STRETCH_SHOW_SECONDS; }
    }
    if (this.tip && now >= this.tipUntil) this.tip = null;
    return {
      phase, reason, score: smooth, badSeconds, alert,
      sittingMinutes: phase === "ready" ? this.sitting.minutes(now) : 0, tip: this.tip,
    };
  }
}
