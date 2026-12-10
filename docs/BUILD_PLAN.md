# Posture Coach: build plan (web version + study)

How all the parts fit together. Written 24 November 2026.

```
                      ┌──────────────── the participant's laptop (browser) ────────────────┐
 posture-coach link → │ webcam → BlazePose (MediaPipe JS) → 33 points per frame             │
 (GitHub Pages)       │                │                                                    │
                      │       ┌────────┴─────────┐                                          │
                      │  COACH mode         STUDY mode                                      │
                      │  calibration,       upper-body points at 10 Hz                      │
                      │  4 checks, warning, + T press + 1–9 rating every 10 min             │
                      │  stretch reminder   coaching OFF  →  download P07.csv               │
                      └───────────────────────────────────────────────┬────────────────────┘
                                         (no video ever leaves the laptop) │ CSV handed in
                                                                           ▼
                                            analysis/ (Python): windows → features → statistics
                                            → models → leave-one-participant-out → figures
```

## Parts

| Part | Files | What it does |
|---|---|---|
| Web app | `web/index.html`, `web/style.css`, `web/app.js` | Camera, BlazePose, screen, keys, download |
| Coach logic | `web/coach.js` | A port of the Python logic: features, calibration (median), 4 checks, smoothing + timer, break detection, stretch reminder. No browser code inside, so it can be tested. |
| Study recorder | `web/study.js` | Builds the CSV rows and events. Tested. |
| Tests | `web/tests/*.test.js` | Run with `node --test web/tests/coach.test.js` (no installs) |
| Analysis | `analysis/analyze.py` | Study CSVs → results, tables and figures |
| Pipeline check | `analysis/fake_data.py` | Makes **fake** CSVs only to check that the analysis runs. Never used for results. |
| Documents | `docs/STUDY_PROTOCOL.md`, `docs/INFORMATION_AND_CONSENT.md` | Session protocol, information sheet + consent form |
| Python desktop app | `posture_coach.py` | Stays as it is. "Tiredness" is renamed to "Posture drift" on screen. |

## Decisions (taken with the recommended defaults)

- **Tiredness = self-report only:** a T press when first feeling tired, plus a 1–9 Karolinska Sleepiness Scale rating every 10 minutes. The app never calculates "tiredness" from posture.
- **The web coach is the product without the fatigue adaptation.** Fatigue adaptation only comes back if the study shows that posture predicts self-reported tiredness. The Python version keeps the adaptive and fixed coaches for reference.
- **Data leaves the laptop only as a CSV download, never video.** There is no server and no database.
- **10 samples per second** of 7 points: nose, both eyes, both ears, both shoulders (arms are not recorded: unused and often out of the picture). Each point has x, y, z and visibility.
- **The study page must stay visible.** Browsers slow down hidden tabs, so the reading task is on paper or a second screen. The app logs `hidden` and `visible` events, so any gaps can be seen in the data.
- **Data loss protection:** a warning before the tab closes, a "Download so far" button at any time, and the download offered automatically at the end.

## Study CSV format (one file per participant)

| Column | Meaning |
|---|---|
| `participant` | e.g. P07 |
| `t` | seconds since the recording started |
| `event` | empty, or `start`, `calibrated`, `tired` (T), `kss` (rating), `hidden`, `visible`, `end` |
| `value` | the KSS rating for `kss` events |
| `nose_x … r_shoulder_v` | 7 points × (x, y, z, visibility). Empty when no person is seen. |

## Order of work

1. Port the coach logic to JS + tests.
2. Web page: coach mode and study mode.
3. Check it in the browser.
4. Protocol + information sheet + consent form.
5. Analysis pipeline, checked on fake data.
6. Rename "Tiredness" in the Python app; steps to put the site online.

## Putting it online (GitHub Pages, free, HTTPS)

You create a GitHub repository, push the `web/` folder, and switch on Pages. Detailed steps are in `web/README.md`.
Pushing anything happens only after you say so.
