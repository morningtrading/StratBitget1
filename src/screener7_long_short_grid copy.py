import os
import configparser
import ccxt
import pandas as pd
from dotenv import load_dotenv
import numpy as np

def get_conf(key, typ, env=None, default=None):
    if key in conf:
        return typ(conf[key])
    if env and os.getenv(env) is not None:
        return typ(os.getenv(env))
    return default

# Load config and .env
load_dotenv()
config = configparser.ConfigParser()
conf_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bot.conf')
if os.path.exists(conf_path):
    config.read(conf_path)
    conf = config['strategy'] if 'strategy' in config else {}
else:
    conf = {}

API_KEY = os.getenv('BITGET_API_KEY', '')
API_SECRET = os.getenv('BITGET_API_SECRET', '')
API_PASSWORD = os.getenv('BITGET_API_PASSWORD', '')
SYMBOLS_RAW = get_conf('SYMBOLS', str, 'SYMBOLS', 'SOL')
SYMBOLS = [s.strip().upper() for s in SYMBOLS_RAW.split(',') if s.strip()]
MARKET_TYPE = 'swap'
TIMEFRAMES_RAW = get_conf('TIMEFRAME', str, 'TIMEFRAME', '5m')
TIMEFRAMES = [tf.strip() for tf in TIMEFRAMES_RAW.split(',') if tf.strip()]
LOOKBACK = 2500
POSITION_SIZE_USDT = get_conf('POSITION_SIZE_USDT', float, 'POSITION_SIZE_USDT', 50.0)

# Parse TP/SL lists from config
TP_PCT_LIST = [float(x) for x in get_conf('TP_PCT', str, 'TP_PCT', '0.02').split(',')]
SL_PCT_LIST = [float(x) for x in get_conf('SL_PCT', str, 'SL_PCT', '0.04').split(',')]

def symbol_to_ccxt(symbol):
    return f"{symbol}/USDT:USDT"

def make_exchange():
    params = {
        'enableRateLimit': True,
        'options': {'defaultType': MARKET_TYPE}
    }
    if API_KEY and API_SECRET and API_PASSWORD:
        params.update({'apiKey': API_KEY, 'secret': API_SECRET, 'password': API_PASSWORD})
    return ccxt.bitget(params)

def fetch_ohlcv_df(exchange, symbol, timeframe, limit=LOOKBACK):
    ohlcv = exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
    df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
    df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms', utc=True)
    return df

def precompute_emas(df, fast_range, slow_range):
    for span in set(list(fast_range) + list(slow_range)):
        df[f'ema_{span}'] = df['close'].ewm(span=span, adjust=False).mean()
    return df

def vectorized_ema_screener_long_short(df, fast_range, slow_range, tp_pct, sl_pct):
    best_result = None
    close = df['close'].values
    for fast in fast_range:
        fast_ema = df[f'ema_{fast}'].values
        for slow in slow_range:
            if fast >= slow:
                continue
            slow_ema = df[f'ema_{slow}'].values
            signal = np.where(fast_ema > slow_ema, 1, np.where(fast_ema < slow_ema, -1, 0))
            trade = np.diff(signal, prepend=signal[0])
            buy_idx = np.where(trade == 2)[0]
            sell_idx = np.where(trade == -2)[0]
            # Long trades
            long_trades = []
            i, j = 0, 0
            while i < len(buy_idx) and j < len(sell_idx):
                if buy_idx[i] < sell_idx[j]:
                    entry = buy_idx[i]
                    entry_price = close[entry]
                    stop = entry_price * (1 - sl_pct)
                    tp = entry_price * (1 + tp_pct)
                    exit = sell_idx[j]
                    for k in range(entry+1, exit+1):
                        if close[k] <= stop:
                            exit = k
                            break
                        if close[k] >= tp:
                            exit = k
                            break
                    pct_pnl = (close[exit] - entry_price) / entry_price
                    pnl = pct_pnl * POSITION_SIZE_USDT
                    long_trades.append(pnl)
                    i += 1
                    j += 1
                else:
                    j += 1
            if i < len(buy_idx):
                entry = buy_idx[i]
                entry_price = close[entry]
                stop = entry_price * (1 - sl_pct)
                tp = entry_price * (1 + tp_pct)
                exit = len(close) - 1
                for k in range(entry+1, exit+1):
                    if close[k] <= stop:
                        exit = k
                        break
                    if close[k] >= tp:
                        exit = k
                        break
                pct_pnl = (close[exit] - entry_price) / entry_price
                pnl = pct_pnl * POSITION_SIZE_USDT
                long_trades.append(pnl)
            # Short trades
            short_trades = []
            i, j = 0, 0
            while j < len(sell_idx) and i < len(buy_idx):
                if sell_idx[j] < buy_idx[i]:
                    entry = sell_idx[j]
                    entry_price = close[entry]
                    stop = entry_price * (1 + sl_pct)
                    tp = entry_price * (1 - tp_pct)
                    exit = buy_idx[i]
                    for k in range(entry+1, exit+1):
                        if close[k] >= stop:
                            exit = k
                            break
                        if close[k] <= tp:
                            exit = k
                            break
                    pct_pnl = (entry_price - close[exit]) / entry_price
                    pnl = pct_pnl * POSITION_SIZE_USDT
                    short_trades.append(pnl)
                    j += 1
                    i += 1
                else:
                    i += 1
            if j < len(sell_idx):
                entry = sell_idx[j]
                entry_price = close[entry]
                stop = entry_price * (1 + sl_pct)
                tp = entry_price * (1 - tp_pct)
                exit = len(close) - 1
                for k in range(entry+1, exit+1):
                    if close[k] >= stop:
                        exit = k
                        break
                    if close[k] <= tp:
                        exit = k
                        break
                pct_pnl = (entry_price - close[exit]) / entry_price
                pnl = pct_pnl * POSITION_SIZE_USDT
                short_trades.append(pnl)
            # Calculate stats
            long_pnl = sum(long_trades)
            short_pnl = sum(short_trades)
            long_curve = np.cumsum(long_trades)
            short_curve = np.cumsum(short_trades)
            long_dd = np.max(np.maximum.accumulate(long_curve) - long_curve) if len(long_curve) > 0 else 0
            short_dd = np.max(np.maximum.accumulate(short_curve) - short_curve) if len(short_curve) > 0 else 0
            long_ratio = long_pnl / long_dd if long_dd != 0 else float('inf')
            short_ratio = short_pnl / short_dd if short_dd != 0 else float('inf')
            if (best_result is None) or (long_pnl + short_pnl > best_result['total_pnl']):
                best_result = {
                    'fast': fast,
                    'slow': slow,
                    'long_pnl': long_pnl,
                    'short_pnl': short_pnl,
                    'long_dd': long_dd,
                    'short_dd': short_dd,
                    'long_ratio': long_ratio,
                    'short_ratio': short_ratio,
                    'num_longs': len(long_trades),
                    'num_shorts': len(short_trades),
                    'total_pnl': long_pnl + short_pnl
                }
    return best_result

def main():
    exchange = make_exchange()
    fast_range = range(6, 47, 2)
    slow_range = range(15, 96, 5)
    final_results = []
    for symbol in SYMBOLS:
        tf_results = []
        for timeframe in TIMEFRAMES:
            try:
                df = fetch_ohlcv_df(exchange, symbol_to_ccxt(symbol), timeframe)
            except Exception:
                continue
            if df.empty:
                continue
            df = precompute_emas(df, fast_range, slow_range)
            best_combo = None
            for tp_pct in TP_PCT_LIST:
                for sl_pct in SL_PCT_LIST:
                    tf_result = vectorized_ema_screener_long_short(df, fast_range, slow_range, tp_pct, sl_pct)
                    if tf_result:
                        tf_result['tp_pct'] = tp_pct
                        tf_result['sl_pct'] = sl_pct
                        tf_result['timeframe'] = timeframe
                        if (best_combo is None) or (tf_result['total_pnl'] > best_combo['total_pnl']):
                            best_combo = tf_result
            if best_combo:
                tf_results.append(best_combo)
        if tf_results:
            tf_results = sorted(tf_results, key=lambda x: x['total_pnl'], reverse=True)
            best = tf_results[0]
            final_results.append({
                'symbol': symbol,
                'timeframe': best['timeframe'],
                'fast': best['fast'],
                'slow': best['slow'],
                'long_pnl': best['long_pnl'],
                'short_pnl': best['short_pnl'],
                'long_dd': best['long_dd'],
                'short_dd': best['short_dd'],
                'long_ratio': best['long_ratio'],
                'short_ratio': best['short_ratio'],
                'num_longs': best['num_longs'],
                'num_shorts': best['num_shorts'],
                'total_pnl': best['total_pnl'],
                'tp_pct': best['tp_pct'],
                'sl_pct': best['sl_pct']
            })

    if final_results:
        final_results = sorted(final_results, key=lambda x: x['total_pnl'], reverse=True)
        print("\nFINAL TABLE (Best across all timeframes and TP/SL for each symbol, long & short):")
        print("| Symbol | Timeframe | Fast EMA | Slow EMA | TP%  | SL%  | Long PNL | Long DD  | Longs | Short PNL | Short DD | Shorts | Total PNL |")
        print("|--------|-----------|----------|----------|------|------|----------|----------|-------|-----------|----------|--------|-----------|")
        for res in final_results:
            print(f"| {res['symbol']:6} | {res['timeframe']:9} | {res['fast']:8} | {res['slow']:8} | {res['tp_pct']:.2f} | {res['sl_pct']:.2f} | {res['long_pnl']:8.2f} | {-res['long_dd']:8.2f} | {res['num_longs']:5} | {res['short_pnl']:9.2f} | {-res['short_dd']:8.2f} | {res['num_shorts']:6} | {res['total_pnl']:10.2f} |")

if __name__ == "__main__":
    main()
