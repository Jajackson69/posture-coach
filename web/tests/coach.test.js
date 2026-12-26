// Run with: node --test web/tests
import { test } from "node:test";
import assert from "node:assert/strict";
import { getFeatures, checkPosture, setupChecks, Calibrator, BadPostureTimer, SittingTracker, StretchReminder,
  Coach, STRETCH_TIPS, median } from "../coach.js";
import { StudyRecorder, COLUMNS, validId, makeId } from "../study.js";

const W = 640, H = 480;

/** Fake BlazePose points for someone facing the camera (same as makePose in test_posture_logic.py). */
function makePose({ scale = 1, earDrop = 0, shoulderDy = 0, headDy = 0, visibility = 0.99 } = {}) {
  const pts = Array.from({ length: 33 }, () => ({ x: 0.5, y: 0.5, z: 0, visibility }));
  const cx = 0.5, shY = 0.6, half = 0.15 * scale, earY = shY - 0.2 * scale + earDrop;
  pts[11] = { x: cx - half, y: shY - shoulderDy / 2, z: 0, visibility };
  pts[12] = { x: cx + half, y: shY + shoulderDy / 2, z: 0, visibility };
  pts[7] = { x: cx - 0.07, y: earY - headDy / 2, z: 0, visibility };
  pts[8] = { x: cx + 0.07, y: earY + headDy / 2, z: 0, visibility };
  pts[0] = { x: cx, y: earY + 0.03, z: 0, visibility };
  return pts;
}
const features = (o) => getFeatures(makePose(o), W, H);

test("same numbers as the Python app", () => {
  // Expected values printed by posture_coach.py for the same fake poses
  const f = features();
  assert.ok(Math.abs(f.neck - 0.5) < 1e-9 && Math.abs(f.size - 0.3) < 1e-9);
  const { score, reason } = checkPosture(features({ earDrop: 0.03 }), f);
  assert.equal(reason, "head_sinks");
  assert.ok(Math.abs(score - 1.0) < 1e-9, score);
});

test("each check finds its own problem", () => {
  const base = features();
  assert.equal(checkPosture(base, base).score, 0);
  assert.equal(checkPosture(features({ earDrop: 0.05 }), base).reason, "head_sinks");
  assert.equal(checkPosture(features({ scale: 1.3 }), base).reason, "leans_in");
  assert.equal(checkPosture(features({ shoulderDy: 0.06 }), base).reason, "shoulders_uneven");
  assert.equal(checkPosture(features({ headDy: 0.04 }), base).reason, "head_tilted");
  assert.ok(checkPosture(features({ earDrop: 0.005 }), base).score < 0.8); // small moves stay good
});

test("setup checks pass for a good setup and name the problem otherwise", () => {
  const ok = (pose) => setupChecks(pose, W, H).every((c) => c.ok);
  assert.ok(ok(makePose()), JSON.stringify(setupChecks(makePose(), W, H)));
  const far = setupChecks(makePose({ scale: 0.6 }), W, H);
  assert.ok(far.some((c) => !c.ok && c.text.includes("closer")));
  assert.ok(setupChecks(makePose({ scale: 2.4 }), W, H).some((c) => !c.ok && c.text.includes("back")));
  assert.ok(setupChecks(makePose({ shoulderDy: 0.1 }), W, H).some((c) => !c.ok && c.text.includes("tilted")));
  assert.ok(!ok(makePose({ visibility: 0.2 })));
  assert.equal(setupChecks(null, W, H)[0].ok, false);
});

test("cannot see the person returns null", () => {
  assert.equal(features({ visibility: 0.2 }), null);
});

test("calibration keeps the median and fails when not seen", () => {
  assert.equal(median([3, 1, 2]), 2);
  const c = new Calibrator();
  c.begin(0);
  let t = 0;
  while (t < 9) { c.update(features(), t); t += 0.1; }
  assert.equal(c.phase(t), "ready");
  const d = new Calibrator();
  d.begin(0);
  for (t = 0; t < 9; t += 0.1) d.update(null, t);
  assert.equal(d.phase(t), "none");
  assert.ok(d.message);
});

test("short dip gives no alert, long bad posture does", () => {
  const timer = new BadPostureTimer(10);
  let alert = false;
  for (let t = 0; t < 5; t += 0.1) alert ||= timer.update(t < 3 ? 2 : 0, t).alert;
  assert.equal(alert, false);
  for (let t = 5; t < 20; t += 0.1) alert ||= timer.update(2, t).alert;
  assert.equal(alert, true);
});

test("a break resets sitting time, a short absence does not", () => {
  const s = new SittingTracker();
  s.reset(0);
  s.update(600, true);
  s.update(610, false); s.update(640, true);   // away 30 s
  assert.ok(s.minutes(640) > 10);
  s.update(700, false); s.update(770, true);   // away 70 s
  assert.ok(s.minutes(770) < 0.1);
});

test("stretch tip after 30 minutes, then a cooldown", () => {
  const r = new StretchReminder();
  assert.equal(r.update(600, 600), null);
  assert.ok(STRETCH_TIPS.includes(r.update(1800, 1800)));
  assert.equal(r.update(1860, 1860), null);
  assert.ok(r.update(2400, 2400));
});

test("full coach session: coffee dip is quiet, slouching warns", () => {
  const coach = new Coach(10);
  let t = 0;
  coach.startCalibration(t);
  for (; t < 9; t += 0.1) coach.step(t, features());
  let alerts = 0;
  for (; t < 60; t += 0.1) alerts += coach.step(t, features({ earDrop: t > 30 && t < 33 ? 0.08 : 0 })).alert;
  assert.equal(alerts, 0);
  for (; t < 90; t += 0.1) alerts += coach.step(t, features({ earDrop: 0.08 })).alert;
  assert.ok(alerts > 0);
});

test("study recorder: 10 samples per second, events and CSV shape", () => {
  assert.ok(validId("P07") && validId("S-7K3Q") && !validId("Jackson") && !validId("P7") && !validId("S-7K3O"));
  assert.throws(() => new StudyRecorder("Jackson"));
  const r = new StudyRecorder("P07", 10);
  r.event(0, "start");
  let kept = 0;
  for (let t = 0; t < 2; t += 1 / 30) kept += r.sample(t, t < 1 ? makePose() : null); // 30 fps camera
  assert.ok(kept >= 19 && kept <= 21, kept);
  r.event(1.5, "tired"); r.event(1.7, "tired");
  r.event(1.8, "kss", 7);
  assert.equal(r.tiredAt, 1.5);                       // the first press is the label
  const lines = r.toCSV().trim().split("\n");
  assert.equal(lines[0], COLUMNS.join(","));
  assert.ok(!/elbow|wrist/.test(lines[0]), "arms are not recorded");
  assert.ok(lines.every((l) => l.split(",").length === COLUMNS.length));
  assert.ok(lines.some((l) => l.startsWith("P07,1.8,kss,7,")));
  assert.throws(() => r.event(2, "nap"));
});

test("participant codes and upload parts never lose or repeat rows", () => {
  const id = makeId();
  assert.ok(validId(id), id);
  assert.equal(makeId(() => [0, 1, 2, 31]), "S-ABC9");
  const r = new StudyRecorder(id);
  r.event(0, "start");
  const first = r.pending();
  r.event(1, "kss", 4);                               // arrives while the first upload is running
  r.markSent(first.upto);
  const second = r.pending();
  assert.equal(second.csv.trim().split("\n").length, 2); // header + only the kss row
  assert.ok(second.csv.includes(",kss,4,"));
  // a failed upload: nothing marked, so the same rows come again next time
  assert.equal(r.pending().upto, second.upto);
  r.markSent(second.upto);
  assert.equal(r.pending(), null);
});
