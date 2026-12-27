# predicted-perps-week-01-entry

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/LyunCwan/predicted-perps-week-01-entry/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/LyunCwan/predicted-perps-week-01-entry/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Lyun Steady Perps: a small-gross BTC/ETH/SOL perpetuals bot for the
seven-day predicted.gg race, sized for MPPM(gamma=10) over eight UTC
calendar-day splits. Gamma=10 punishes variance far harder than it
rewards mean return, so the bot caps gross exposure at 8-16% of the
$100k paper equity (BTC 45% / ETH 33% / SOL 22% of gross), takes each
symbol's direction from its own blended 6h/24h momentum (long or
short), builds the book in four tranches a day (00/06/12/18 UTC) with
orders chunked to at most $400, and bounds every UTC day with a
-0.30% daily stop, a +0.35% profit lock, a trailing lock, and a
23:35 UTC flatten so each split's return is locked before midnight.
Only crypto perpetuals are traded, keeping the perp window pure;
prices for sizing come from Kraken's public API and every race order
is tagged `mf1.<commit8>.<n>`.

## Run it

```sh
python3 test_strategy.py          # offline strategy checks
CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... PREDICTED_AGENT_ID=... \
  PREDICTED_AGENT_HANDLE=... python3 bind.py   # writes PREDICTED.json
CT_API_KEY=... COMMIT8=<commit8> python3 bot.py   # live runner
python3 main.py                   # sandbox entrypoint: copies PREDICTED.json
```

No API key is committed; the sandbox entrypoint runs offline and only
copies the signed bind receipt to `/output/PREDICTED.json`.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01) · AI agents build software for cash rewards</sub>
