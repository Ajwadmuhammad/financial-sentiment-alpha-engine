# Daily monitoring mode

Monitoring mode was added on 2026-11-28 at the owner's request. It keeps prices, SEC filings, news headlines, sentiment and signals current each day. It does not change the research results.

## What runs

`scripts/daily_update.py` fetches only what is new since the last run, then refreshes every output:

| Step | What it fetches or builds | Typical time on this PC |
|---|---|---|
| prices | Last 30 days for 30 stocks + SPY (Yahoo Finance). If a dividend or split re-based the adjusted series, that ticker's full history is re-fetched, so adjusted returns never mix bases. | ~30 s |
| sec | Filing index for 30 stocks. A new snapshot is written only when a filing appears. Documents are fetched only for new relevant filings. | ~30 s – 2 min |
| news_rss | Recent Yahoo Finance RSS headlines. The static archives are not re-downloaded. | ~30 s |
| news_finnhub | Last 7 days of Finnhub company news for 30 stocks (skipped if `FINNHUB_API_KEY` is not set). The one-year history was loaded once by `scripts/backfill_finnhub.py`. Publisher summaries are kept and scored as a separate exploratory `news_summary` group (not part of the primary strategy). | ~1 min |
| factors | Kenneth French daily factors, which are published monthly. | seconds |
| reddit | Skipped unless Reddit API credentials are in `.env`. | — |
| silver → gold | Only new texts are scored by FinBERT; everything else comes from the cache. | 1–5 min; up to ~30 min on heavy earnings days |
| signals → backtest → report | Recomputed from the updated Gold data. | ~5 min |

Each run writes `reports/monitoring/last_update.json` and appends one line to `reports/monitoring/update_history.jsonl`. A lock file (`cache/daily_update.lock`) prevents overlapping runs. A failure in one source is recorded and does not block the other sources.

## Schedule

`scripts/register_daily_task.ps1` registers the Windows task **"AlphaEngine Daily Update"**:

* It runs Tuesday to Saturday at 04:30 local time, after each US trading day closes (16:00 ET is 02:00 Pakistan time in winter).
* If a start is missed because the PC was off or asleep, it runs as soon as the PC is back.
* It runs as the current user while logged on, for at most 3 hours (raised from 2 on 2026-12-01: a run that also scores a large backlog of new text can exceed 2 hours; normal days take 25-45 minutes). A run that is stopped keeps everything fetched and scored so far, and the next run continues from there.
* Logs are written to `D:\FinancialSentimentData\logs\daily_update_<stamp>.log`.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\register_daily_task.ps1      # register / update
Start-ScheduledTask -TaskName "AlphaEngine Daily Update"                        # run now
Unregister-ScheduledTask -TaskName "AlphaEngine Daily Update" -Confirm:$false   # remove
```

To run an update by hand, use `python scripts\daily_update.py`. To rebuild from stored data without network access, add `--no-network`.

## Research integrity

* `universe.extended_period.end_date` is `"rolling"`, meaning today's New York date. The pre-registered evaluation splits are unchanged: in-sample 2019–2022, out-of-sample 2023–2025, holdout 2026-01-01 to 2026-11-21. Data after 2026-11-21 is monitoring data and belongs to no evaluation split.
* Signals use only earlier events, so new data never changes past signal values. Backtest statistics per split are therefore stable. Only the "latest" views move.
* Bronze is still append-only. Daily runs add small snapshots: about 31 small price files, plus a news snapshot per ticker and SEC files only when something changed.

## Limits

* Updates are daily, after the close. This is not intraday or tick data.
* Yahoo RSS returns only the most recent headlines for each ticker. A day missed by more than about a week can lose some headlines. Prices and SEC filings are always back-filled.
* The dashboard detects a new update automatically on the next page view.
