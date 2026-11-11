# HKEJ public news monitor

Private, free-service workflow for publicly accessible HKEJ headlines and summaries. No login, credentials, third-party browser subscription, TinyFish or paywall bypass. No subscriber-only content is extracted. Full article text is not stored.

## Run and inspect

Actions → HKEJ public news monitor → Run workflow (main). Scheduled at `30 22 * * *` UTC, equivalent to 06:30 Hong Kong time the next calendar day. GitHub scheduled jobs may be delayed; this is not a guarantee that data is ready by 07:00. `workflow_dispatch` remains enabled.

Each run uploads `latest.json`, UTF-8 BOM `latest.csv`, `summary.md` and `collection.log`. The Actions Summary links directly to that run's artifact. Artifacts expire after seven days to limit storage. Runtime is capped at 15 minutes; at most 180 unique articles and 40 detail pages are inspected. Each request has a 20-second navigation timeout and at most one retry for transport/5xx failures. Security blocks and rate limits stop further site requests for that run. No fingerprint changes, proxy rotation or hidden subscriber payloads.

`count` means unique article IDs, not full articles read. `text_access` describes material actually obtained (`headline_only`, `public_summary`, `public_full_text`); `article_access` separately records detail-page restrictions, errors and unchecked links. A public summary can remain available even when the article itself is restricted. A successful page visit verifies the link, not access to full text. Full-text verification conservatively requires an explicit public-access marker and a sufficiently long rendered article body without a detected paywall. Unrecognized article layouts are not claimed as full text.

Publication dates must come from explicit article metadata or article-date elements. Relative dates such as “today” are left unverified. `date_hkt` is the collection date, **not the news date**. `publication_evidence` records the date's origin. Unknown dates, unchecked links, source failures, duplicate removal and access counts are visible in JSON and summary. A green job can still have `status: partial`; read the summary.

## Private handoff for ChatGPT

After successful JSON/CSV validation, the run writes only public metadata and a summary to `data/latest.json`, `data/latest.csv`, and `data/summary.md` on this private repository's main branch. Uses the run-scoped GitHub token with contents-write permission; no personal access token or external host is needed. Failed collections do not overwrite the last valid handoff. The payload includes collection time, run ID and collection commit SHA; always check freshness.

The connected ChatGPT GitHub tool can fetch repository files, providing a practical route that avoids downloading expiring private Actions artifacts. This does **not** automatically modify or connect the existing 07:00 task. Scheduled-task availability of this connector must be tested separately after the user approves any task-prompt change. If scheduled tools lack GitHub access, an interactive Work session can retrieve the same private file; do not expose the repository publicly as a workaround.

Proposed instruction for the existing morning task (not applied):

> Read `data/latest.json` and `data/summary.md` from `anthonylam1030/hkej-news-monitor` branch `main` using the connected GitHub tool. Confirm `date_hkt` is today's Hong Kong date and `fetched_at_utc` is from today's 06:30 collection (allow 60 minutes for GitHub delay). Reject older data as stale and report the missing run. Report article count, per-source status, publication-date distribution and restrictions. Only summarize material actually available in `summary`; headlines alone are topic references. Even if `text_access` says the public full text was inspected, the file stores no full text: fetch the public article separately before reporting a full-article summary. Unknown publication dates must remain unknown. Do not treat failed/stale/unread sources as read, and do not change schedules.

## Validation

`python -m unittest discover -v` checks short titles, article-ID deduplication, explicit dates, summary/full-text separation and security-block detection. `python validate_output.py` checks JSON/CSV agreement, successful sources, unique IDs and evidence flags before private publication. Local parser tests are not proof of a successful GitHub Actions run. Check each run's logs, artifact and real article/date counts.

This workflow uses existing GitHub Actions allowances. It does not purchase or enable paid usage; account allowances/billing limits still govern execution. No additional paid service is configured.
