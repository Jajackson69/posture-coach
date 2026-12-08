# Posture Coach: what it is, how it works, and how far you can trust it

## 1. The goal of the app (the product)
Students sit at a laptop for hours and rarely notice their own posture while they concentrate.
Posture Coach uses the **webcam they already have** to learn **their own** upright posture in 5 seconds,
then gives a warning when they stay in a worse posture for more than about 10 seconds, and reminds them
to take a break after 30 minutes. It runs in the browser, and **no video ever leaves the laptop**.

**Why it is different from "sit up straight" apps:** they compare everyone with one fixed rule.
Posture Coach compares you with **yourself**, so your body, chair, desk and camera position are part of your reference.

## 2. What I am testing (the research)
**Research question:** are posture and movement, measured with a laptop webcam, related to a student's
**self-reported** tiredness? And can a model recognise tired periods in students it has never seen?

- **What counts as tiredness:** only what the participant says. They press **T** when they first feel tired,
  and answer "how sleepy are you, 1–9?" (the Karolinska Sleepiness Scale) every 10 minutes.
  Posture is **never** used as proof of tiredness: it is what we *test against* that report.
- **Hypothesis:** after the T press, the head sits lower and people move more than in their own first minutes.
- **Null hypothesis:** posture after the T press is no different from before it.

## 3. What I want to achieve
1. A working product that is useful on its own (posture warnings and break reminders).
2. An honest answer to the question. "Posture does **not** predict self-reported tiredness better than time alone"
   is also a valid result.
3. If posture *does* predict tiredness: the coach can later adapt to tiredness (be stricter when you are tired),
   based on data instead of guesses.

## 4. How the posture is calculated (step by step)

**Step 1: body points.** Google's **BlazePose** (a neural network running in the browser) estimates 33 body points
in every camera picture. We use the **ears** and **shoulders**. Each point has:
- x and y as a fraction of the picture (0 to 1),
- a *visibility* score: how sure the model is that it sees the point.
Points with a visibility under 0.5 are ignored.

**Step 2: four numbers per picture.** With pixel positions (x · width, y · height):

| Number | Formula | Meaning |
|---|---|---|
| shoulder width *w* | √((x_L − x_R)² + (y_L − y_R)²) | the ruler for everything else |
| **neck** | (y_shoulders_middle − y_ears_middle) / *w* | how high the ears are above the shoulders |
| **size** | *w* / picture width | how big the shoulders look: closer = bigger |
| **shoulder tilt** | atan2(Δy, Δx) of the shoulder line | degrees, 0 = level |
| **head tilt** | atan2(Δy, Δx) of the ear line | degrees, 0 = level |

**Why divide by shoulder width?** It removes your size and your distance from the camera.
A tall person far away and a small person close by give the same *neck* number if they sit the same way.

**Step 3: calibration (your reference).** For 5 seconds you sit upright. We store the **median** of each number.
We use the median rather than the mean because one bad picture (blinking, moving) cannot pull the median off.

**Step 4: compare with yourself.** Four checks, each divided by its limit (1.0 = at the limit):

| Check | Calculation | Limit |
|---|---|---|
| head sinks | (neck₀ − neck) / neck₀ | 15% lower |
| leans in | size / size₀ − 1 | 20% bigger (about 17% closer) |
| shoulders uneven | \|tilt − tilt₀\| | 8° |
| head tilted | \|headtilt − headtilt₀\| | 10° |

The **posture score** is the worst of the four. The screen also says *which* check it is.

*Worked example:* calibration neck₀ = 0.65; you slouch and neck = 0.55.
(0.65 − 0.55) / 0.65 = 15.4%, and 15.4 / 15 = **1.03**, just over the limit: "head is sinking down".

**Step 5: filter out short movements.**
- **Smoothing:** an exponential moving average, `smooth += (1 − e^(−Δt / 0.5 s)) · (score − smooth)`.
  It reacts within about half a second and ignores single-frame jumps. Because it uses the real time between
  pictures, it behaves the same on a fast and a slow laptop.
- **Hysteresis:** you count as "bad" from 1.0, but only become "good" again below 0.8, so the state does not flicker.
- **Timer:** the warning comes only after **10 seconds** of bad posture in a row, so picking up a coffee does nothing.

## 5. How real and truthful is this?
Be precise when teachers ask. This is what the number **is** and **is not**:

| Statement | True? |
|---|---|
| It measures **change compared with your own upright posture** | ✅ yes, that is the design |
| It is a medical or ergonomic posture score (like RULA/REBA) | ❌ no, those use joint angles that a front camera cannot see |
| It measures your real neck angle in degrees | ❌ no: it is a 2D picture ratio, which goes down when the head drops or bends forward |
| The body points are exact | ❌ no: BlazePose *estimates* them. It is good, but it wobbles a little, more in poor light. |
| The limits (15%, 20%, 8°, 10°) are proven | ❌ no: they are first guesses, to be tuned with the study data |
| It works the same for everyone | ⚠️ not tested yet (see section 7) |
| It has been checked against a real posture measure | ❌ not yet: a next step would be comparing it with an expert's rating or a goniometer on a few people |

**In one sentence for the presentation:** "It is a reliable *change detector* relative to your own reference,
not an absolute posture measurement. The research will show how useful that change is."

## 6. What can falsify or harm the calculation

| Cause | What happens to the numbers | What we do about it |
|---|---|---|
| **Moving the laptop, tilting the screen or changing the chair height after calibration** | The reference no longer fits. Everything looks better or worse than it is. | Calibrate again (C). The study protocol says: don't touch the laptop during the session. |
| **Turning your body sideways** | The shoulders look narrower (×cos of the angle: 30° → 13% narrower), so *neck* goes up about 15% and can **hide** a head drop | Setup check "sit square"; a limitation in the report |
| **Hair over the ears, a hood, a scarf, a high collar** | Ears or shoulders get low visibility; numbers jump or vanish | Setup check "ears and shoulders visible"; windows where the person isn't seen are left out of the analysis |
| **Backlight (window behind), a dark room** | Lower visibility, more wobble | Protocol: light from the front |
| **Hand on the chin, leaning on an arm** | The ear or shoulder point can jump | The 10 s timer and smoothing absorb short moments; long ones count as posture change (which they are) |
| **Two people in the picture** | The model may follow the wrong person | One person in view (protocol) |
| **Wide-angle webcam, sitting at the edge of the picture** | Lens distortion stretches shapes near the edges | Setup check "centred" |
| **Slow laptop (under 4 pictures per second)** | Calibration fails; fewer samples | The app says so and lets you try again |
| **Page hidden in the study** | The browser slows the page to 1 picture per second | Hidden/visible moments are recorded and removed in the analysis |
| **Picture size (4:3 vs 16:9)** | x and y are fractions of different lengths, so distances would be wrong | Fixed: the picture size is saved in each study file |
| **Seeing yourself on screen** | People sit up straighter because they are watched | The preview is hidden during the study |
| **Knowing the study is about tiredness** | People may press T "when they think they should" | Same instructions for everyone; ask "how sure were you?" afterwards |
| **Tired always comes later in a session** | A model can look good just by learning "late = tired" | Every model is compared with a **time-only** model; posture only counts if it beats it |

## 7. Is it gender, height or weight based?
**None of these are used as inputs**, and the app never asks for them.
- **Height and body size:** dividing by shoulder width and comparing with *your own* calibration removes most of
  the effect. A tall and a short person are each compared only with themselves.
- **Body shape, weight, gender:** not inputs either. A person with naturally uneven shoulders is fine, because
  their own calibration includes that.
- **But be honest about one thing:** the **BlazePose model itself** was trained on photos of people. Pose models can be
  less accurate for some body shapes, clothing, hairstyles, skin tones or light conditions. This study does
  **not** test that. It is a known limitation, and a fair one to mention: "the method is size-independent by design,
  but the accuracy of the underlying model across different groups was not tested."
- We deliberately do **not** collect gender, age, height or weight (privacy: collect only what is needed).
  The trade-off is that we cannot check for differences between groups.

## 8. Does the camera angle or height change anything?
**Short answer:** a camera that stays **in the same place** barely matters, because calibration takes its angle into the
reference. A camera that **moves after calibration**, or an **extreme** angle, does matter.

| Camera situation | Effect |
|---|---|
| Fixed placement, any normal angle | Mostly cancelled out by calibration |
| **Low camera, looking up** (laptop flat on a low table) | Vertical distances are squashed, so a head drop shows up *smaller*: less sensitive to "head sinks" |
| **High camera, looking down** | A head drop shows up *larger*: more sensitive; the shoulders may leave the picture |
| **Camera to one side** (external webcam, laptop turned) | The shoulders look narrower and tilted; *neck* and both tilts are distorted |
| **Screen tilted after calibration** | Same as moving the camera: recalibrate |
| **Camera roll** (laptop not level) | Adds a fixed tilt; harmless after calibration, but the setup check asks for level |

**The best setup:** camera at about **eye height**, straight in front, **50–70 cm** away, head and shoulders in the
picture, light from the front. The app's new **setup checklist** checks most of this live before calibration.

## 9. Setup tutorial (for every participant)
In the app, before **Calibrate**, a live checklist turns green:
1. ✓ Ears and shoulders visible (hair behind the ears, no hood, light from the front)
2. ✓ Good distance (about 50–70 cm)
3. ✓ Centred in the picture
4. ✓ Camera height OK (tilt the screen until your head and shoulders fit)
5. ✓ Camera level (sit square to the screen)

Then: **sit upright as you normally work** → press **Calibrate** → hold still for 5 seconds.
After that: **don't move the laptop or the screen.** If you do, calibrate again.
For the class session, the full step-by-step protocol is in `docs/STUDY_PROTOCOL.md`.

## 10. UX: design constraints and improvements

**Constraints the design must respect:**
- **Privacy:** no video stored or sent; say clearly what *is* recorded.
- **Any laptop:** runs in the browser, no installation, works on a slow laptop.
- **Don't change the behaviour you measure:** in the study, no warnings and no self-view.
- **Low interruption:** a warning only after 10 s, a sleepiness question only every 10 minutes.
- **Trust:** never blame the user; explain the reason ("head is sinking down"), not just "bad".
- **Accessibility:** keyboard keys for everything (C, S, T, 1–9), screen-reader status updates, readable contrast.
- **Little text:** short status lines, the details only when needed.

**Improved today:**
- A live setup checklist, so people know *why* calibration fails.
- The Calibrate button moved above the video.
- The study tells you why calibration failed instead of restarting silently.
- Phones use the front camera.

**Next improvements, by value:**
1. **A gentler warning:** a soft glow on the screen edge, plus an optional soft sound, instead of a big red banner.
   Red feels like an error and blames the user.
2. **A snooze button** ("I'm reading on paper for 5 minutes"), so the coach never nags during a legitimate posture.
3. **A small session summary** at the end: a timeline of good and bad posture, minutes sitting, and breaks taken.
   It is motivating and gives the user something to take away.
4. **A setup picture** (an illustration of the ideal position) next to the checklist.
5. **A calibration progress ring** instead of a countdown number.
6. **Hide the numbers:** users need "good / careful / straighten up", not scores.
