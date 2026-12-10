// Browser side: camera, BlazePose, drawing, keys and downloads. The decisions live in coach.js and study.js.
import { PoseLandmarker, FilesetResolver } from "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.2.2/vision_bundle.mjs";
import { Coach, getFeatures, setupChecks, REASON_TEXT, NOSE, L_EAR, R_EAR, L_SHOULDER, R_SHOULDER } from "./coach.js";
import { StudyRecorder, makeId } from "./study.js";
import { SUPABASE_URL, SUPABASE_KEY, BUCKET, UPLOAD_EVERY, QUESTIONNAIRE_URL, QUESTIONNAIRE_CODE_ENTRY } from "./config.js";

const WASM = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.2.2/wasm";
const MODEL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task";
const KSS_EVERY = 600; // seconds between sleepiness questions
const KSS_TEXT = { 1: "Extremely alert", 3: "Alert", 5: "Neither alert nor sleepy",
  7: "Sleepy, but no effort to stay awake", 9: "Very sleepy, fighting sleep" };
const COLORS = { green: "#2f9e57", yellow: "#d69e2e", orange: "#dd6b20", red: "#c53030" };

const $ = (id) => document.getElementById(id);
const video = document.createElement("video");
video.playsInline = true; video.muted = true;
const ctx = $("canvas").getContext("2d");

let landmarker = null, mode = null, coach = null, running = false;
let rec = null, t0 = 0, total = 0, calibratedAt = 0, calibrated = false, nextKss = Infinity, ended = false, downloaded = false;
let lastAlert = false, lastTip = null, nextReminder = 0, cameraUntil = 0, audio = null;
const REMIND_EVERY = 60;   // seconds between reminders while the posture stays bad
const CAMERA_AFTER = 30;   // seconds the camera picture stays visible after calibration
let pcode = null, supabase = null, uploading = false, nextUpload = Infinity, sessionStamp = "";

const now = () => performance.now() / 1000;
const studyTime = () => now() - t0;
const show = (id) => ["home", "setup", "stage"].forEach((s) => ($(s).hidden = s !== id));
const setStatus = (text, detail = "") => { $("status").textContent = text; $("detail").textContent = detail; };
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
// Local date and time like 2026-12-10T14-33-05 (toISOString alone gives UTC, an hour off in the Netherlands)
const localStamp = () => {
  const d = new Date();
  return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19).replace(/:/g, "-");
};

// ---------- start ----------
$("go-coach").onclick = () => begin("coach");
$("go-study").onclick = () => {
  pcode ??= makeId();
  $("pcode").textContent = pcode;
  show("setup");
};
$("setup-back").onclick = () => show("home");
$("setup-form").onsubmit = (e) => {
  e.preventDefault();
  rec = new StudyRecorder(pcode);
  sessionStamp = localStamp();
  total = Number($("minutes").value) * 60;
  $("total").textContent = clock(total);
  begin("study");
};

async function begin(m) {
  mode = m;
  show("stage");
  setStatus("Loading the pose model…", "The first time this takes a few seconds.");
  try {
    landmarker ??= await createLandmarker();
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { width: 640, height: 480, facingMode: "user" }, audio: false }); // front camera on phones
    video.srcObject = stream;
    await video.play();
  } catch (err) {
    const blocked = err?.name === "NotAllowedError";
    setStatus(blocked ? "The camera is blocked." : "Could not start.",
      blocked ? "Allow the camera in the address bar, then reload the page." : String(err?.message ?? err));
    return;
  }
  coach = new Coach(10);
  $("coach-controls").hidden = false;
  $("notify").hidden = mode !== "coach";
  setStatus("Set up your camera, then press Calibrate", "Sit upright, as you normally work.");
  if (mode === "study") {
    t0 = now();
    // the picture size is needed to turn x and y fractions into true distances and angles in the analysis
    rec.event(0, "start", `${video.videoWidth}x${video.videoHeight}`);
  }
  running = true;
  loop();
}

async function createLandmarker() {
  const files = await FilesetResolver.forVisionTasks(WASM);
  try {
    return await make(files, "GPU");
  } catch {
    return make(files, "CPU"); // some laptops have no usable WebGL
  }
}
const make = (files, delegate) => PoseLandmarker.createFromOptions(files, {
  baseOptions: { modelAssetPath: MODEL, delegate }, runningMode: "VIDEO", numPoses: 1 });

// ---------- main loop ----------
// Visible page: one step per animation frame. Hidden page: no frames, and Chrome slows page timers to once a
// minute after 5 minutes, so a worker (whose timers keep running) ticks the coach once per second instead.
let framePending = false;
const ticker = new Worker(URL.createObjectURL(new Blob(["setInterval(() => postMessage(0), 1000)"], { type: "text/javascript" })));
ticker.onmessage = () => { if (document.hidden) loop(); };
document.addEventListener("visibilitychange", () => schedule());

function schedule() {
  if (framePending || document.hidden || !running) return;
  framePending = true;
  requestAnimationFrame(() => { framePending = false; loop(); });
}

function loop() {
  if (!running) return;
  if (video.readyState >= 2) {
    const result = landmarker.detectForVideo(video, performance.now());
    const lm = result.landmarks?.[0] ?? null;
    const f = lm ? getFeatures(lm, video.videoWidth, video.videoHeight) : null;
    const color = mode === "coach" ? coachStep(f) : studyStep(lm, f);
    showChecks(lm);
    if (!$("view").classList.contains("camera-off") && !document.hidden) draw(lm, f ? color : COLORS.orange);
  }
  schedule();
}

/** The setup checklist, shown until calibration starts. */
function showChecks(lm) {
  const visible = coach.calibrator.phase(now()) === "none" && !(mode === "study" && calibrated);
  $("checks").hidden = !visible;
  if (!visible) return;
  const html = setupChecks(lm, video.videoWidth, video.videoHeight)
    .map((c) => `<li class="${c.ok ? "ok" : ""}">${c.text}</li>`).join("");
  if ($("checks").innerHTML !== html) $("checks").innerHTML = html; // texts are our own constants
}

function draw(lm, color) {
  const w = video.videoWidth, h = video.videoHeight;
  if (!w) return;
  if ($("canvas").width !== w) { $("canvas").width = w; $("canvas").height = h; }
  ctx.save();
  ctx.scale(-1, 1); // mirror, like a real mirror
  ctx.drawImage(video, -w, 0, w, h);
  ctx.restore();
  if (!lm) return;
  const xy = (i) => [(1 - lm[i].x) * w, lm[i].y * h];
  const mid = (a, b) => [(xy(a)[0] + xy(b)[0]) / 2, (xy(a)[1] + xy(b)[1]) / 2];
  ctx.strokeStyle = ctx.fillStyle = color;
  ctx.lineWidth = 4;
  for (const [a, b] of [[xy(L_EAR), xy(R_EAR)], [xy(L_SHOULDER), xy(R_SHOULDER)],
    [mid(L_EAR, R_EAR), mid(L_SHOULDER, R_SHOULDER)]]) {
    ctx.beginPath(); ctx.moveTo(...a); ctx.lineTo(...b); ctx.stroke();
  }
  for (const i of [NOSE, L_EAR, R_EAR, L_SHOULDER, R_SHOULDER]) {
    ctx.beginPath(); ctx.arc(...xy(i), 7, 0, 2 * Math.PI); ctx.fill();
  }
}

// ---------- coach mode ----------
function coachStep(f) {
  const wasReady = coach.prevPhase === "ready";
  const s = coach.step(now(), f);
  const ready = s.phase === "ready";
  if (ready && !wasReady) cameraUntil = now() + CAMERA_AFTER;
  // The camera picture goes away after calibration: seeing yourself changes how you sit, and distracts
  $("view").classList.toggle("camera-off", ready && now() >= cameraUntil);
  $("show-camera").hidden = !ready || now() < cameraUntil;
  $("bar").hidden = !ready || !f;
  $("alert").hidden = !s.alert;
  $("stretch").hidden = !s.tip;
  $("tip").textContent = s.tip ?? "";
  if (s.phase === "none") setStatus("Set up your camera, then press Calibrate",
    coach.calibrator.message || "Sit upright, as you normally work.");
  else if (s.phase === "countdown") setStatus(`Sit up straight… ${Math.ceil(coach.calibrator.secondsLeft(now()))}`);
  else if (s.phase === "recording") setStatus(`Hold still: ${Math.ceil(coach.calibrator.secondsLeft(now()))} s`);
  else if (!f) setStatus("I cannot see your ears and shoulders", "Sit a bit further back.");
  else {
    const reason = REASON_TEXT[s.reason];
    if (s.score < 0.8) setStatus("Good posture");
    else if (s.score < 1) setStatus(`Careful: ${reason}`);
    else setStatus(`Bad posture (${Math.round(s.badSeconds)} s): ${reason}`);
    $("detail").textContent = `Sitting ${Math.floor(s.sittingMinutes)} min since your last break`;
    const fill = Math.min(s.score, 1.5) / 1.5;
    $("fill").style.width = `${fill * 100}%`;
    $("fill").style.background = s.score < 0.8 ? COLORS.green : s.score < 1 ? COLORS.yellow : COLORS.red;
  }
  // Warning: at the start and then every minute while it lasts; a sound, the tab title, and a
  // notification whenever the page is not in front (hidden tab OR another window on top)
  if (s.alert && (!lastAlert || now() >= nextReminder)) {
    const minutes = Math.floor(s.badSeconds / 60);
    const text = minutes ? `Still in a bad posture: ${minutes} min` : "Straighten up!";
    $("alert").textContent = text;
    chime();
    const reason = REASON_TEXT[s.reason];
    if (away()) notify(text, `${reason[0].toUpperCase()}${reason.slice(1)}.`); // "You lean toward the screen."
    nextReminder = now() + REMIND_EVERY;
  }
  if (!s.alert) $("alert").textContent = "Straighten up!";
  document.title = s.alert ? "⚠ Straighten up! · Posture Coach" : "Posture Coach";
  if (s.tip && s.tip !== lastTip) { chime(); if (away()) notify("Time to stretch", s.tip); }
  lastAlert = s.alert; lastTip = s.tip;
  if (!ready) return COLORS.green;
  return s.alert ? COLORS.red : s.score < 0.8 ? COLORS.green : s.score < 1 ? COLORS.yellow : COLORS.orange;
}

const away = () => document.hidden || !document.hasFocus();

function notify(title, body) {
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  // one tag: a new warning replaces the old one instead of piling up; renotify makes it pop again
  new Notification(title, { body, tag: "posture-coach", renotify: true, icon: "icon-192.png" });
}

/** A soft two-note chime (no sound file needed). Browsers only allow sound after a click, see unlockSound. */
function chime() {
  if (!audio || audio.state !== "running") return;
  const t = audio.currentTime;
  for (const [freq, at] of [[660, 0], [880, 0.18]]) {
    const osc = audio.createOscillator(), gain = audio.createGain();
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0, t + at);
    gain.gain.linearRampToValueAtTime(0.12, t + at + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.001, t + at + 0.5);
    osc.connect(gain).connect(audio.destination);
    osc.start(t + at); osc.stop(t + at + 0.55);
  }
}
function unlockSound() {
  audio ??= new AudioContext();
  audio.resume();
}

function calibrate() {
  unlockSound();
  coach?.startCalibration(now());
}
$("calibrate").onclick = calibrate;
$("stretched").onclick = () => coach?.stretched(now());
$("show-camera").onclick = () => { cameraUntil = now() + 15; };
$("notify").onclick = async () => {
  if (!("Notification" in window)) return alert("This browser cannot show notifications.");
  const p = await Notification.requestPermission();
  $("notify").textContent = p === "granted" ? "Notifications on" : "Notifications blocked (allow them in the address bar)";
  if (p === "granted") notify("Notifications are on", "You will get a message like this when your posture needs attention.");
};

// ---------- study mode ----------
function studyStep(lm, f) {
  const t = studyTime();
  rec.sample(t, lm);
  if (!calibrated) {
    const phase = coach.calibrator.update(f, now());
    if (phase === "ready") {
      calibrated = true;
      calibratedAt = t; // the session clock and its length count from here, not from the camera setup
      rec.event(t, "calibrated");
      $("view").hidden = true; // seeing yourself changes how you sit, so the preview goes away
      $("coach-controls").hidden = true;
      $("study-panel").hidden = false;
      setStatus("Recording", "Work on your task. Press T as soon as you first feel tired.");
      askKss();
      nextKss = t + KSS_EVERY;
      nextUpload = t + UPLOAD_EVERY;
      $("upload").textContent = SUPABASE_URL ? "" : "Test mode: no upload. Use the download button at the end.";
    } else if (phase === "none") {
      setStatus("Set up your camera, then press Calibrate",
        coach.calibrator.message || "Sit upright, as you normally work.");
    } else {
      setStatus(phase === "countdown" ? "Sit upright and look at the screen" : "Hold still",
        `${Math.ceil(coach.calibrator.secondsLeft(now()))} s`);
    }
    return COLORS.green;
  }
  $("elapsed").textContent = clock(t - calibratedAt);
  if (t >= nextKss && !$("kss").open) { askKss(); nextKss += KSS_EVERY; }
  if (t >= nextUpload) { nextUpload = t + UPLOAD_EVERY; upload(); }
  if (t - calibratedAt >= total) finish();
  return COLORS.green;
}

function markTired() {
  if (!calibrated || ended) return;
  rec.event(studyTime(), "tired");
  $("tired").disabled = true;
  $("tired").textContent = "Noted. Thank you!";
}
$("tired").onclick = markTired;

// The 1–9 sleepiness question
for (let k = 1; k <= 9; k++) {
  const b = document.createElement("button");
  b.innerHTML = `<b>${k}</b> ${KSS_TEXT[k] ?? ""}`;
  b.onclick = () => answerKss(k);
  $("kss-options").append(b);
}
function askKss() { $("kss").showModal(); }
function answerKss(k) {
  rec.event(studyTime(), "kss", k);
  $("kss").close();
}
$("kss").oncancel = (e) => e.preventDefault(); // the question must be answered

$("save-now").onclick = () => download();
$("finish").onclick = () => { if (confirm("Finish the session now?")) finish(); };

async function finish() {
  if (ended) return;
  ended = true; running = false;
  rec.event(studyTime(), "end");
  video.srcObject?.getTracks().forEach((track) => track.stop());
  $("tired").hidden = true;
  $("finish").disabled = true;
  if (QUESTIONNAIRE_URL) {
    const params = new URLSearchParams({ usp: "pp_url", [QUESTIONNAIRE_CODE_ENTRY]: rec.participant });
    $("questionnaire").href = `${QUESTIONNAIRE_URL}?${params}`;
    $("questionnaire").hidden = false;
  }
  setStatus("Session finished. Sending your data…");
  while (uploading) await new Promise((r) => setTimeout(r, 200)); // let a running upload finish first
  if (await upload()) {
    setStatus("Session finished. Thank you!", `Your data was sent. Your code is ${rec.participant}. You can close this page.`);
  } else {
    $("upload").textContent = "";
    setStatus(SUPABASE_URL ? "Session finished, but the data could not be sent." : "Session finished (test mode, no upload).",
      "A file is being downloaded. Please give it to the researcher.");
    download();
  }
}

/** Sends the rows not sent yet. Returns true when nothing is left to send. */
async function upload() {
  if (!SUPABASE_URL || uploading) return false;
  const p = rec.pending();
  if (!p) return true;
  uploading = true;
  try {
    if (!supabase) {
      const { createClient } = await import("https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.119.0/+esm");
      supabase = createClient(SUPABASE_URL, SUPABASE_KEY, { auth: { persistSession: false } });
    }
    const gz = await new Response(new Blob([p.csv]).stream().pipeThrough(new CompressionStream("gzip"))).blob();
    // a new name for every try: a retry can never overwrite a file (duplicate rows are removed in the analysis)
    const name = `${rec.participant}/${sessionStamp}/${String(Math.round(studyTime())).padStart(5, "0")}s-${Date.now() % 100000}.csv.gz`;
    const { error } = await supabase.storage.from(BUCKET).upload(name, gz, { contentType: "application/gzip", upsert: false });
    if (error) throw error;
    rec.markSent(p.upto);
    $("upload").textContent = `Data saved to the study (${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}) ✓`;
    return rec.pending() === null;
  } catch (err) {
    console.warn("Upload failed", err);
    $("upload").textContent = "Could not send the data right now. It will try again. Please keep this page open.";
    return false;
  } finally {
    uploading = false;
  }
}

function download() {
  const blob = new Blob([rec.toCSV()], { type: "text/csv" });
  const a = Object.assign(document.createElement("a"), {
    href: URL.createObjectURL(blob),
    download: `${rec.participant}_${localStamp().slice(0, 16)}.csv`,
  });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000); // revoking at once can cancel the download
  if (ended) downloaded = true;
}

document.addEventListener("visibilitychange", () => {
  if (mode !== "study" || !rec || ended) return;
  rec.event(studyTime(), document.hidden ? "hidden" : "visible");
  if (document.hidden && calibrated) upload(); // the page may be closed next, so send what we have
});
window.addEventListener("beforeunload", (e) => {
  const safe = !calibrated || (ended && (rec.pending() === null || downloaded));
  if (mode === "study" && rec && !safe) e.preventDefault(); // do not lose a session by accident
});

// ---------- keys ----------
document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT") return;
  const k = e.key.toLowerCase();
  if ($("kss").open) { if (k >= "1" && k <= "9") answerKss(Number(k)); return; }
  if (k === "c" && !calibrated) calibrate();
  if (mode === "coach" && k === "s") coach?.stretched(now());
  if (mode === "study" && k === "t") markTired();
});
