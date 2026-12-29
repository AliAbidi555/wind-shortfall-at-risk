# Wind shortfall at risk

AESO publishes a wind forecast for Alberta. I wanted to know how far below it wind comes in on a bad hour, so this treats the miss like a VaR problem, in MW and then in dollars.

Still a work in progress, numbers may change.

![P95 shortfall](charts/shortfall_p95.png)

It looks like the shortfall got a lot worse by 2025. Most of that is curtailment: wind that was there but got held back because of transmission limits. Add it back and 2025 is about the same as 2022 (as % of capacity). The change from 2022 to 2025 is +3.7 points as published and +0.2 after the adjustment, which is within noise.

P95 shortfall:

| | Published | Curtailed wind added back |
|---|---|---|
| 2022 | 307 MW (11.9%) | 298 MW (11.8%) |
| 2023 | 441 MW (11.5%) | 409 MW (10.7%) |
| 2024 | 662 MW (13.8%) | 600 MW (12.4%) |
| 2025 | 892 MW (15.7%) | 679 MW (11.9%) |
| 2026 to Nov | 856 MW (15.1%) | no data yet |

![Curtailed wind](charts/curtailed_gwh.png)

Oct 26, 2025 is a good example. Around noon wind was 2,400 MW under forecast and about 2,100 MW of that was curtailed.

![Oct 26 2025](charts/oct_26_2025.png)

Backtest: a 95% limit from the last 365 days gets broken 5.6% of the time (4.8 to 6.6 with a weekly block bootstrap). The breaks come in clusters. If one hour breaks, the next one does too 75% of the time.

## Cost

Shortfall x pool price for every hour. Hours where wind beat the forecast are not netted off.

![Cost](charts/cost.png)

Cost went down even though the MW went up, because pool price dropped from $163 to $44 between 2022 and 2025. The worst 1% of hours were 30% of the 2025 cost. Curtailment was 34% of the missing MWh in 2025 but only 9% of the cost. Worst day was Jan 5, 2026, around $8M.

This is a benchmark, not what anyone actually lost. Alberta has no day-ahead market and contracts/hedges are different.

## Things to know

- AESO's constraint file ends in 2025, and it leaves out curtailment from supply surplus
- even after adding curtailment back, wind was under AESO's own minimum forecast 14.0% of hours in 2025 (10.5% in 2022). AESO doesn't say how the minimum is defined
- the forecasts match AESO's day-ahead file for Mar 2023 to Mar 2025. I assume the other years are day-ahead too
- hourly breaks aren't independent so ignore the Kupiec p-values, use the bootstrap range

## Running it

```bash
pip install -r requirements.txt
```

```bash
python backtest/download.py data
```

```bash
python backtest/backtest.py data/archive
```

```bash
python backtest/curtailment.py data/archive data/curtailment
```

```bash
python backtest/cost.py data/archive data/curtailment
```

```bash
python charts/make_charts.py
```

The price file from AESO stops at July 2025. For later prices you need an API key in `AESO_API_KEY`, then run this before `cost.py`:

```bash
python backtest/poolprice.py data/curtailment 2025-08-01
```

Check that the forecasts are day-ahead:

```bash
python backtest/horizon.py data/archive data/dayahead/WIND_GEN_MAR_2023-MAR_2025-Day-ahead.csv
```

## Collector

AESO overwrites its live forecast files, so `collector/` runs on my home server and saves every version. The plan is to see how the error changes with hours ahead. Copy `.env.example` to `.env`, make a `data` folder and:

```bash
docker compose up -d
```

`wind-daily` scores each day, deletes raw files after 2 years and sends a weekly summary. Results so far:

```bash
docker exec wind-daily python /app/score.py
```

## Data

From AESO ([terms](https://www.aeso.ca/legal)). Not included here, the scripts download it.
