#!/usr/bin/env python3
"""Build offline monthly and annual Freqtrade pairlists from 1d Feather OHLCV files."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

# ========================= USER SETTINGS =========================
EXCHANGE = "hyperliquid"  # Change this to kraken, krakenfutures, binance, etc.
DATA_ROOT = Path("user_data/data")
OUTPUT_DIR = Path("user_data/pairlists")
TOP_N = 30
MIN_PRICE = 0.01
QUOTE = None  # "USDC", "EUR", ...; None mixes quote currencies without FX conversion

MARKET_FILTER = "all"  # "all", "crypto" or "rwa" (HIP-3 namespace proxy)
# Hyperliquid HIP-3 builder-deployed market namespaces, rendered by CCXT
# with a hyphen (e.g. io:NVDA -> IO-NVDA). Extend for newer deployers.
HIP3_PREFIXES = (
    "XYZ-", "CASH-", "IO-", "PARA-", "MKTS-", "FLX-",
    "VNTL-", "HYNA-", "KM-", "ABCD-",
)
# Backwards compatible custom RWA ticker overrides. These are additional
# symbol prefixes, not an authoritative classification of asset types.
RWA_PREFIXES = ()

# Requirements for the *ranking period* (previous month for monthly lists,
# current year for annual lists). Days with zero volume are NOT active days.
MIN_MONTHLY_QUOTE_VOLUME = 100_000.0
MIN_MONTHLY_ACTIVE_DAYS = 7
MIN_YEARLY_QUOTE_VOLUME = 1_000_000.0
MIN_YEARLY_ACTIVE_DAYS = 30

# Freqtrade perpetual contract volume may require a contract-size conversion.
# The generator uses volume * daily close as an approximate notional.
# ================================================================


def check_settings():
    if MARKET_FILTER not in ("all", "crypto", "rwa"):
        raise ValueError("MARKET_FILTER must be 'all', 'crypto' or 'rwa'")
    if TOP_N < 1:
        raise ValueError("TOP_N must be >= 1")
    if MIN_PRICE < 0:
        raise ValueError("MIN_PRICE cannot be negative")
    if MIN_MONTHLY_ACTIVE_DAYS < 1 or MIN_YEARLY_ACTIVE_DAYS < 1:
        raise ValueError("Minimum active days must be >= 1")
    if MIN_MONTHLY_QUOTE_VOLUME < 0 or MIN_YEARLY_QUOTE_VOLUME < 0:
        raise ValueError("Minimum quote volumes cannot be negative")


def classify(pair):
    """Classification by ticker namespace, not verified asset class.

    'crypto' means ordinary/non-HIP-3 pairs. 'rwa' means namespaced HIP-3
    markets or manually added RWA prefixes. Builder markets can be crypto too.
    """
    base = pair.split("/", 1)[0].upper()
    prefixes = tuple(x.upper() for x in HIP3_PREFIXES + RWA_PREFIXES)
    return "rwa" if base.startswith(prefixes) else "crypto"


def rank(rows, min_volume, min_days):
    qualified = rows[
        (rows.quote_vol >= min_volume)
        & (rows.active_days >= min_days)
        & (rows.min_close >= MIN_PRICE)
    ]
    return (
        qualified.sort_values(["quote_vol", "pair"], ascending=[False, True])
        .head(TOP_N)["pair"]
        .tolist()
    )


def build_reports(data):
    """Monthly keys use the previous month's data; yearly keys are retrospective."""
    if data.empty:
        return {}, {}, {}

    # Start with the first active month and include the month after the last
    # active month so its ranking can be used without future candles.
    months = pd.period_range(data.month.min(), data.month.max() + 1, freq="M")
    monthly = {}
    for month in months[1:]:
        prev = data[data.month == month - 1]
        monthly[str(month)] = rank(
            prev, MIN_MONTHLY_QUOTE_VOLUME, MIN_MONTHLY_ACTIVE_DAYS
        )

    annual = {}
    for year in sorted(set(data.month.dt.year)):
        rows = data[data.month.dt.year == year]
        totals = rows.groupby("pair", as_index=False).agg(
            quote_vol=("quote_vol", "sum"),
            min_close=("min_close", "min"),
            active_days=("active_days", "sum"),
        )
        annual[str(year)] = rank(
            totals, MIN_YEARLY_QUOTE_VOLUME, MIN_YEARLY_ACTIVE_DAYS
        )

    combined = {}
    label = f"year_top_{TOP_N}"
    years = sorted(set(annual) | {month.split("-")[0] for month in monthly})
    for year in years:
        combined[year] = {
            month: selected for month, selected in monthly.items()
            if month.startswith(year + "-")
        }
        if year in annual:
            combined[year][label] = annual[year]
    return monthly, annual, combined


def collect(is_futures):
    folder = DATA_ROOT / EXCHANGE / ("futures" if is_futures else "")
    suffix = "-1d-futures" if is_futures else "-1d"
    records, quotes = [], set()
    files = sorted(folder.glob(f"*{suffix}.feather"))
    decoded = 0
    excluded_market = 0
    zero_days = 0
    total_days = 0
    no_activity = 0

    for f in files:
        stem = f.stem
        if not stem.endswith(suffix):
            continue
        parts = stem[:-len(suffix)].split("_")
        if len(parts) != (3 if is_futures else 2):
            print(f"WARNING: cannot decode pair filename: {f.name}")
            continue
        base, quote = parts[:2]
        pair = f"{base}/{quote}" + (f":{parts[2]}" if is_futures else "")
        decoded += 1
        if QUOTE is not None and quote != QUOTE:
            continue
        if MARKET_FILTER != "all" and classify(pair) != MARKET_FILTER:
            excluded_market += 1
            continue

        df = pd.read_feather(f, columns=["date", "close", "volume"])
        if df.empty:
            no_activity += 1
            continue
        df["date"] = (
            pd.to_datetime(df.date, unit="ms", utc=True)
            if pd.api.types.is_numeric_dtype(df.date)
            else pd.to_datetime(df.date, utc=True)
        )
        if df.date.isna().any() or df.date.duplicated().any():
            raise ValueError(f"Invalid or duplicate dates in {f}")
        if (not np.isfinite(df[["close", "volume"]].to_numpy()).all()
            or (df.close <= 0).any() or (df.volume < 0).any()):
            raise ValueError(f"Invalid price or volume in {f}")

        total_days += len(df)
        active = df.volume > 0
        zero_days += int((~active).sum())
        if not active.any():
            no_activity += 1
            continue

        # Critical: synthetic historical zero-volume candles must not make
        # a market appear active before it actually traded.
        df = df.loc[active].copy()
        df["month"] = df.date.dt.tz_localize(None).dt.to_period("M")
        df["quote_vol"] = df.volume * df.close
        if not np.isfinite(df.quote_vol.to_numpy()).all():
            raise ValueError(f"Quote volume overflow in {f}")

        monthly = df.groupby("month", as_index=False).agg(
            quote_vol=("quote_vol", "sum"),
            min_close=("close", "min"),
            active_days=("volume", "size"),
        )
        monthly["pair"] = pair
        records.append(monthly)
        quotes.add(quote)

    print(
        f"{folder}: {len(records)} active pair files / {len(files)} found; "
        f"{zero_days:,}/{total_days:,} zero-volume days excluded; "
        f"{no_activity} files without active trading; "
        f"{excluded_market} excluded by market filter"
    )
    if len(quotes) > 1:
        print(
            f"WARNING: mixed quote currencies {sorted(quotes)}; "
            "ranking volumes are not currency-normalized. Set QUOTE."
        )
    if is_futures:
        print(
            "NOTE: futures volume * close is an approximate notional; "
            "verify contract-size units before interpreting rankings."
        )
    return pd.concat(records, ignore_index=True) if records else pd.DataFrame()


def main():
    check_settings()
    if not (DATA_ROOT / EXCHANGE).is_dir():
        raise SystemExit(
            f"Exchange data directory not found: {DATA_ROOT / EXCHANGE}"
        )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for mode in ("spot", "futures"):
        data = collect(mode == "futures")
        if data.empty:
            print(f"No eligible {mode} active daily data; existing reports untouched.")
            continue

        monthly, annual, combined = build_reports(data)
        # Keep legacy filenames for MARKET_FILTER="all". Partition filtered
        # outputs so crypto-only and RWA-only reports do not overwrite them.
        q_suffix = f"_{QUOTE}" if QUOTE else ""
        market_suffix = f"_{MARKET_FILTER}" if MARKET_FILTER != "all" else ""
        for kind, report in (
            ("monthly", monthly),
            ("yearly", annual),
            ("monthly_yearly", combined),
        ):
            target = (
                OUTPUT_DIR /
                f"{EXCHANGE}_{mode}{q_suffix}{market_suffix}_{kind}.json"
            )
            tmp = target.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            tmp.replace(target)
            print(f"Saved {target}")
        print(
            f"{mode}: {len(monthly)} monthly lists, {len(annual)} annual lists. "
            "Annual rankings omit years with no active trading and "
            "are retrospective; partial ranking periods are possible."
        )


if __name__ == "__main__":
    main()
