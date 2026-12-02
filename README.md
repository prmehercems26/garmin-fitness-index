# Garmin Fitness Index

A local web app that signs in to a Garmin Connect account, downloads training and health data, and turns it into one personal **Fitness Index**. The index shows progress against your own starting level.

> **Disclaimer:** This is not medical advice. The Fitness Index is an experimental combination of Garmin metrics. Its components, weights and caps were chosen by hand and are not scientifically validated, so treat it as a rough personal trend, not as a measure of health.

![Dashboard in demo mode](docs/dashboard-demo.jpg)

*Dashboard in demo mode (synthetic data, no Garmin account needed).*

---

## 1. Purpose

Garmin watches record many separate metrics, such as VO2max, resting heart rate, sleep and HRV, but they do not show whether you are fitter overall than a few months ago. This app combines those metrics into a single number:

- **100** is your own level during the first weeks of the chosen period.
- **Above 100** means improvement and **below 100** means decline, compared only with yourself and never with other people.

What it does:

1. Signs in to Garmin Connect, including two-factor authentication.
2. Downloads activities and daily values incrementally.
3. Calculates the index and its components.
4. Shows a dashboard with today's index, key figures, the index over time and a chart for each component.
5. Exports all data as CSV files in a ZIP.

### How the index is calculated

Each component is compared with your own baseline (the median of the first 28 days = 100). Each component is capped at 70–130, so one outlier cannot dominate, and the index is the weighted average. Components with no data are left out and the remaining weights are renormalised.

| Component | Measurement | Default weight |
|---|---|---|
| Running efficiency | Metres per heartbeat (runs of 3 km or more), 28-day median | 0.30 |
| VO2max | Garmin estimate, last value | 0.25 |
| Resting heart rate | 14-day median, inverted (lower is better) | 0.20 |
| Sleep | Sleep Score, otherwise sleep duration, 14-day mean | 0.15 |
| Training consistency | Active days per week, over 28 days | 0.10 |
| HRV | Overnight HRV, 14-day mean (compatible watches only) | 0.10 |

You can change the weights and the baseline length in the sidebar under "Component weights".

## 2. Data collection

| | |
|---|---|
| **Source** | Garmin Connect, the same backend the Garmin Connect website and app use |
| **Access** | The open-source Python library [`garminconnect`](https://github.com/cyberjunky/python-garminconnect). Garmin has no free official API for individuals, so this library uses Garmin's unofficial web endpoints. |
| **Authentication** | Email and password, plus a 2FA code if it is enabled. The password goes only to Garmin and is never stored. After login the app works with Garmin's session token. |
| **Activities** | `get_activities_by_date`: distance, duration, average and max heart rate, VO2max, training load and calories per activity |
| **Daily values** | `get_stats`, `get_sleep_data`, `get_hrv_data`: resting heart rate, steps, stress, Body Battery, sleep duration and score, HRV |
| **VO2max** | `get_max_metrics`, requested only once a week to save requests |
| **Demo data** | `fitness_index.demo_data()` makes 150 days of synthetic data, so the app works without a Garmin account |

Garmin returns daily values **one day at a time**, so the first download of 120 days takes about 2–4 minutes. To stay below Garmin's rate limits, requests have a short pause between them, they are retried when rate-limited, and a missing value for one day is stored as empty instead of stopping the download (`garmin_client.py`).

## 3. Data persistence

| What | Where | Why |
|---|---|---|
| Daily values, activities, downloaded date ranges | SQLite file `~/.garmin-fitness-index/cache.sqlite` (change it with the `GARMIN_FI_CACHE` environment variable) | Each day is requested from Garmin only once, so later syncs take seconds instead of minutes. SQLite is part of the Python standard library and needs no server. |
| Garmin session token (only with "Stay signed in") | `~/.garmin-fitness-index/session.json` | Skips the login and 2FA on the next start. The password is **never** stored. "Sign out" deletes the file. |
| Session state (login step, loaded data) | Streamlit's in-memory session | Lost when the browser tab closes |
| CSV export | Wherever you save the ZIP download | Your own analysis in Excel or pandas |

Design decisions:

- The data is kept **outside the project folder**, in the user's home directory, so personal health data cannot be committed to Git by accident.
- Rows are keyed by a **hash of the Garmin account** (`storage.account_key`), not by email or name. Several accounts can share one machine without their data mixing.
- The **last 2 days are always fetched again**, because today is incomplete and Garmin finalises sleep and HRV later.
- Daily values are saved **in batches of 10 days**, so an interrupted download keeps what it already has.
- Tables: `daily` (one row per account and day), `activities` (one row per account and activity id) and `coverage` (the activity date range already downloaded).

## 4. User interaction

1. Run `streamlit run app.py`. The app opens at `http://localhost:8501`.
2. **Log in** with your Garmin email and password, choose a period (42–365 days), and decide whether to tick "Stay signed in". If Garmin asks for a verification code, enter it on the next screen.
   **Or** click **"Try without login (demo data)"** to explore the app with synthetic data.
3. The **sync screen** shows a progress bar while the missing days are downloaded.
4. The **dashboard** shows:
   - today's index and its change compared with last week
   - VO2max, resting heart rate, running efficiency, and running distance over the last 28 days
   - the index over time, each component compared with your start, and a chart for each component
   - "Raw data", with tables and a **ZIP download** of all data as CSV
5. **Sidebar:** change the period (shorter periods appear instantly, longer ones download only the missing days), "Sync latest data", adjust the component weights, "Re-download everything", or "Sign out".

## 5. Setup

**Requirements:** Python 3.12 or newer. Tested on Python 3.14 on Windows 11. A Garmin Connect account is optional, because the demo mode needs none.

```bash
git clone <repository-url>
cd <project-folder>
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

**Dependencies** (`requirements.txt`):

| Package | Used for |
|---|---|
| `garminconnect` | Login and data download from Garmin Connect |
| `curl_cffi` | Browser-like HTTP client that `garminconnect` uses for the login |
| `streamlit` ≥ 1.49 | Web interface (older versions do not support `width="stretch"`) |
| `plotly` | Charts |
| `pandas`, `numpy` | Data handling and index calculation |

Versions tested on 2 Dec 2026: garminconnect 0.3.21, curl_cffi 0.17.0, streamlit 1.68.0, plotly 7.2.0, pandas 3.1.2, numpy 2.5.5.

**Configuration:**

- No API keys or secrets are needed. Your credentials are typed into the login form at runtime.
- `GARMIN_FI_CACHE` (optional): a different path for the SQLite cache, for example `GARMIN_FI_CACHE=/tmp/fi/cache.sqlite`. The session token is stored in the same folder.
- `.streamlit/config.toml`: dark theme and toolbar settings. No secrets.

**Project files:**

| File | Contents |
|---|---|
| `app.py` | Streamlit UI: login, sync screen, dashboard, sidebar controls |
| `garmin_client.py` | Login including MFA, and incremental download through `garminconnect` |
| `storage.py` | Local SQLite cache and the saved session token |
| `fitness_index.py` | Index logic with no UI, testable on its own, including the demo data |
| `style.py` | Visual design: colours, global CSS and small HTML building blocks |
| `.streamlit/config.toml` | Dark theme and toolbar settings |
| `Project_Plan.docx` | Original project plan |
| `AUDIT.md` | Publication audit: what was checked, findings, fixes |

## 6. Learning

<!-- NOTE: This section must be in your own words (graded as "learning you can explain yourself"). The points below are a starting draft based on the code; edit or replace them. -->

**What I learned**

- How to use an **unofficial API** responsibly: Garmin has no public API, so the project depends on a community library. It has to tolerate missing values, rate limits and login changes.
- **Incremental sync with a local cache:** store what was fetched, keep track of which date ranges are complete, and refetch only the days that can still change.
- How **Streamlit reruns the whole script** on every interaction. A multi-step flow (login → 2FA → sync → dashboard) has to be built as a small state machine in `st.session_state`.
- Keeping the **calculation logic separate from the UI** (`fitness_index.py`), so it can be tested and demonstrated with synthetic data.

**A challenge and how I approached it**

Garmin returns daily values only one day at a time, so the first download for a long period took several minutes, and every period change or restart repeated it. I added a SQLite cache keyed by account and day, plus a `coverage` table for activities. A sync now requests only the missing days and the last 2 days, which Garmin is still updating. Saving every 10 days means an interrupted download is not lost. Later syncs take seconds instead of minutes.

## 7. Limitations and assistance

**Limitations / incomplete features**

- `garminconnect` uses an unofficial API. Garmin sometimes changes its login, and `pip install --upgrade garminconnect` usually fixes that.
- Garmin sometimes blocks logins from cloud hosts (for example Streamlit Community Cloud), so the app is meant to run locally.
- The index measures progress against **your own** start and cannot compare people. Running efficiency depends on heat, hills and how much of a run is intervals.
- The weights and caps were chosen by hand and are not scientifically validated (see the disclaimer).
- On Windows, the file permission `0600` on `session.json` has no effect, so the token is protected only by the normal user-profile permissions. Do not use "Stay signed in" on shared computers.
- There are no automated tests yet. The app was checked manually, with a headless Streamlit test of the demo flow and a simulated Garmin API (see `AUDIT.md`).
- Bugs found during the audit, and how they were fixed, are listed in `AUDIT.md`. Open design concerns are listed there under "Remaining limitations".

**Assistance and external code**

- **Libraries:** [`garminconnect`](https://github.com/cyberjunky/python-garminconnect) (MIT), Streamlit, Plotly, pandas, NumPy. The Inter font is loaded from Google Fonts.
- **AI tools:** Claude Code (Anthropic) was used to run and test the project, audit it for publication, and draft this README and `AUDIT.md`. <!-- Add any other AI tools, tutorials or code sources you used while building the app. -->
