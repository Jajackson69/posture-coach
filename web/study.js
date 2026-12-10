// Study recorder: keeps upper-body points at a fixed rate plus self-report events, and writes the CSV.
// No browser code here, so it can be tested with node. Times are seconds since the recording started.

// Only the head and shoulders: the posture features use nothing else, and arms are often out of the picture
export const POINTS = { nose: 0, l_eye: 2, r_eye: 5, l_ear: 7, r_ear: 8, l_shoulder: 11, r_shoulder: 12 };
export const COLUMNS = ["participant", "t", "event", "value",
  ...Object.keys(POINTS).flatMap((n) => ["x", "y", "z", "v"].map((a) => `${n}_${a}`))];
export const EVENTS = ["start", "calibrated", "tired", "kss", "hidden", "visible", "end"];

/** Participant codes: S-7K3Q (made by the page) or P07 (given by the researcher). Never a name. */
export const validId = (id) => /^(S-[A-HJ-NP-Z2-9]{4}|P\d{2,3})$/.test(id);

const CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // no 0/O or 1/I, easy to write down
export function makeId(random = (n) => crypto.getRandomValues(new Uint8Array(n))) {
  return "S-" + [...random(4)].map((b) => CODE_CHARS[b % CODE_CHARS.length]).join("");
}

export class StudyRecorder {
  constructor(participant, hz = 10) {
    if (!validId(participant)) throw new Error("Participant code must look like S-7K3Q or P07");
    this.participant = participant;
    this.step = 1 / hz;
    this.next = 0;
    this.rows = [];
    this.tiredAt = null;
    this.sent = 0; // rows already uploaded
  }

  /** The rows not uploaded yet, as a CSV with header. Call markSent(upto) only after the upload worked. */
  pending() {
    const upto = this.rows.length;
    if (upto === this.sent) return null;
    return { csv: [COLUMNS, ...this.rows.slice(this.sent, upto)].map((r) => r.join(",")).join("\n") + "\n", upto };
  }
  markSent(upto) { this.sent = Math.max(this.sent, upto); }

  /** Keeps one sample per 1/hz seconds. `landmarks` is BlazePose's list of 33 points, or null. */
  sample(t, landmarks) {
    if (t < this.next) return false;
    this.next = t + this.step;
    const values = Object.values(POINTS).flatMap((i) => {
      const p = landmarks?.[i];
      return p ? [p.x, p.y, p.z, p.visibility].map((v) => round(v)) : ["", "", "", ""];
    });
    this.rows.push([this.participant, round(t, 2), "", "", ...values]);
    return true;
  }

  event(t, name, value = "") {
    if (!EVENTS.includes(name)) throw new Error(`Unknown event ${name}`);
    if (name === "tired" && this.tiredAt == null) this.tiredAt = t;
    this.rows.push([this.participant, round(t, 2), name, value, ...COLUMNS.slice(4).map(() => "")]);
  }

  toCSV() {
    return [COLUMNS, ...this.rows].map((r) => r.join(",")).join("\n") + "\n";
  }
}

function round(v, digits = 5) {
  return v == null || Number.isNaN(v) ? "" : Number(v.toFixed(digits));
}
