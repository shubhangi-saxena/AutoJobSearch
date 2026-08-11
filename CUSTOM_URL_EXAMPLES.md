# Naukri Custom URL - Usage Examples

## Example 1: Command-Line Direct Execution

Apply to all Python jobs with specific filters (salary 25-50 LPA, experience 8 years):

```powershell
cd "C:\Users\shubhangi_saxena\Desktop\JOB SEARCH"
.\.venv\Scripts\Activate.ps1
python .\naukri_apply.py "https://www.naukri.com/python-jobs?k=python&nignbevent_src=jobsearchDeskGNB&wfhType=2&experience=8&ctcFilter=25to50&ctcFilter=50to75"
```

## Example 2: Via Environment Variable (.env)

1. Edit your `.env` file and add:

```env
NAUKRI_CUSTOM_SEARCH_URL=https://www.naukri.com/python-jobs?k=python&nignbevent_src=jobsearchDeskGNB&wfhType=2&experience=8&ctcFilter=25to50&ctcFilter=50to75
```

2. Run normally:

```powershell
python .\naukri_apply.py
```

## Example 3: Different Role/Skills

Apply to all Data Science jobs with specific filters:

```powershell
python .\naukri_apply.py "https://www.naukri.com/data-science-jobs?k=data%20science&ctcFilter=30to50&experience=5"
```

## Example 4: Re-apply Filters Over Custom URL

If your custom URL doesn't have all the filters you want, force re-application:

Add to `.env`:
```env
NAUKRI_CUSTOM_SEARCH_URL=https://www.naukri.com/python-jobs
NAUKRI_SKIP_FILTERS_FOR_CUSTOM_URL=false
```

This will:
- Use your custom URL
- ALSO apply default filters (last 24h, 25-75 LPA salary range, ≤8 years experience)

## Example 5: Programmatic Usage

In your own Python script:

```python
from naukri_apply import run

custom_url = "https://www.naukri.com/python-jobs?k=python&ctcFilter=25to50&ctcFilter=50to75"
run(custom_search_url=custom_url)
```

## How It Works

1. **Loads custom URL** (from command-line, environment, or parameter)
2. **Logs in** to Naukri (using saved session or fresh login)
3. **Navigates to custom URL** 
4. **Applies filters** (skipped if `NAUKRI_SKIP_FILTERS_FOR_CUSTOM_URL=true`, which is default)
5. **Paginates through all pages** automatically
6. **Applies to each job** that matches criteria:
   - Posted in last 24 hours (optional, can be disabled)
   - Title contains "python"
   - Experience requirement ≤ 8 years
   - Salary meets minimum threshold
   - Resume keywords present (if enabled)
7. **Logs external links** that can't be auto-applied

## Configuration

Environment variables that work with custom URLs:

| Variable | Default | Purpose |
|----------|---------|---------|
| `NAUKRI_CUSTOM_SEARCH_URL` | (empty) | Custom search URL |
| `NAUKRI_SKIP_FILTERS_FOR_CUSTOM_URL` | true | Skip re-applying filters |
| `MAX_JOBS_PER_PLATFORM` | 60 | Max jobs to apply to |
| `DESIRED_SALARY_INR` | 2500000 | Minimum salary filter |
| `MAX_EXPERIENCE_YEARS` | 8 | Max experience filter |
| `AUTO_FILL_NAUKRI_FORM` | false | Auto-fill application forms |
| `HEADLESS` | false | Run browser in headless mode |

## Tips

- **Get the URL**: Go to naukri.com, apply your filters, copy the URL from address bar
- **Verify pagination**: Script logs "Page X" messages to show progress
- **Monitor applications**: Check terminal for "Applied:" messages
- **Check failures**: See `external_apply_links.csv` for jobs that couldn't auto-apply
- **Dry run**: Set `MAX_JOBS_PER_PLATFORM=5` to test with limited jobs first
