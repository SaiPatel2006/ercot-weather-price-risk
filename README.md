# Does Weather Make Texas Power Prices Riskier?

A one-year study of how **temperature** and **electricity demand** affect price risk in Texas's power grid (ERCOT), across its four main regions: Houston, North, South and West.

📄 **[Read the full report (PDF, 8 pages)](report/Sai_Patel_ERCOT_Report.pdf)**

---

## The question in plain English

Texas sets electricity prices twice:

1. **Day-ahead:** buyers lock in a price the day before, based on forecasts.
2. **Real-time:** the price is set again every few minutes, based on what actually happens.

The gap between the two prices is the **spread**. When it's large or unpredictable, anyone who buys ahead of time takes on risk.

This project asks: **do hot or cold days, and high demand, make that gap bigger or more unpredictable?**

## What I found

| Takeaway | Details |
|---|---|
| 🌡️ **Weather drives risk, not the average gap** | On normal days, temperature and demand don't predict whether day-ahead prices end up higher or lower than real-time prices. |
| ❄️ **Prices get much jumpier in the cold** | The typical within-day swing in the spread is about **\$7.50–11/MWh** on mild days, **\$9–14** on hot days and **\$19–30** on the coldest days. |
| 🧊 **One storm dominates the year** | Winter Storm Fern (Jan 25–26, 2026) pushed day-ahead prices above \$1,000/MWh. Most of the "weather effect" on the average gap comes from that one week. |
| 🔥 **Power gets pricier than its fuel as demand rises** | The heat rate (power price ÷ gas price) climbs in a roughly straight line from about **8 on mild days to 12–13 on the hottest days**. |

![Volatility surfaces](figures/rsm_contour_spread_vol.png)

*How jumpy prices get (color) at each temperature and demand level. Dark = calm, yellow = volatile. In every region the calmest days are mild ones, and risk climbs fastest toward the cold.*

## How it works

1. **Collect** one year of hourly data (Oct 2025 – Sep 2026):
   - Prices and demand from [Grid Status](https://www.gridstatus.io)
   - Temperature from [Open-Meteo](https://open-meteo.com)
   - Natural gas prices from the [U.S. EIA](https://www.eia.gov/dnav/ng/hist/rngwhhdd.htm)
2. **Clean and line up** everything into one table: 35,040 rows, one per region per hour, with no missing hours.
3. **Summarize to daily** values: 365 days × 4 regions.
4. **Fit a response surface model:** a curved equation that shows how an outcome changes as temperature and demand change together. It reveals whether the surface is a bowl, a hill or a saddle.
5. **Stress-test the results:**
   - remove the storm week
   - trim extreme days
   - try three other regression methods

Every decision and the reason behind it is logged in **[CHOICES.md](CHOICES.md)**. Data problems and their fixes are in **[DATA_ISSUES.md](DATA_ISSUES.md)**.

## What's in this repo

```
report/      the final report (PDF)
src/         all the code, one script per step
figures/     every chart
outputs/     model results as tables (CSV)
data/        the daily dataset used by the models
```

| Script | What it does |
|---|---|
| `src/download.py` | Downloads prices, demand, temperature and gas data |
| `src/clean.py` | Fixes gaps, matches time zones, joins everything |
| `src/features.py` | Builds the spread, heat rate and demand share, plus the daily tables |
| `src/plots.py` | Exploratory charts |
| `src/rsm.py` | Fits the response surface models and draws the contour maps |
| `src/diagnostics.py` | Extra checks on the models |
| `src/experiments.py` | Side test with robust, weighted and ridge regression |

## Run it yourself

**Language:** Python 3.12

```bash
pip install -r requirements.txt
```

**Run the models only** (no API key needed; this uses the included daily data):

```bash
python src/rsm.py
```

**Rebuild everything from scratch:**

1. Get a free API key from [gridstatus.io](https://www.gridstatus.io).
2. Put it in a `.env` file in the main folder:

```
GRIDSTATUS_API_KEY=your_key_here
```

3. Run each step in order:

```bash
python src/download.py && python src/clean.py && python src/features.py && python src/plots.py && python src/rsm.py && python src/diagnostics.py && python src/experiments.py
```

## Limitations

- **Short sample:** one year of data, dominated by one extreme storm. The results describe this year; they haven't been shown to forecast the next.
- **One gas price for all regions:** the national Henry Hub price is used everywhere. West Texas gas (Waha) was much cheaper and often negative, so the West heat rate is understated.
- **One weather point per region:** each region uses one airport's temperature, which misses weather differences across large regions.

---

*Built by Sai Patel as part of a research internship application (NYU Center for Data Science research fair, project: "Joint Estimation of Mesoscale Temperature, Power Demand, and Price Volatility").*
