# Data Issues Log

Problems found while collecting and cleaning the data, and how each was handled.

## 1. Missing real-time prices
- **What:** 4 of the 35,040 15-minute real-time prices are missing, at the same times in all 4 zones:
  Jan 8 2026 3:30pm, Jun 4 2026 3:30pm, Jul 9 2026 3:30pm, Aug 27 2026 10:30am.
- **Fix:** the hourly price for those 4 hours is the average of the 3 prices that are there.
- **Impact:** 4 of 8,760 hours (0.05%). Very small.

## 2. Duplicate real-time prices (energy-weighted zones)
- **What:** for each zone, the real-time data has two prices: the plain load-zone price and an
  "energy-weighted" version (LZ_*_EW).
- **Fix:** kept only the plain load-zone price, which is the same price type as the day-ahead data.

## 3. Load zones vs. weather zones
- **What:** prices are reported for 4 load zones, but load is reported for 8 weather zones.
- **Fix:** weather zones are combined by geography: Houston = Coast; North = North + North Central + East;
  South = Southern + South Central; West = West + Far West.
- **Impact:** an approximation, because the two kinds of zone don't line up exactly.

## 4. Gas prices are daily and skip weekends and holidays
- **What:** Henry Hub has no price on non-trading days, while the power data is hourly.
- **Fix:** each operating day uses the last price traded before the operating day (gas traded on day D flows on D+1, when the day-ahead power market for D+1 has cleared). Weekends and holidays carry that price forward, so Saturday, Sunday and Monday all use Friday's price.

## 5. Gas price spike
- **What:** the gas price ranges from $2.54 to $30.72; the high is a winter spike.
- **Fix:** kept, because it's a real market event. Heat rates (power price ÷ gas price) will look low on those days.

## 6. One temperature point per zone
- **What:** each zone's temperature comes from one airport (Houston, Dallas, San Antonio, Midland).
- **Impact:** this misses weather differences within a zone, which matters most for the North and West zones.
