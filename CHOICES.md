# Choices log

One line per decision: what was done, and why.

## Data

1. **Period: Oct 1, 2025 – Sep 30, 2026.** This is the most recent full year, covering a winter and a summer peak.
2. **Time zone: everything in Central Prevailing Time, joined on UTC timestamps.** ERCOT's operating day is in Central time, and UTC avoids the daylight-saving gaps and duplicate hours.
3. **Zones: LZ_HOUSTON, LZ_NORTH, LZ_SOUTH, LZ_WEST.** These are the four competitive load zones. AEN, CPS, LCRA and RAYBN are municipal or co-op carve-outs with no matching load or weather series.
4. **Prices: load zone prices, not hubs.** Consumers settle at load zone prices, and those prices include the effect of zonal congestion.
5. **Prices and load source: the gridstatus.io API.** It is a standard source for ERCOT data and serves ERCOT's official settlement data.
6. **Real-time price type: plain load zone price (LZ); the energy-weighted version (LZ_*_EW) was dropped.** LZ is the same price type as the day-ahead price, so the DA–RT spread compares like with like.
7. **Real-time interval gaps: 4 of 35,040 intervals missing (Jan 8, Jun 4, Jul 9, Aug 27, 2026), the same times in every zone.** Each affected hour is averaged from its remaining 3 intervals. That touches 0.05% of hours, so filling them in adds nothing.
8. **Load to zone mapping: Houston = Coast; North = North + North Central + East; South = Southern + South Central; West = West + Far West.** ERCOT publishes historical load by weather zone, so the weather zones were mapped to load zones by geography. The mapping is approximate because load zones are settlement constructs, not regions on a map.
9. **Temperature source: Open-Meteo (ERA5 reanalysis), hourly.** It is free, has no gaps, and covers any coordinate. Airport weather station data has missing hours.
10. **Temperature points: one airport per zone (Houston IAH, Dallas-Fort Worth, San Antonio, Midland).** Each is the largest load center in its zone. Midland stands in for the Permian Basin oil and gas load in the West zone.
11. **Gas price: Henry Hub daily spot price from EIA, used for all four zones.** It is the free, liquid national benchmark, and daily Texas hub prices (Houston Ship Channel, Waha) are not freely available. This is a limitation for the West zone: Waha (West Texas) gas often trades far below Henry Hub. In this sample it was negative for a record 25 straight trading days through March 12, 2026 (Reuters, via BOE Report, 2026-03-12: https://boereport.com/2026/03/12/us-natgas-prices-at-waha-hub-in-texas-remain-negative-for-record-25th-day/), and later reports say the streak continued into spring. Dividing by the higher Henry Hub price makes the West IMHR **lower** than an IMHR computed with local Waha gas, so the West's heat rate is understated relative to local fuel cost; when Waha is negative, a local IMHR has no meaning at all. The spread and volatility models do not use gas, so they are unaffected.
12. **Gas price spike kept ($30.72 on Jan 23, 2026; still elevated through Jan 29).** It was a real winter supply event, and removing it would hide the very stress the study is about.

## Cleaning (src/clean.py → data/processed/hourly_panel)

13. **Real-time prices averaged from 15-minute to hourly; the hour's min and max are kept as well.** This matches the hourly day-ahead price, and the min and max keep the intra-hour volatility.
14. **Hours with missing intervals: 16 zone-hours averaged from 3 intervals; an interval count column flags them.** Any of these hours can still be dropped later.
15. **Load summed from weather zones to load zones (decision 8 mapping).** As a check, the 8 weather zones sum exactly to ERCOT's total load, with a gap of 0 MW.
16. **Gas price assigned by operating day: each day uses the last price traded before it.** Gas traded on day D flows on D+1, and ERCOT's day-ahead market for D+1 clears on D. Under the same rule, the 118 weekend and holiday days carry forward the last traded price.
17. **All joins on UTC timestamps, then converted to Central time.** This handles daylight saving: Nov 2, 2025 has 25 hours and Mar 8, 2026 has 23, with none lost or doubled.
18. **Temperature check: no readings outside −20 to 125°F; the range was 4.1 to 109.8°F.** It is a sanity bound only, and nothing needed removing.
19. **Final panel: 35,040 rows (8,760 hours × 4 zones), no missing values.** It is a complete grid, so no hour drops out silently.
20. **Price spikes and negative prices kept.** They are real market outcomes. Day-ahead prices topped $1,000 in 42 zone-hours on Jan 25–26, 2026 (cold event, same week as the gas spike); real-time topped $1,000 in 7 zone-hours. Negative prices: 668 day-ahead and 1,463 real-time zone-hours. These are typical of hours with surplus wind and solar, though that hasn't been checked hour by hour. The robustness checks will be run with and without winsorizing.

## Features (src/features.py)

21. **Spread defined as DA − RT, hourly.** A positive spread means the day-ahead price came out higher than real time, so buying ahead overpaid.
22. **IMHR = power price ÷ Henry Hub gas price, computed for both DA and RT; checked first that gas is always above $0.** Dividing by the fuel cost separates scarcity from fuel prices. Negative power prices give negative IMHRs (668 DA and 1,463 RT zone-hours); these were kept because they mean power was in surplus.
23. **Load share (load_pct) = load ÷ the zone's highest load of the year.** It puts the large North zone and the small West zone on the same 0–1 "how close to peak" scale.
24. **rt_range = highest minus lowest 15-minute RT price within the hour.** It is a simple, model-free measure of intra-hour volatility.
25. **Peak = ERCOT on-peak: hour-ending 7–22 (hour-beginning 6–21), Central time, Monday–Friday, excluding NERC holidays.** This matches how ERCOT on-peak power is traded. In this year the excluded weekday holidays are Nov 27 and Dec 25, 2025, and Jan 1, May 25 and Sep 7, 2026; July 4, 2026 falls on a Saturday, which NERC does not move. The first version used hour-beginning 7–22 with holidays included and was corrected (see 47).
26. **Daily and peak tables are averages per zone per operating day.** Gas is priced daily, and averaging cancels hour-to-hour noise and reduces correlation between neighboring hours.

## Early findings (src/plots.py → figures/)

27. **Average spread barely moves with temperature or load between 40°F and 95°F (it stays around $0–2).** The relationship is in how wild the spread gets, not in its average level.
28. **Spread swings widen at the extremes.** The P90–P10 width is about $20 in mild weather, $140–290 below 40°F, and $28–43 above 90°F. At high load, North rises from $21 to $60 and South from $21 to $52.
29. **West is the wildest zone:** it has the highest spread variability (std $57, interquartile range $13.5) and real-time prices below zero in 10% of hours. North is close behind (std $56).
30. **Temperature and load overlap heavily.** The straight-line correlation r is 0.59–0.76, but temperature plus temperature squared explains 88% of load in Houston, North and South (56% in West). Variance inflation factors reach about 11 in a full quadratic, so the model will need centered variables, and the report should acknowledge the overlap.
31. **Noise by level:** the spread's standard deviation falls about a third from hourly to daily (for example Houston, $47 to $32). Peak has a lower standard deviation ($24–33), but only because the worst day (Jan 25, 2026) was a Sunday. On typical days peak is noisier than daily: its interquartile range is $10.0–11.6, against $7.5–11.5 for daily.

## Response surface regression (src/rsm.py → outputs/, figures/rsm_contour_*.png)

32. **Unit of analysis: one day per zone (365 days × 4 zones), with each zone modeled separately.** Daily data matches the daily gas price and cuts hourly noise. Separate models let each zone have its own surface.
33. **Three responses (Y):** daily mean spread (main), log of the within-day standard deviation of the spread (volatility), and daily mean day-ahead IMHR. Step 7 showed the average spread barely moves while its swings do, and the research question covers IMHR and volatility.
34. **Two factors (X): daily mean temperature and daily max load share.** Mean temperature is the day's weather. Max load share captures the tightest hour of the day, which is when scarcity sets prices.
35. **Model: full second-order surface, Y = b0 + T + L + T² + L² + T×L (the NCSS response surface model).** The squared terms allow the U-shape and the T×L term lets heat matter more when load is high.
36. **Factors coded to −1…+1 (the midpoint of the range becomes 0), following NCSS.** This makes coefficients comparable and stationary points easy to read. The trade-off: temperature is skewed (its mean is about 70°F but the middle of its range is 54–60°F), so midpoint coding leaves some correlation between T and T² (r = 0.64–0.71, against |r| = 0.43–0.61 with mean-centering). That adds some VIF to the T and T² terms. Mean-centering was tested: it lowers the T² VIF but raises the T VIF, so the maximum VIF stays high either way, because most of the overlap comes from load being driven by temperature. Fitted surfaces, predictions and R² are the same under either coding.
37. **Standard errors: Newey-West (HAC) with 7 lags.** Residuals are correlated from one day to the next (lag-1 autocorrelation of 0.2–0.6), which would make ordinary p-values too optimistic.
38. **Second-order terms tested jointly with a HAC Wald test (T², L², T×L = 0).** It answers whether the curved surface beats a flat plane. The NCSS lack-of-fit test needs repeated design points, which observational data do not have.
39. **Canonical analysis: the stationary point and eigenvalues classify each surface as a maximum, minimum or saddle, and the stationary point is flagged when it falls outside the data.** This is the NCSS way to read a fitted surface. A stationary point outside the data is extrapolation and is not interpreted.
40. **Robustness: every model refit (a) with Y winsorized at the 1st/99th percentile, and (b) without the Jan 23–29, 2026 cold-snap week.** These checks show whether a result depends on a handful of extreme days.
41. **Contours shaded only within ±5°F and ±0.05 load share of a real day.** The first version used the convex hull of the data, which also shaded the empty middle of the V-shaped temperature–load cloud. The surface is now shown only where real days exist.
42. **Scenarios use the average temperature and load of real cold, mild and hot days.** This avoids impossible inputs, such as freezing weather with record summer load.

## Model findings

43. **The mean spread surface is driven by the cold snap.** R² is 0.41–0.51, but it falls to 0.01–0.06 when winsorized or without the cold-snap week. On normal days, temperature and load do not predict the average spread. The cold-day prediction (about +$19 to +$48) reflects day-ahead prices pricing in scarcity that did not fully show up in real time.
44. **Spread volatility has a robust curved surface:** R² 0.17–0.26, which holds at 0.15–0.24 after winsorizing, and the second-order terms are significant in all zones (p < 0.001). Volatility is lowest on mild days (about $7.50–11 per MWh of within-day standard deviation), higher on hot days ($9–14), and highest on cold days ($19–30). North has a true bowl, with its minimum at about 62°F and 58% load. Without the cold-snap week, only North stays significant.
45. **IMHR is mostly a straight-line load story:** R² 0.09–0.31, with the linear model nearly as good and the second-order terms not significant (p 0.15–0.58, except West at 0.05). It holds up under both checks. The heat rate rises from about 8 MMBtu/MWh on mild days to 12–13 on hot days.
46. **Multicollinearity:** the maximum VIF is 27–57 (West is 10 without the cold snap). Individual coefficients are unstable, so the conclusions rest on the fitted surfaces, predictions and joint tests, not on single coefficients.

## Final checks (src/diagnostics.py)

47. **Peak fix changed no model results.** The regression uses the daily table, so R², surfaces and stationary points are identical. Only the peak table changed: 1,044 → 1,024 rows, mean peak spread $0.39 → $0.55, peak standard deviation up and interquartile range slightly down. The conclusion that daily is the least noisy Y on typical days still holds.
48. **Raw temperature–load correlation (Pearson r, separate from VIF):** daily mean temperature against daily max load share gives Houston 0.83, North 0.67, South 0.76 and West 0.76 (hourly 0.59–0.76). Pearson r understates the link because the relationship is U-shaped (see 30).
49. **Stationary points checked against real days (a point counts as supported if days fall within ±5°F and ±0.05 load share).** Volatility: Houston 62 days nearby, West 66, but North only 6 and South only 5. North's minimum (61.6°F, 58% load) sits in the thin middle of the V, so the "calmest point" is located with little direct data. Being inside the convex hull does not guarantee support.
50. **A small eigenvalue means the stationary point is poorly pinned down.** When one curvature is near zero relative to the other, the surface is almost flat along that direction (a long valley or ridge), so the point can slide along it with little change in Y. Volatility ratios: South 0.06, North 0.09, Houston 0.16, West 0.82. Only West's stationary point is sharply located; for the others the direction of the valley is more meaningful than the exact point.

## Side experiment: messy-data methods (src/experiments.py → outputs/messy_data_experiment.csv, figures/messy_data_stationary_points.png)

Not part of the main results, which stay OLS with HAC standard errors. This section tests whether methods built for messy data change the conclusions. It uses the same daily data, coded inputs and quadratic model, for both Ys and all 4 zones.

S1. **Huber robust regression (statsmodels RLM).** It reduces the pull of outlier days such as the cold snap. Fit is reported as a pseudo-R², which is R² weighted by the final robust weights.
S2. **Weighted least squares.** Weights = 1 / fitted variance, where the variance comes from regressing the first-pass OLS squared residuals on the same 6 terms. Fitted variances at or below zero were floored at 1% of the mean squared residual. This was needed on 124–194 of 365 days for mean spread, which makes WLS unreliable for that Y. It was needed on 0 days for volatility. HAC standard errors were kept.
S3. **Ridge (sklearn RidgeCV, intercept not penalized, penalty from 1e-4 to 1e6) under two cross-validation splits.** Block splits (5 contiguous chunks) test predicting an unseen season. Shuffled splits test predicting unseen days within the conditions already seen; this is slightly optimistic because neighboring days are correlated. Ridge gives no p-values.
S4. **Volatility result holds up.**
  - **Huber, WLS and shuffled-CV ridge:** keep every zone's shape (North bowl; Houston, South and West saddle), and the curvature stays significant (p ≤ 0.001) wherever a p-value exists.
  - **North's calm spot** stays at 59–64°F and 51–62% load.
  - **Houston and West** move by 2.4°F or less.
  - **South** moves 4–10°F, which matches its small eigenvalue ratio (0.06, entry 50): its stationary point is poorly pinned down.
  - **Shuffled-CV ridge** picks almost no penalty (α ≤ 0.84) and reproduces OLS, so the high VIF does not distort the fitted surface.
S5. **Mean-spread result does not hold up.**
  - **Huber:** treats 76–91 days as outliers, and its pseudo-R² falls to 0.04–0.06.
  - **WLS:** R² 0.01–0.06, with curvature not significant in 3 of 4 zones.
  - **Ridge:** shrinks the surface to nearly flat.
  - **Shapes and stationary points:** jump around.
  - **Conclusion:** this confirms entry 43, that the mean-spread surface is driven by a few extreme days.
S6. **Out-of-sample check (OLS, 5-fold CV).** Volatility predicts unseen days (CV R² 0.11–0.18, shuffled) but not unseen seasons (block CV R² −0.33 to −0.66). Mean spread fails both (−0.50 to −3.77). So the volatility surface describes this year's conditions; it has not been shown to forecast a new season. Block-CV ridge therefore shrinks most models to flat, and its stationary points are not interpreted.
S7. **Verdict:** the experiment strengthens the main findings and is worth one line in the report.

## Coding check (python src/rsm.py --compare-coding → outputs/coding_comparison.csv)

51. **Mean/standard-deviation coding was tested against range-midpoint coding; midpoint stays the default.**
  - **Unchanged (to about 12 decimal places):** R², stationary points in real units, surface shape, real-unit eigenvalues and the curvature Wald p-values. It is the same model with relabeled axes.
  - **Effect on VIF:** mean coding lowers the largest VIF in Houston (50 → 28), North (36 → 23) and West (50 → 17), but not South (27 → 28).
  - **The trade-off:** it moves the overlap onto T (VIF 2–12 → 23–28 in Houston, North and South), so every zone except West still has terms above 10.
  - **Why keep midpoint:** the drop is partial, and nothing that is interpreted changes. Midpoint coding keeps the NCSS −1…+1 convention.
52. **Coded eigenvalues depend on the coding, so the eigenvalue ratio in entry 50 is a coded-scale diagnostic.** Under mean coding the volatility ratios are South 0.10, North 0.14, Houston 0.15 and West 0.99, against 0.06, 0.09, 0.16 and 0.82 under midpoint coding. The ranking, and the conclusion that South and North have poorly pinned stationary points while West's is sharp, hold under both codings.
