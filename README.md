# Wind shortfall at risk

How far does Alberta wind output fall below the grid operator's (AESO) forecast in the worst 5% and 1% of hours? This project applies Value at Risk and its backtests to megawatts instead of dollars.

**Status: work in progress. The numbers are preliminary.**

**Finding so far:** the shortfall looks much worse in 2025, but most of that is curtailment. Once wind held back by transmission constraints is added back, the worst 5% of hours are about as bad, relative to capacity, as in 2022.

![Wind shortfall with and without curtailment](charts/curtailment.png)

Shortfall exceeded in 5% of hours, as a share of installed wind capacity:

| Year | As published | Curtailed wind added back |
|---|---|---|
| 2022 | 11.9% (307 MW) | 11.8% (298 MW) |
| 2023 | 11.5% (441 MW) | 10.7% (409 MW) |
| 2024 | 13.8% (662 MW) | 12.4% (600 MW) |
| 2025 | 15.7% (892 MW) | 11.9% (679 MW) |

2026 to November is 15.1% (856 MW) as published. AESO's constraint file ends in 2025, so it can't be adjusted yet.

On the published data for 2023 to November 2026, a 95% limit set from the previous 365 days was broken in 5.6% of hours (95% interval 4.8% to 6.6%, weekly block bootstrap). Breaks cluster: after one, the next hour breaks too 75% of the time.

## What it costs

Cost of buying back every shortfall at pool price, as if the forecast had been sold firm. Hours when wind beat the forecast are not netted off.

| Period | Cost | Average pool price | Worst 1% of hours, share of cost |
|---|---|---|---|
| 2022 | $112M | $163/MWh | 22% |
| 2023 | $140M | $134/MWh | 21% |
| 2024 | $94M | $63/MWh | 27% |
| 2025 | $87M | $44/MWh | 30% |
| 2026 (to Nov) | $70M | $34/MWh | 38% |

Transmission curtailment made up 34% of the missing energy in 2025 but 9% of the cost, because it mostly happened when power was cheap.

The worst day was January 5, 2026, at about $8M.

## Limits

- The cost is a benchmark, not anyone's actual loss. Alberta has no day-ahead energy market, and real contracts and hedges differ.
- The adjustment covers transmission constraints only. AESO excludes curtailment during supply surplus from that file, so some shortfall may still not be forecast error.
- Actual output still fell below AESO's forecast minimum in 14.0% of hours in 2025 after the adjustment, against 10.5% in 2022.
- For March 2023 to March 2025 the forecasts match AESO's published day-ahead file. Other periods are assumed to be day-ahead too.
- AESO's page does not define its forecast minimum.
- Hourly breaks are not independent, so the Kupiec p-values overstate the evidence. Use the bootstrap interval.

## Reproduce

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
python charts/curtailment.py data/archive data/curtailment charts/curtailment.png
```

```bash
python backtest/cost.py data/archive data/curtailment
```

AESO's downloadable price file ends in July 2025. To extend it, set `AESO_API_KEY` and run this before `cost.py`:

```bash
python backtest/poolprice.py data/curtailment 2025-08-01
```

```bash
python backtest/horizon.py data/archive data/dayahead/WIND_GEN_MAR_2023-MAR_2025-Day-ahead.csv
```

## Collector

AESO's live forecast files are replaced on every update. `collector/collect.py` saves each version unchanged, so error can later be measured by hours ahead. Copy `.env.example` to `.env`, create a `data` folder, then:

```bash
docker compose up -d
```

A second container, `wind-daily`, looks after it. It scores each finished day by hours ahead, deletes raw files older than `RETAIN_DAYS` (730 by default) and sends a weekly summary, plus a warning if something breaks. Daily scores are kept for good. To see the results so far:

```bash
docker exec wind-daily python /app/score.py
```

## Data

Source: Alberta Electric System Operator (AESO). The data is not included here; the scripts download it from AESO. See [AESO's terms](https://www.aeso.ca/legal).
