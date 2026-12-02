# Publication Audit — Garmin Fitness Index

This is a sanitized record of the audit run before publishing this project in a public GitHub repository. It contains no secrets, credentials or personal data.

| | |
|---|---|
| **Date** | 2 December 2026 |
| **Tool** | Claude Code (Anthropic), run from the project root folder |
| **Prompt** | The audit prompt from the course submission guidelines (secrets, excluded files, `.gitignore`, dependencies/setup, README coverage) |
| **Passes** | Pass 1: audit → review → fixes. Pass 2: re-check after the fixes (see section 5) |

Note on scope: the audit prompt itself does not run project code. Separately from the audit, the project **was** run and tested, in a temporary virtual environment outside the project folder, to check that it works and that its parts are compatible. Those results are listed in section 3.

---

## 1. What was checked

| Check | Method |
|---|---|
| Secrets, credentials, personal data | Read every source file. Searched for API keys, passwords, tokens, email addresses and private keys. Extracted the text **and metadata** of `Project_Plan.docx`. |
| Files that should be excluded | Listed every file and folder, including hidden ones. Checked where the app writes its cache, session token and exports. |
| `.gitignore` | Checked whether one existed and what it covers |
| Git status / tracked files | `git status`, `git ls-files` |
| Dependencies and setup | Installed `requirements.txt` in a clean venv (Python 3.14). Tested the lowest allowed Streamlit version and several versions in between. |
| Configuration examples | Compared the files mentioned in the README with the files that exist |
| README coverage | Checked against the required sections: purpose, data collection, persistence, user interaction, setup, learning, limitations/assistance, screenshot |
| Interoperability between modules and libraries | Compared the `garminconnect` 0.3.21 API (signatures of `Garmin()`, `login(tokenstore=…)`, `resume_login`, `client.dumps`, data methods) with how the code calls it. Ran an end-to-end sync against a **simulated** Garmin API (`garmin_client` → `storage` → `fitness_index`). Ran a headless Streamlit test of the login page and demo dashboard, and ran the app in a browser. |

## 2. Findings that required action, and the fixes made

| # | Finding | Location | Status | Fix |
|---|---|---|---|---|
| 1 | **No `.gitignore`.** Running the app creates `__pycache__/`, and the README's setup creates `.venv/` inside the project folder, so both would be committed. Cache files or exports saved into the repo would also be committed. | project root | Confirmed → **fixed** | Added `.gitignore` covering Python caches, virtual environments, `*.sqlite`, `session.json`, CSV/ZIP exports, `.env`, `.streamlit/secrets.toml`, IDE and OS files |
| 2 | **Minimum dependency version too low.** `requirements.txt` allowed `streamlit>=1.40`, but the app crashes on versions before 1.49. Versions 1.40 and 1.46 fail with `form_submit_button() got an unexpected keyword argument 'width'`, and 1.48 fails on the dashboard with `'str' object cannot be interpreted as an integer`. 1.49 and later work. | `requirements.txt` | Confirmed by testing → **fixed** | Changed the requirement to `streamlit>=1.49` |
| 3 | **A configuration file named in the README was missing.** The README listed `.streamlit/config.toml` (dark theme), but the file did not exist. On a computer with a light system theme, some text, such as the "Component weights" label, was hard to read on the dark background, and widgets used Streamlit's default red accent. | `.streamlit/config.toml` | Confirmed in browser → **fixed** | Added the config with a dark theme matching `style.py`, a minimal toolbar, and `gatherUsageStats = false`. It contains no secrets. |
| 4 | **README did not cover all required sections.** Learning, assistance/AI use and a screenshot were missing, and data collection and persistence were not separate sections. | `README.md` | Confirmed → **fixed** | Rewrote the README around the 7 required sections and added a demo screenshot (`docs/dashboard-demo.jpg`, synthetic data only) |
| 5 | **The tested dependency versions were not recorded**, so the setup was hard to reproduce. | `README.md` | Confirmed → **fixed** | The README now lists the exact versions tested |

## 3. Reviewed and no action needed

| Item | Result |
|---|---|
| Hard-coded secrets / credentials | **None found.** Credentials are typed into the login form at runtime and the password is never written to disk. |
| Personal data in the repo | **None found.** The demo data is synthetic. `Project_Plan.docx` has no names, emails or IDs, and its metadata is generic ("python-docx"). |
| Location of personal health data and tokens | Kept **outside the project folder** (`~/.garmin-fitness-index/`). Account rows are keyed by a SHA-256 hash, not by email or name. |
| `garminconnect` compatibility | Every call in `garmin_client.py` matches the API of version 0.3.21, including MFA via `return_on_mfa` and `resume_login`, and token reuse via `login(tokenstore=<json string>)`. |
| End-to-end sync (simulated Garmin API) | First sync: 60 days downloaded. Second sync with a longer period: only the 30 new days plus the 2 refresh days were requested. The index was calculated correctly from the cached data. |
| Demo mode (headless test and browser) | The login page, the demo dashboard (3 charts), changing the period and changing the weights all ran with no exceptions |
| Python 3.14, pandas 3, Plotly 7 | Work (the README says Python 3.12 or newer) |
| `curl_cffi` in requirements | Redundant, because `garminconnect` already depends on it, but harmless. Kept so the requirement is explicit. |

### Code bugs found during testing (fixed in pass 2)

| # | Issue | Location | Fix | Verified |
|---|---|---|---|---|
| 6 | A stress value of `0` reported by Garmin was stored as missing, because `(value or -1) >= 0` treats 0 as false | `garmin_client.py` `fetch_day` | 0 is now kept as a valid value, and only Garmin's negative "no data" codes become missing | Simulated API reporting 0: stored as `0.0` |
| 7 | SQLite connections were never closed. `with sqlite3.connect()` only commits, so 29 connections leaked in one test sync. | `storage.py` `Cache._conn` | `_conn` is now a context manager that commits (or rolls back on an error) and always closes the connection | 0 unclosed connections in the same test |
| 8 | If every weight was set to 0, the dashboard said "Choose a longer period", which was misleading | `app.py` `dashboard_view` | The dashboard now says "All component weights are 0. Raise at least one weight in the sidebar." | Headless test shows the new message |
| 9 | The large index number wrapped onto two lines ("106." / "3") in narrow windows | `style.py` `.hero .value` | Added `white-space: nowrap` and a smaller minimum font size | CSS change only, not re-checked in the browser |

## 4. Remaining limitations (not fixed)

These are open on purpose and listed here so they are disclosed honestly. None of them is a security issue that blocks publication.

**Possible concerns / design notes**

- **Windows token protection:** `os.chmod(…, 0o600)` has no effect on Windows, so `session.json` is protected only by the normal user-profile permissions. This is documented in the README.
- **Raw exception text in the UI:** login errors show the library's exception message (`app.py:138`, `app.py:152`). This is acceptable for a local app, but could reveal internal details if the app were hosted.
- **External font request:** `style.py:28` loads Inter from Google Fonts, which sends the user's IP address to Google. Bundling the font or using system fonts would avoid this.
- **Unpinned dependencies:** only minimum versions are set. Because `garminconnect` uses an unofficial API, a future release could change behaviour. The README records the tested versions.
- **Mixed-language comments:** some docstrings and comments in `garmin_client.py` and `fitness_index.py` are in German.
- **No automated test suite** is included in the repository.

## 5. Re-check after fixes (pass 2)

| Check | Result |
|---|---|
| `.gitignore` covers `__pycache__/`, `.venv/`, `*.sqlite`, `session.json`, exports, `.env`, `.claude/` | ✅ |
| App starts with `streamlit>=1.49`. Demo dashboard renders with no exceptions. | ✅ |
| With the new `config.toml`, the sidebar is readable and widgets use the blue accent, even with a light system theme | ✅ |
| README has all 7 required sections plus a screenshot | ✅ (the Learning section still needs to be personalised; see below) |
| Code fixes 6–9 re-tested: sync test (stress 0 kept, 0 leaked connections, incremental sync unchanged) and headless demo test (no exceptions, new zero-weights message) | ✅ |
| Secrets search repeated after the new files were added | ✅ none found |
| Temporary files from testing (`__pycache__/`, local launch config) removed from the project folder | ✅ |

## 6. Could not verify

- **Git history / tracked files:** the project folder is **not yet a Git repository**, so `git status`, `git ls-files` and the history could not be checked. Once the repository exists, run `git status` and `git ls-files` and confirm that no `.sqlite`, `session.json`, `.venv` or `__pycache__` files are tracked.
- **Real Garmin login and download:** this was not tested with a real account, to avoid entering real credentials during the audit. The Garmin calls were checked against the library's API and a simulated API only.
- **Two-factor (MFA) flow** with a real Garmin account.
- **Behaviour on macOS/Linux:** tested on Windows 11 only.

Finding no remaining issues does not prove that the project is safe. This audit records what was checked at this point in time.
