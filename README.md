# HKEJ public news monitor

Free private-repository GitHub Actions workflow. Collects publicly visible HKEJ article titles and links only. Does not log in, bypass paywalls, or claim to have read subscriber-only articles.

## Usage
Go to Actions > HKEJ public news monitor > Run workflow. Scheduled daily 06:30 Hong Kong time (22:30 UTC previous day); GitHub scheduling may be delayed. Download the resulting Actions artifact containing output/latest.json and output/latest.csv (30-day retention).

## Limitations
- Publication time is left blank unless verified. Collection time is not publication time.
- Public pages may block automation or change layout; inspect errors in JSON and workflow logs.
- Files are per-run artifacts, not persistent database records.
- The existing ChatGPT 07:00 automation cannot automatically read private GitHub Actions artifacts without an additional authorized integration.
- Never commit HKEJ credentials, cookies, or subscriber-only text.
