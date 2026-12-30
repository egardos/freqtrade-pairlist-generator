# Freqtrade Historical Pairlist Generator

Offline, exchange-adjustable **monthly and annual top-N pairlists** from [Freqtrade](https://www.freqtrade.io/) daily Feather OHLCV data. Supports both spot and futures where the selected exchange's historical data is available locally.

> This is a community utility, not an official Freqtrade component. It does not download data or place orders.

## Features

- Change **one setting** (`EXCHANGE`) to target any exchange directory managed by Freqtrade.
- Read `1d` Feather OHLCV files for **spot** and **futures** automatically.
- Rank pairs by **approximate quote volume** (`daily volume × daily closing price`).
- Produce monthly top-N lists using the **previous calendar month's data** to avoid lookahead in monthly selections.
- Produce retrospective **annual top-N** lists based on total volume in that calendar year, plus a combined per-year view.
- Optionally filter by quote currency (`EUR`, `USD`, `USDT`, etc.).
- Preserve reports for market types with no local data, rather than overwriting them with empty outputs.

## Requirements

- Python 3.10+ and `pandas`, `numpy`, and `pyarrow` (see `requirements.txt`).
- An existing Freqtrade installation with daily Feather candle files under `user_data/data/<exchange>/`.
- **Offline operation:** no exchange connection or API credentials needed.

## Install in an existing Freqtrade environment

From the Freqtrade project root (with your virtual environment activated):

```bash
git clone https://github.com/egardos/freqtrade-pairlist-generator.git
cp freqtrade-pairlist-generator/generate_pairlists_exchange.py scripts/
python scripts/generate_pairlists_exchange.py
```

You can also run the script directly after copying it to the Freqtrade root. Run it **from the Freqtrade root** because data and output paths are relative to the current working directory.

If dependencies are missing:

```bash
python -m pip install -r freqtrade-pairlist-generator/requirements.txt
```

## Configuration

Edit the settings at the top of `generate_pairlists_exchange.py`:

```python
EXCHANGE = 'hyperliquid'  # Change only this for another exchange
DATA_ROOT = Path('user_data/data')
OUTPUT_DIR = Path('user_data/pairlists')
TOP_N = 30
MIN_PRICE = 0.01
QUOTE = None  # Use 'EUR', 'USD', 'USDT', etc. for comparable quote-volume rankings
```

Examples: `kraken`, `krakenfutures`, `hyperliquid`, `binance`, `bybit`, `okx`. This is **not a hardcoded whitelist**: the generator works with any exchange whose data uses the expected Freqtrade Feather directory and naming conventions. An exchange identifier's presence does **not** imply official Freqtrade support for both spot and futures.

To check the exchange names recognized by your installation:

```bash
freqtrade list-exchanges --all
```

For Kraken EUR spot rankings, set `EXCHANGE = 'kraken'` and `QUOTE = 'EUR'`. For Kraken Futures, use the relevant exchange directory name (commonly `krakenfutures`) and the quote currency of your locally downloaded contracts.

## Input and output

Expected Freqtrade input paths include:

```text
user_data/data/kraken/ETH_EUR-1d.feather
user_data/data/hyperliquid/futures/BTC_USDC_USDC-1d-futures.feather
```

Each file must contain `date`, `close`, and `volume` columns. The script looks for files ending in `-1d.feather` for spot and `-1d-futures.feather` for futures, and decodes pair names from underscore-separated filename components. Unrecognized filenames are warned about and skipped.

For an exchange with daily spot and futures data, output files include:

```text
user_data/pairlists/hyperliquid_spot_monthly.json
user_data/pairlists/hyperliquid_spot_yearly.json
user_data/pairlists/hyperliquid_spot_monthly_yearly.json
user_data/pairlists/hyperliquid_futures_monthly.json
user_data/pairlists/hyperliquid_futures_yearly.json
user_data/pairlists/hyperliquid_futures_monthly_yearly.json
```

If `QUOTE = 'EUR'`, filenames include `_EUR` before `_monthly`, `_yearly`, etc.

### How ranking works

- **Monthly:** the list labeled `2025-03` uses ranking data from **February 2025**. Monthly labels run from the month after the first positive-volume month through the month after the last positive-volume month. If the prior month contains no eligible data, that month's list is empty. The final ranking may be based on a partial month if the downloaded data ends before month-end.
- **Yearly:** `2025` uses **January–December 2025** trading data; the first and last observed years may be incomplete.
- **Combined:** each year contains its monthly lists followed by `year_top_30` (or `year_top_N` if `TOP_N` differs) when that year has positive-volume data. A year with only monthly results (e.g. January ranked from December) has no annual key.
- `MIN_PRICE` filters out a pair if its **minimum daily closing price** in the corresponding ranking period is below the threshold.
- Sorting is deterministic: volume descending, then pair name ascending.

### Caveats

1. **Annual rankings are retrospective.** Do not use a year's full-year ranking to backtest trades earlier in that same year. For a live or non-lookahead strategy, use only information known at the trade date.
2. **Volume is an approximation:** `volume × daily close` is not actual trade-by-trade notional. Derivative contract volumes may have different units, so rankings may not be comparable across contracts.
3. **Mixed quote currencies:** `QUOTE = None` combines differently denominated volumes without currency conversion. Set a single `QUOTE` for meaningful volume comparisons.
4. Only pairs with **daily Feather history already present** are ranked. The script does not claim exchange-wide completeness or fetch missing data.
5. The script currently expects simple underscore-separated Freqtrade filenames. Exotic asset/quote names containing underscores may require extending the filename decoder.

## Verify output

```bash
python -m py_compile scripts/generate_pairlists_exchange.py
python scripts/generate_pairlists_exchange.py
python -m json.tool user_data/pairlists/hyperliquid_spot_monthly_yearly.json > /dev/null
```

Adjust the verification filename for your chosen exchange/quote and ensure that spot data actually exists.


## Filtering synthetic pre-launch history and choosing markets

Set the following options at the top of the generator:

```python
MARKET_FILTER = "all"               # "all", "crypto" or "rwa"
HIP3_PREFIXES = ("XYZ-", "CASH-", "IO-", "PARA-", "MKTS-", "FLX-", "VNTL-", "HYNA-", "KM-", "ABCD-")
RWA_PREFIXES = ()  # Optional custom prefixes for other known RWA assets
MIN_MONTHLY_QUOTE_VOLUME = 100_000.0
MIN_MONTHLY_ACTIVE_DAYS = 7
MIN_YEARLY_QUOTE_VOLUME = 1_000_000.0
MIN_YEARLY_ACTIVE_DAYS = 30
```

- **Crypto-only:** choose `MARKET_FILTER = "crypto"`. **RWA-only:** choose `MARKET_FILTER = "rwa"`. Both use the configured HIP-3 deployment-prefix heuristic; this is **not** an authoritative asset-class classification. In particular, HIP-3 contracts may reference crypto as well as stocks, commodities, or indices.
- `MARKET_FILTER = "all"` keeps the legacy filenames. Choosing `crypto` or `rwa` adds a suffix to the report filename so one universe does not overwrite the others.
- All **zero-volume candles are excluded** from activity calculations, ranking and yearly coverage. Entirely inactive files do not qualify. This avoids artificial Hyperliquid 2020–2022 yearly lists caused by synthetic zero-volume price history.
- Monthly selections use **only the previous month's** positive-volume days, subject to a minimum active-day count and estimated quote-volume threshold. Annual top-N lists apply their own year-wide thresholds.
- Minimum closing price is applied to active days only, rather than synthetic zero-volume price backfills.
- The generator logs the number of zero-volume days skipped. Annual rankings omit years without positive-volume trading; years with positive volume but insufficient liquidity can have empty rankings.
- **New HIP-3 families:** `IO-NVDA`, `IO-ANTH` and `IO-SNDK` were previously misclassified as crypto. The expanded list also covers known deployers such as `PARA-` and `MKTS-`. Extend `HIP3_PREFIXES` for future deployers. Bare spot tickers such as `NVDAX` and `NASDAQ` have no deployer namespace, so this heuristic cannot reliably classify them.
- **Limitations:** positive-volume backfilled or otherwise invalid candles are not detected automatically. Futures candle volume might be expressed in contracts requiring contract-size conversion; `volume * close` is only an approximate notional. Stablecoins and different currencies are not normalized when `QUOTE = None`.

To run the regression tests locally from the cloned repository:

```bash
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE).
