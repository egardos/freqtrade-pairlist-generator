"""Offline Freqtrade daily Feather pairlist generator. Run from Freqtrade root."""
import json
from pathlib import Path
import pandas as pd
import numpy as np

EXCHANGE = 'hyperliquid'  # Any Freqtrade exchange ID, e.g. kraken, krakenfutures, binance
DATA_ROOT = Path('user_data/data')
OUTPUT_DIR = Path('user_data/pairlists')
TOP_N = 30
MIN_PRICE = 0.01
QUOTE = None  # e.g. 'USDT', 'USD', 'EUR'; None preserves original mixed-quote ranking


def rank(frame):
    return frame.sort_values(['quote_vol', 'pair'], ascending=[False, True]).head(TOP_N)['pair'].tolist()


def build_reports(data):
    if data.empty:
        return {}, {}, {}
    months = pd.period_range(data.month.min(), data.month.max(), freq='M')
    eligible = data[data.min_close >= MIN_PRICE]
    monthly = {}
    for month in months[1:]:
        monthly[str(month)] = rank(eligible[eligible.month == month - 1])
    annual = {}
    for year in sorted(set(months.year)):
        rows = data[data.month.dt.year == year]
        totals = rows.groupby('pair', as_index=False).agg(quote_vol=('quote_vol', 'sum'), min_close=('min_close', 'min'))
        annual[str(year)] = rank(totals[totals.min_close >= MIN_PRICE])
    combined = {}
    for year, pairs in annual.items():
        combined[year] = {m: p for m, p in monthly.items() if m.startswith(year + '-')}
        combined[year]['year_top_30' if TOP_N == 30 else `year_top_${TOP_N}`] = pairs
    return monthly, annual, combined


def collect(is_futures):
    folder = DATA_ROOT / EXCHANGE / ('futures' if is_futures else '')
    suffix = '-1d-futures' if is_futures else '-1d'
    records, quotes = [], set()
    files = sorted(folder.glob(f'*{suffix}.feather'))
    for f in files:
        parts = f.stem[:-len(suffix)].split('_')
        if len(parts) != (3 if is_futures else 2):
            print(f'WARNING: cannot decode pair filename: {f.name}')
            continue
        base, quote = parts[:2]
        if QUOTE is not None and quote != QUOTE:
            continue
        pair = f'{base}/{quote}' + (f':{parts[2]}' if is_futures else '')
        df = pd.read_feather(f, columns=['date', 'close', 'volume'])
        if df.empty:
            continue
        df['date'] = pd.to_datetime(df.date, unit='ms', utc=True) if pd.api.types.is_numeric_dtype(df.date) else pd.to_datetime(df.date, utc=True)
        if df.date.isna().any() or df.date.duplicated().any():
            raise ValueError(f'Invalid or duplicate dates in {f}')
        if not np.isfinite(df[['close','volume']].to_numpy()).all() or (df.close <= 0).any() or (df.volume < 0).any():
            raise ValueError(f'Invalid price or volume in {f}')
        df['month'] = df.date.dt.tz_localize(None).dt.to_period('M')
        df['quote_vol'] = df.volume * df.close
        monthly = df.groupby('month', as_index=False).agg(quote_vol=('quote_vol','sum'), min_close=('close','min'))
        monthly['pair'] = pair
        records.append(monthly)
        quotes.add(quote)
    print(f'{folder}: {len(records)} usable pair files / {len(files)} found')
    if len(quotes) > 1:
        print(f'WARNING: mixed quote currencies {sorted(quotes)}; volumes and price threshold are not currency-normalized. Set QUOTE for comparable rankings.')
    return pd.concat(records, ignore_index=True) if records else pd.DataFrame()


def main():
    if not (DATA_ROOT / EXCHANGE).is_dir():
        raise SystemExit(f'Exchange data directory not found: {DATA_ROOT / EXCHANGE}')
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for mode in ('spot', 'futures'):
        data = collect(mode == 'futures')
        if data.empty:
            print(f'No {mode} daily data; existing reports left untouched.')
            continue
        monthly, annual, combined = build_reports(data)
        for kind, report in [('monthly', monthly), ('yearly', annual), ('monthly_yearly', combined)]:
            quote_suffix = f'_{QUOTE}' if QUOTE else ''
            path = OUTPUT_DIR / f'{EXCHANGE}_{mode}{quote_suffix}_{kind}.json'
            tmp = path.with_suffix('.json.tmp')
            tmp.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
            tmp.replace(path)
            print(f'Saved {path}')
        print(f'{mode}: {len(monthly)} monthly lists, {len(annual)} annual lists. First/last years may be partial; annual lists are retrospective.')


if __name__ == '__main__':
    main()
