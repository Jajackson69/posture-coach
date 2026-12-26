# Posture Coach: improvement plan

Written 17 November 2026, after the teacher feedback. The plan follows the pipeline from AI Lecture 5
(problem → data → features → model → evaluation) and the "data, algorithms, metrics" triangle from Lecture 1.

---

## 0. Where the project stands today

| Area | What exists | Usable for the new research? |
|---|---|---|
| App | Webcam → BlazePose → 4 posture checks → smoothing + timer → warnings and stretch tips. Personal calibration (median of 5 s). | **Yes.** This is the product, keep it. |
| "Tiredness" in the app | A score made from sitting time + posture drift + time in bad posture. | **No.** This is the definition the teachers rejected. It must stop being called tiredness. |
| Fixed vs adaptive coach + `compare_log.py` | Works, 27 tests pass. | Partly. It compares warnings, not tiredness. Keep it as a product feature, not as the main research. |
| Data | `posture_log.csv`: about 8 minutes from 4 short runs. The older log: about 4 minutes. All from you, mostly demo mode. | **No.** One person, no self-reported tiredness, 1 Hz summary numbers only (no raw landmarks). |
| Research | Part 1 learning plan, sources list, 2 decks. | The research question needs rewriting (section 1). |
| Visuals | Pipeline diagram, simulated chart, numbers slide. | The diagram yes; the simulated chart gets replaced by real data. |
| Missing | Self-report labels, more participants, raw landmark recordings, protocol, consent form, statistics, a trained model, an honest evaluation, real photos and screenshots. | |

`README.md` is no longer in the project folder. It may have been moved or deleted.

---

## 1. The new framing

**Product.** Posture Coach helps students who study for hours at a laptop. It learns their own
upright posture, warns them when they slouch for a while, and reminds them to take breaks. It needs
no extra hardware and never stores video.

**Research question (new):**
> Are posture and movement patterns measured with a laptop webcam related to a student's
> *self-reported* tiredness, and can a model recognise tired periods in students it has never seen?

**Sub-questions:**
1. Which webcam features (distances, angles, movement) can be measured reliably while studying?
2. How do these features change between a participant's self-reported "not tired" and "tired" periods?
3. Can a classifier separate tired from not-tired windows for **unseen participants**, and does it beat
   simple baselines?
4. What does this mean for the product: can the coach adapt to tiredness, or only to posture?

**Key principle (from the feedback):** posture measurements are the *inputs*. Self-reported tiredness
is the *label*. They are recorded separately, and only the data decides whether they are related.
No angle is ever "proof" of tiredness.

**Change to the app:** rename the current "Tiredness %" to **"Posture drift"**, because that is what it
measures. The real tiredness estimate comes later from the trained model, if the data supports one.

---

## 2. Ground truth: self-reported tiredness

- The participant sits upright and works normally (same task for everyone, e.g. reading or a study assignment).
- When they **first feel tired**, they press **T**. The app stores the time. This is the main label.
- **Optional extra:** every 10 minutes a small prompt asks "How tired are you? 1–5". This gives more
  than one label per person and shows *how* tiredness grows. The downside is that it interrupts the
  participant. **Your decision** (my recommendation: use it; it makes the analysis much stronger).
- Windows **before** the T press are labelled "not tired" and windows **after** it "tired". The 2 minutes
  around the press are left out, because the exact moment someone becomes tired is fuzzy.
- Participants who never press T stay "not tired" the whole session. That is a valid result.

**The confound to watch (important for your defence):** "tired" always comes *later* in a session. A model
could score well just by learning "late in the session = tired", without using posture at all. So we:
1. add a dummy model that only uses **minutes since start**, and
2. only claim posture helps if the posture model **beats that dummy** on unseen participants.

---

## 3. Data collection protocol

| Step | Plan |
|---|---|
| Recruitment | Ask a whole class through the teacher. Participation is voluntary. People can stop any time without giving a reason. No reward linked to the outcome. |
| Consent | A one-page consent form: what is recorded, what is **not** recorded (no video), codes instead of names (pseudonymous), the right to have data deleted. Signed on paper and kept apart from the data. Check with your teacher whether Fontys needs an ethics check. |
| Setup | Laptop on a normal table. Webcam at about eye height and 50–70 cm away. Seen from the front, head and both shoulders visible. Light from the front, not a window behind. A photo of the setup (without the participant's face, or with consent). |
| Duration | 45–60 minutes per participant. Tiredness needs time, so shorter sessions risk nobody pressing T. Same task for everyone. |
| Start posture | Sit upright, then a 5 s calibration (as now) plus the first 2 minutes as each person's own baseline. |
| Self-report | T when first feeling tired (+ the optional 1–5 prompt every 10 min). |
| What is recorded | Raw upper-body BlazePose landmarks (nose, eyes, ears, shoulders: x, y, z, visibility; arms left out on teacher feedback) at 10 frames per second, plus the T events and ratings. Everything else is calculated afterwards. |
| Storage | One CSV per participant (`P01.csv`, ...) plus a metadata file (glasses yes/no, chair type, camera distance, time of day). No names, no video. |
| Coaching during the study | **Off.** Warnings would make people sit straighter and spoil the data. The app only records. |

**How many people?** Lecture 1: "200 is better than 100". For a test on unseen participants, **at least 15–20
people** is a realistic minimum. One class is a good target. First a **pilot with 2–3 people**, to catch
problems before the whole class.

---

## 4. The mathematics behind it (for the report and your defence)

Every section uses real numbers from the collected data once it exists.

1. **Coordinate systems and pose estimation.** BlazePose gives each point as (x, y) between 0 and 1
   (a fraction of image width and height), z as relative depth, and a visibility score. Pixels:
   `px = x · width`, `py = y · height`. How BlazePose works: a detector finds the person, then a CNN
   (Lecture 4: convolution, pooling) predicts 33 keypoints. This is the "IPO / modular" approach from
   Lecture 4: model 1 gives keypoints, model 2 classifies (like the horse lameness example).
2. **Geometric features.**
   - Distance: `d = √((x₂−x₁)² + (y₂−y₁)²)`.
   - Angle: `θ = atan2(y₂−y₁, x₂−x₁)`.
   - Normalisation: divide by shoulder width, so the features don't change when someone sits closer.
3. **Personal normalisation.** z-score against the participant's own first 2 minutes:
   `z = (x − μ_baseline) / σ_baseline`. This is what makes the model about *changes in a person*,
   not about body shape.
4. **Statistics and distributions.**
   - Mean, standard deviation and variance.
   - Histograms of each feature for tired vs not-tired windows.
   - Effect size (Cohen's d) per feature.
   - A test per participant (Wilcoxon / Mann–Whitney) to check whether the difference could be chance.
5. **Time series (Lecture 5).**
   - Cut the 10 Hz signal into 60 s windows.
   - Per window: rolling mean, standard deviation (how much someone moves or fidgets), slope (trend, via
     least squares), differences and lags.
   - Never feed raw data; use aggregates and differences (Lecture 5's own tip).
6. **Machine learning.**
   - **Dummy baselines** (Lecture 3, slide 61: "check your metrics on silly predictors"): majority class,
     and minutes-since-start.
   - **Logistic regression:** `p = σ(w·x + b)`, trained by minimising log-loss with gradient descent. It is
     easy to explain, and its weights show which features matter.
   - **Random forest:** many decision trees that vote. It can find non-linear patterns, and it shows
     which features it relies on most.
   - **Small neural network (MLP, Lecture 2)** only if there is enough data. LSTM / 1D-CNN only with much
     more data than one class gives, so most likely not.
   - Why this order: start simple, then make it fancier only if the metrics improve (Lecture 5, slide 57).
7. **Training, validation and testing.**
   - **Leave-one-participant-out cross-validation:** train on all people but one, test on that one,
     repeat for everyone. No participant is ever in both train and test. That is the honest answer to
     "does it work on people it has never seen?"
   - Windows from one person are never shuffled across sets (Lecture 5: time-series rows are dependent).
8. **Metrics (Lecture 3).**
   - Confusion matrix.
   - Accuracy, precision, recall and F1.
   - ROC AUC.
   - Balanced accuracy, because there will be fewer "tired" windows than "not tired" ones.
   - Every formula is shown with real counts from our confusion matrix.

---

## 5. Evaluation deliverables

- Per-participant plots: each feature over time, with the T press marked.
- Tired vs not-tired comparison per feature: box plots + effect sizes.
- Model comparison table: dummy, time-only, logistic regression, random forest, with leave-one-out scores.
- A confusion matrix for the best model.
- Examples of correct and incorrect predictions, with what the posture looked like (a landmark drawing, not video).
- An honest conclusion. If posture does not predict self-reported tiredness better than time alone,
  that is the result, and we report it.

---

## 6. Visual material

| Visual | Who makes it |
|---|---|
| Screenshots of the app (calibration, good, warning, stretch tip) | You (an export button can be added to the app) |
| Photo of the test setup | You |
| Examples of sitting postures: landmark drawings from real data, faces not needed | Script |
| Body landmark diagram (which of the 33 points are used) | Script |
| System and data-collection diagrams | Script |
| Model pipeline diagram | Script |
| All graphs and tables from section 5 | Analysis notebook |

---

## 7. Phases

| # | Phase | Who | Result |
|---|---|---|---|
| 1 | **Study mode** in the app: participant ID, raw landmark recording at 10 Hz, T key (+ optional rating prompt), coaching off. Rename "Tiredness" to "Posture drift". Protocol document + consent form. | Me | The app is ready for data collection |
| 2 | **Pilot** with 2–3 people, then check the data quality together | You, then both | Fixes before the big test |
| 3 | **Class session** | You | 15–20+ recordings |
| 4 | **Analysis notebook:** data cleaning, features, statistics, models, leave-one-out evaluation, all figures | Me, explaining each step | Real results |
| 5 | **Report + presentation** with real visuals, formulas and results | Both | Final documents |

Part 1 planned the experiment for weeks 12–15, so phases 1 and 2 should start now.

## Decisions for you

1. Add the 1–5 rating prompt every 10 minutes, or only the T press? (Recommended: both.)
2. Session length 45 or 60 minutes? (Depends on what the class schedule allows.)
3. Rename "Tiredness" to "Posture drift" in the app? (Recommended: yes.)
