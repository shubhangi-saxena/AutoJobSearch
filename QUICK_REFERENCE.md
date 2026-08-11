# Quick Reference: Naukri Custom URL Feature

## Usage (Copy & Paste)

### Option A: Command-Line (Fastest)
```powershell
cd "C:\Users\shubhangi_saxena\Desktop\JOB SEARCH"
.\.venv\Scripts\Activate.ps1
python .\naukri_apply.py "https://www.naukri.com/python-jobs?k=python&nignbevent_src=jobsearchDeskGNB&wfhType=2&experience=8&ctcFilter=25to50&ctcFilter=50to75"
```

### Option B: Environment Variable
1. Edit `.env` and add:
```env
NAUKRI_CUSTOM_SEARCH_URL=https://www.naukri.com/python-jobs?k=python&nignbevent_src=jobsearchDeskGNB&wfhType=2&experience=8&ctcFilter=25to50&ctcFilter=50to75
```

2. Run:
```powershell
python .\naukri_apply.py
```

## How to Get Your Custom URL

1. Go to https://www.naukri.com/
2. Use filters: set salary, experience, location, work from home, etc.
3. Copy the URL from address bar
4. Paste it into command or `.env`

## What Happens

✓ Script logs in  
✓ Opens your custom URL  
✓ Automatically goes through ALL pages  
✓ Applies to matching jobs  
✓ Skips already applied jobs  
✓ Logs external links to CSV  

## Monitor Progress

```powershell
# Watch the console output - you'll see:
# [NAUKRI] Page 1: found X cards, processing Y
# [NAUKRI] Opening detail: [Job Title]
# [NAUKRI] Applied: [Job Title]
```

## Check Results

```powershell
# Count applied jobs (look for "Applied:" lines)
python .\naukri_apply.py "URL" | Select-String "Applied:"

# Check external links CSV
notepad external_apply_links.csv
```

## Common Issues

### Issue: Script uses default search instead of custom URL
**Solution**: Ensure URL is passed as first argument:
```powershell
python .\naukri_apply.py "YOUR_URL_HERE"
```

### Issue: Filters are being re-applied (page reloads)
**Solution**: This is normal if `NAUKRI_SKIP_FILTERS_FOR_CUSTOM_URL=false`. To disable:
```env
NAUKRI_SKIP_FILTERS_FOR_CUSTOM_URL=true
```

### Issue: Only applying to first page
**Solution**: Check `MAX_JOBS_PER_PLATFORM` is high enough:
```env
MAX_JOBS_PER_PLATFORM=200
```

## Useful Environment Variables

```env
# Process more jobs
MAX_JOBS_PER_PLATFORM=200

# Faster execution (no browser visibility)
HEADLESS=true

# Auto-fill forms (if you configured the fields)
AUTO_FILL_NAUKRI_FORM=true

# Lower timeout (if experiencing slow network)
LOGIN_WAIT_SECONDS=20
```

## Verify It's Working

```powershell
# Test with just 5 jobs first
$env:MAX_JOBS_PER_PLATFORM=5
python .\naukri_apply.py "YOUR_URL"

# Then check results before running full
```

## Performance Expectations

- Page load: ~3-5 seconds each
- Jobs per page: typically 10-20
- Time per job: ~10-15 seconds
- Typical time for 100 jobs: ~20-30 minutes

## Reset/Troubleshoot

```powershell
# Force fresh login
rm .naukri_storage_state.json

# Then run script
python .\naukri_apply.py "YOUR_URL"
```

---

**Need help?** Check:
- `CUSTOM_URL_EXAMPLES.md` - More examples
- `IMPLEMENTATION_SUMMARY.md` - Technical details
- `README.md` - General setup
