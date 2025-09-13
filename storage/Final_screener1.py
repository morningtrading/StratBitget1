import ccxt
import pandas as pd
import numpy as np
import time
import os
import pickle

# --- CONFIG ---
EXCHANGE = 'bitget'
# Load symbols from bitget_futures_tokens.csv (one line, comma-separated)
def load_symbols_from_csv(path='bitget_futures_tokens.csv'):
    if not os.path.exists(path):
        raise FileNotFoundError(f"Symbol file {path} not found.")
    with open(path, 'r') as f:
        line = f.readline().strip()
        if not line:
            raise ValueError(f"Symbol file {path} is empty.")
        return [s.strip() + '/USDT:USDT' if '/USDT:USDT' not in s else s.strip() for s in line.split(',') if s.strip()]
SYMBOLS = load_symbols_from_csv()
TIMEFRAMES = ['1m','3m','5m','15m','30m','1h', '4h']  # Replace with your list or load from config
SINCE = int((time.time() - 365*24*60*60) * 1000)  # 1 year ago
LIMIT = 1000
CACHE_DIR = 'cache_ohlcv'
FAST_EMA_RANGE = range(6, 22, 2)
SLOW_EMA_RANGE = range(20, 102, 4)
ATR_PERIODS = [7, 14, 21]

# --- UTILS ---
def ensure_cache_dir():
    if not os.path.exists(CACHE_DIR):
        os.makedirs(CACHE_DIR)

def cache_path(symbol, timeframe):
    safe_symbol = symbol.replace('/', '_').replace(':', '_')
    return os.path.join(CACHE_DIR, f'{safe_symbol}_{timeframe}.pkl')

def fetch_ohlcv_cached(exchange, symbol, timeframe, since, limit):
    ensure_cache_dir()
    path = cache_path(symbol, timeframe)
    if os.path.exists(path):
        with open(path, 'rb') as f:
            return pickle.load(f)
    ohlcv = []
    since_local = since
    while True:
        batch = exchange.fetch_ohlcv(symbol, timeframe, since_local, limit)
        if not batch:
            break
        ohlcv.extend(batch)
        if len(batch) < limit:
            break
        since_local = batch[-1][0] + 1
        time.sleep(exchange.rateLimit / 1000)
    with open(path, 'wb') as f:
        pickle.dump(ohlcv, f)
    return ohlcv

def compute_indicators(df, fast_ema_range, slow_ema_range, atr_periods):
    for period in set(list(fast_ema_range) + list(slow_ema_range)):
        df[f'EMA_{period}'] = df['close'].ewm(span=period, adjust=False).mean()
    for period in atr_periods:
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        df[f'ATR_{period}'] = tr.rolling(window=period).mean()
    return df

def vectorized_ema_cross_grid(df, fast_ema_range, slow_ema_range):
    results = []
    for fast in fast_ema_range:
        for slow in slow_ema_range:
            if fast >= slow:
                continue
            fast_col = f'EMA_{fast}'
            slow_col = f'EMA_{slow}'
            cross = (df[fast_col] > df[slow_col]).astype(int)
            cross_shift = cross.shift(1, fill_value=0)
            signals = cross - cross_shift
            # 1 = long entry, -1 = short entry
            # Vectorized simple PNL: buy on long entry, sell on next short entry, and vice versa
            entries = signals[signals != 0]
            pnl = 0
            last_entry = None
            last_price = None
            for idx, sig in entries.items():
                price = df.loc[idx, 'close']
                if sig == 1:  # long entry
                    if last_entry is None:
                        last_entry = 'long'
                        last_price = price
                elif sig == -1:  # short entry
                    if last_entry == 'long':
                        pnl += price - last_price
                        last_entry = None
                        last_price = None
            # If still in a trade at the end, close at last price
            if last_entry == 'long' and last_price is not None:
                pnl += df['close'].iloc[-1] - last_price
            results.append({'fast': fast, 'slow': slow, 'long_signals': signals.value_counts().get(1, 0), 'short_signals': signals.value_counts().get(-1, 0), 'cum_pnl': pnl})
    return pd.DataFrame(results)

def main():
    exchange = getattr(ccxt, EXCHANGE)({'enableRateLimit': True, 'options': {'defaultType': 'swap'}})
    all_results = []
    for symbol in SYMBOLS:
        for timeframe in TIMEFRAMES:
            print(f'Processing {symbol} {timeframe}')
            ohlcv = fetch_ohlcv_cached(exchange, symbol, timeframe, SINCE, LIMIT)
            if not ohlcv or len(ohlcv) < 100:
                print(f'Not enough data for {symbol} {timeframe}')
                continue
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            df.set_index('timestamp', inplace=True)
            df = compute_indicators(df, FAST_EMA_RANGE, SLOW_EMA_RANGE, ATR_PERIODS)
            grid = vectorized_ema_cross_grid(df, FAST_EMA_RANGE, SLOW_EMA_RANGE)
            grid['symbol'] = symbol
            grid['timeframe'] = timeframe
            all_results.append(grid)

    if all_results:
        final = pd.concat(all_results, ignore_index=True)
        # For each symbol, display only the top 3 by cumulative PNL
        top3 = final.sort_values(['symbol', 'cum_pnl'], ascending=[True, False]).groupby('symbol').head(3)
        top3.to_csv('Final_screener1_top3_results.csv', index=False)
        print(top3)
    else:
        print('No results.')

if __name__ == '__main__':
    main()
