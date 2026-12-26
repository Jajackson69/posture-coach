# Study protocol: posture and self-reported tiredness

**Researcher:** Jackson Rognard-Anoma, Fontys, minor High Tech AI-Systems.
**Question:** are posture and movement measured with a laptop webcam related to a student's *own* report of tiredness?
**Ground truth:** only the participant's self-report (the T press and the 1–9 sleepiness answers). Posture is never used as the label.

## 1. Before the session
- [ ] Teacher approval for running the session in class. Ask whether Fontys needs an ethics check.
- [ ] Supabase and the website set up and tested (`web/README.md`).
- [ ] Invite the class. The message says: voluntary, under a code instead of a name, about 50 minutes, no effect on any grade.
- [ ] Prepare the **task on paper**: the same reading text and questions for everyone. The laptop screen must keep the study page visible.

## 2. Setup (the same for everyone)
| Item | Rule |
|---|---|
| Laptop | On a normal table, screen open about 100–110°, webcam at about eye height |
| Distance | 50–70 cm from the screen; head and both shoulders in the picture |
| Light | From the front or the side, not a window behind the person |
| Browser | Chrome or Edge, study page in the front, other tabs closed, laptop plugged in |
| Seat | The participant's normal chair. Write the chair type in the session notes. |

Take one photo of the room setup **without faces** (or with written permission) for the report.

## 3. Session steps (about 50 minutes)
1. **(3 min) Explain:** what the study is, that it can be stopped at any time, and that no video is saved. The information is also on the page.
2. **(2 min) Start:** open the link → "Take part in the study" → read → tick consent → the page shows a code (S-XXXX).
   The participant writes the code down themselves. The researcher does **not** note names next to codes.
3. **(10 s) Calibration:** sit upright and look at the screen; the page measures the starting posture.
4. **First sleepiness question (1–9)** appears straight away. This gives the starting level.
5. **(45 min) Work on the paper task.** Sit as you normally would.
   - Press **T** once, as soon as you first feel tired.
   - Every 10 minutes the page asks the 1–9 question.
   - No coaching messages appear during the study.
6. **End:** the page ends by itself, uploads, and shows "Your data was sent".
   If it says the upload failed, the file downloads: collect it on a USB stick.
7. **(2 min) Debrief:** explain what you are looking for (does posture change with tiredness?) and answer questions.
   Hand out the optional after-session questions (survey D: how sure they were about the T press, whether the camera changed how they sat).

## 4. Session notes (researcher, per session, no names)
Date, start time, room, light, number of participants, problems (camera, upload, someone left early).

## 5. Data handling
| What | Rule |
|---|---|
| Stored | Body-point coordinates (7 points: nose, eyes, ears, shoulders; 10 per second), T press, 1–9 answers, hidden/visible events. **No video, photos or names.** |
| Where | Supabase storage, EU (Frankfurt), private bucket; only the researcher's account can read it |
| Copy for analysis | Downloaded to the researcher's Fontys OneDrive, not to a USB stick or personal cloud |
| Deleting on request | The participant gives their code → delete the folder `sessions/<code>/` |
| Deleting at the end | All raw data is deleted when the minor ends. Only anonymous results (tables, graphs) stay in the report. |

## 6. Inclusion and exclusion
- **Included:** students aged 16+ who agree on the page.
- **Excluded from the analysis** (decided *before* looking at the results):
  - sessions shorter than 20 minutes;
  - sessions where no person is detected in more than 30% of the samples;
  - the time while the page was hidden.

## 7. Information sheet text (as on the page, for printing if needed)
> **What is this?** A study project by Jackson Rognard-Anoma (Fontys, minor High Tech AI-Systems). It looks at whether the way people sit changes when they start to feel tired.
> **What you do:** sit normally at your laptop for the session and work on a task. Press T once, as soon as you first feel tired. Every 10 minutes the page asks how sleepy you feel (1–9).
> **What is recorded:** the positions of 7 body points (nose, eyes, ears, shoulders) 10 times per second, your T press and your 1–9 answers. No video, no photos, no name. The camera image stays on your laptop. Your data is stored under a code instead of your name (this is called pseudonymous).
> **Where it goes:** a private storage on an EU server (Supabase, Frankfurt). Only the researcher can read it. It is used only for this project and deleted when the minor ends.
> **Your rights:** taking part is voluntary and has no effect on any grade. You can stop at any time without a reason. With your code you can ask the researcher to delete your data.
>
> ☐ I am 16 or older, I have read the information above, and I agree to take part.  Code: ________
