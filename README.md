# Smart Posture Coach

A webcam posture coach that **learns your own good posture** and warns you when you slouch for a while.
It is also a research tool: it investigates whether posture and movement are related to a student's
**self-reported** tiredness. Fontys, minor High Tech AI-Systems.

**Try it:** https://jajackson69.github.io/posture-coach/ (Chrome or Edge). Allow the camera, follow the setup checklist and press *Calibrate*.
The video never leaves your laptop: BlazePose runs inside the browser, and only numbers are used.
In Chrome or Edge you can also **install it as an app** (the install icon in the address bar).

## How it works

```
webcam → BlazePose (33 body points) → 4 posture checks against YOUR baseline → smoothing + timer → warning / stretch tip
                                                       ↑
                                    5 s calibration (median of your upright posture)
```

| Check | Meaning |
|---|---|
| head sinks | ears get closer to the shoulders (relative to shoulder width) |
| leans in | shoulders look bigger, so you moved closer to the screen |
| shoulders uneven | the shoulder line tilts |
| head tilted | the ear line tilts |

A short movement (picking up a coffee) is ignored. The warning comes only after about 10 s of bad posture.

## Parts

| Folder / file | What it is |
|---|---|
| `web/` | The browser app: coach mode and study mode (tiredness self-report, upload under a code). See `web/README.md`. |
| `posture_coach.py` | The original desktop app (Python + OpenCV + MediaPipe), with an adaptive coach and a fixed coach for comparison |
| `analysis/` | Study data → 60 s windows → statistics → models, tested leave-one-participant-out |
| `docs/` | Improvement plan, build plan, study protocol |

## Research design (short)

- **Ground truth = self-report only:** a T press when first feeling tired, plus a 1–9 Karolinska Sleepiness Scale rating every 10 minutes.
  Posture is never used as proof of tiredness.
- **Features:** distances and angles divided by shoulder width, as z-scores against each person's own first 2 minutes.
- **Models:** a dummy, time-only, logistic regression and a random forest, each tested on participants the model has never seen.
- **Honesty check:** posture only counts as useful if it beats the *time-only* model (tired always comes later in a session).

## Run it

```
# web version, locally
python -m http.server 8765 --directory web          # then open http://localhost:8765

# tests
node --test web/tests/coach.test.js                 # web logic (same numbers as the Python app)
python test_posture_logic.py                        # desktop app logic
python analysis/test_analysis.py                    # analysis pipeline, on FAKE data only

# desktop app
pip install -r requirements.txt
python posture_coach.py --speed 60 --bad-seconds 5  # demo mode
```

No real study results yet: data collection with a class is the next step.
