# Daily job on GitHub Actions

The workflow `.github/workflows/daily-sync.yml` runs every day at 02:15 UTC and can also be started by hand.

## Setup
1. Make the repo **public**, so reviewers can open the logs.
2. Add the API key, in either of these places:
   - **Repository secret:** Settings → Secrets and variables → Actions → *Secrets* tab → **New repository secret**: `OPENAI_API_KEY`.
   - **Environment secret:** Settings → Environments → **New environment** named exactly `production` → **Add environment secret**: `OPENAI_API_KEY`. Leave *Required reviewers* off, or every daily run waits for approval.
3. Optional: add the variable `VECTOR_STORE_ID` = `vs_...` in the same place. If it's empty, the job finds the store by name.
4. Actions → **daily-sync** → **Run workflow**, to test it now.

## Checking that it runs daily
- All runs: https://github.com/lchhieu/kbsync/actions/workflows/daily-sync.yml
- Scheduled runs only: https://github.com/lchhieu/kbsync/actions/workflows/daily-sync.yml?query=event%3Aschedule
- GitHub often starts scheduled runs 5–30 minutes late.
- In a run, the **Summary** page shows the status, counts and changed articles; the **Artifacts** section has `run_report.json` and the Markdown files (kept 30 days).
- GitHub emails you when a run fails.
- GitHub pauses scheduled workflows after 60 days without commits; re-enable the workflow from the Actions tab.

## Troubleshooting
- **"OPENAI_API_KEY is missing"** in *Check secrets*: the secret is missing, misspelled, or saved as a *variable*.
- **No scheduled run yet:** GitHub starts scheduled runs late (often 10–60 min) and may drop runs when busy. The cron uses minute 15 to avoid the busy start of the hour. Only the default branch's workflow file is scheduled.
