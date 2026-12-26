# Posture Coach: web version

The same posture coach as `posture_coach.py`, running in the browser. Students open a link and use it.
In **study mode**, their data (body-point numbers only, never video) is sent to your private Supabase storage.

## 1. Set up Supabase (once, about 10 minutes)

1. Go to supabase.com and create a free account.
2. Click **New project**. Name: `posture-coach`. **Region: Central EU (Frankfurt).**
   Choose a database password and keep it to yourself.
3. Open **Storage** → **New bucket**:
   - Name: `sessions`
   - Public bucket: **off**
   - File size limit: `5 MB`
4. Open **SQL Editor**, paste this, and click **Run**. It lets the study page *add* files, and nothing else:
   ```sql
   create policy "Study pages can add files"
   on storage.objects for insert to anon
   with check (bucket_id = 'sessions');
   ```
   There is no policy for reading, so nobody with the link can read, list or delete anything. Only you can, in the dashboard.
5. Open **Project Settings** → **API Keys**. Copy the **Project URL** and the **publishable** key (it starts with `sb_publishable_`).
   Paste both into `web/config.js`.
   - The publishable key is meant to be public.
   - **Never** put the *secret* key in this folder.
6. Test it: do a 5-minute study session, then look in **Storage** → `sessions`. A folder with your code should appear.

**Where the data ends up:** `sessions/<code>/<start time>/<seconds>s-<n>.csv.gz`. Each file holds the rows recorded since
the file before it. The analysis joins them and removes any duplicates.

## 2. Put the site online with GitHub Pages (free, HTTPS)

Browsers only allow the camera on HTTPS pages, and GitHub Pages provides it.

1. Create a GitHub account (if you have none) and a **new public repository** called `posture-coach`.
2. On the repository page: **Add file** → **Upload files**. Drag in everything inside the `web` folder
   (`index.html`, `app.js`, `coach.js`, `study.js`, `config.js`, `style.css`), then **Commit**.
3. **Settings** → **Pages** → Source: *Deploy from a branch* → Branch: `main`, folder `/ (root)` → **Save**.
4. After a minute, the link is `https://<your-username>.github.io/posture-coach/`. Share this link with your class.

The code being public is fine: it contains no secrets.

## Try it on your own laptop

```
.venv\Scripts\python.exe -m http.server 8765 --directory web
```
Then open http://localhost:8765 in Chrome or Edge. Without a key in `config.js`, the study runs in test mode
and offers the data as a download.

## Tests

```
node --test web/tests/coach.test.js
```
These check that the coach logic gives the same numbers as the Python app, and that the study recorder never loses or
repeats rows between uploads.

## What students see

- **Coach me:** calibration, a live posture bar, a warning after 10 s of bad posture (soft chime, tab title,
  and a notification when the page is not in front), a reminder every minute while it lasts, and a stretch tip after
  30 minutes without a break. The camera picture hides 30 s after calibration ("Show camera" brings it back).
- **Take part in the study:**
  1. The information sheet, an automatic code instead of a name, and consent (16+).
  2. A 5-second calibration.
  3. The camera preview is hidden, and they press **T** when they first feel tired.
  4. A 1–9 sleepiness question every 10 minutes.
  5. Automatic upload every 5 minutes and at the end.
  6. If the upload fails, the file downloads so they can hand it in.

## Known limits

- The study page must stay **visible**: browsers slow hidden tabs to about one picture per second.
  The data records `hidden` and `visible` events, so these moments can be removed in the analysis.
- On a very slow laptop (under 4 pictures per second), calibration fails and starts again automatically.
- Anyone with the link could upload junk files (up to 5 MB each). They can't read anything. For one class this is
  an acceptable risk; check the folder list for odd codes.
