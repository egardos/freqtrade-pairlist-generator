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

- **Monthly:** the list labeled `2025-03` uses ranking data from **February 2025**. Months are enumerated across the observed date range; if the prior month contains no eligible data, that month's list is empty.
- **Yearly:** `2025` uses **January–December 2025** trading data; the first and last observed years may be incomplete.
- **Combined:** each year contains its monthly lists followed by `year_top_30` (or `year_top_N` if `TOP_N` differs).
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

## License

[MIT](LICENSE).
