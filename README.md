# Job Auto-Apply (Naukri + LinkedIn + Indeed + Naukri Gulf)

This project contains 4 Python scripts:

- naukri_apply.py
- linkedin_apply.py
- indeed_worldwide_apply.py
- naukri_gulf_apply.py

It logs links that require manual or off-platform application into:

- external_apply_links.csv

## Important Notes

- These platforms change HTML frequently, so selectors may need periodic updates.
- CAPTCHA, OTP, passkey, and security checks are common.
- Use responsibly and follow each platform's terms.

## From Clone To First Run (Step-by-Step)

1. Clone the repository and move into the project folder.

```powershell
git clone <your-repo-url>
cd "JOB SEARCH"
```

2. Create a virtual environment.

```powershell
py -3.8 -m venv .venv
```

If Python 3.8 is not available:

```powershell
py -m venv .venv
```

3. Activate the virtual environment.

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
```

4. Install dependencies and browser.

```powershell
pip install -r requirements.txt
playwright install chromium
```

5. Create your environment file.

```powershell
Copy-Item .env.example .env
```

6. Edit .env and set required values.

- NAUKRI_EMAIL, NAUKRI_PASSWORD
- LINKEDIN_EMAIL, LINKEDIN_PASSWORD
- INDEED_EMAIL and INDEED_PASSKEY (preferred) or INDEED_PASSWORD
- Optional Gulf override: NAUKRI_GULF_EMAIL, NAUKRI_GULF_PASSWORD
- Optional tuning: MAX_JOBS_PER_PLATFORM, LOGIN_WAIT_SECONDS, HEADLESS

7. Run scripts one by one.

```powershell
python .\naukri_apply.py
python .\linkedin_apply.py
python .\indeed_worldwide_apply.py
python .\naukri_gulf_apply.py
```

8. During first run, complete any manual checks in the opened browser.

- OTP, CAPTCHA, passkey prompts, and challenge pages may appear.
- Sessions are saved after successful login and reused in future runs.

## Session Reuse

Stored session files:

- .naukri_storage_state.json (override: NAUKRI_STATE_PATH)
- .linkedin_storage_state.json (override: LINKEDIN_STATE_PATH)
- .indeed_storage_state.json (override: INDEED_STATE_PATH)
- .naukri_gulf_storage_state.json (override: NAUKRI_GULF_STATE_PATH)

Delete the relevant state file if you want to force a fresh login.

## CSV Output

external_apply_links.csv columns:

- timestamp
- platform
- title
- company
- location
- url
- reason

## Salary Rules

- MIN_SALARY_INR=2500000 (25 LPA)
- USD: 8000 per month (96000 per year)
- EUR: 8000 per month (96000 per year)
- AED: 20000 per month (240000 per year)
- SGD: 9000 per month (108000 per year)
- MYR: 9000 per month (108000 per year)

## Tuning

- MAX_JOBS_PER_PLATFORM: cards processed per run
- HEADLESS=false: keep browser visible for troubleshooting
- LOGIN_WAIT_SECONDS: time allowed for manual security steps
- INDEED_PASSKEY: passkey value used in Indeed flow

## Naukri Custom URL (Apply to All Pages)

### Feature Overview

You can provide a custom search URL to **naukri_apply.py** to apply on all jobs across multiple pages matching your specific filters. This is useful when you have a pre-configured URL with custom filters (salary, experience, location, etc.).

### Usage Methods

#### Method 1: Command-Line Argument (Recommended)

```powershell
python .\naukri_apply.py "https://www.naukri.com/python-jobs?k=python&nignbevent_src=jobsearchDeskGNB&wfhType=2&experience=8&ctcFilter=25to50&ctcFilter=50to75"
```

#### Method 2: Environment Variable

Add to your `.env` file:

```
NAUKRI_CUSTOM_SEARCH_URL=https://www.naukri.com/python-jobs?k=python&nignbevent_src=jobsearchDeskGNB&wfhType=2&experience=8&ctcFilter=25to50&ctcFilter=50to75
```

Then run:

```powershell
python .\naukri_apply.py
```

### Filter Behavior

When using a custom URL:
- **Filters are skipped by default** (since your URL already has filters applied)
- To re-apply filters anyway, set: `NAUKRI_SKIP_FILTERS_FOR_CUSTOM_URL=false`

When NOT using a custom URL:
- Filters are applied automatically (last 24h, salary range, experience <= 8 years)

### Features

- Automatically paginate through all pages
- Apply to all matching jobs
- Resume-based AI evaluation for each application
- Respects salary and experience filters
- Logs external/manual-apply links to CSV

