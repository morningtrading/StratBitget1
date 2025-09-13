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

ATR_MULT = 2.5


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

def compute_atr(df, period=14):
    high = df['high']
    low = df['low']
    close = df['close']
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)
    atr = tr.rolling(window=period, min_periods=1).mean()
    return atr

def vectorized_ema_screener_trailing_atr(df, fast_range, slow_range, atr_mult=ATR_MULT):
    best_result = None
    close = df['close'].values
    atr = df['atr'].values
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
            trades = []
            num_longs = 0
            num_shorts = 0
            i, j = 0, 0
            while i < len(buy_idx) and j < len(sell_idx):
                if buy_idx[i] < sell_idx[j]:
                    entry = buy_idx[i]
                    entry_price = close[entry]
                    stop = entry_price - atr[entry] * atr_mult
                    exit = sell_idx[j]
                    # Trailing stop logic
                    for k in range(entry+1, exit+1):
                        stop = max(stop, close[k] - atr[k] * atr_mult)
                        if close[k] < stop:
                            exit = k
                            break
                    pct_pnl = (close[exit] - entry_price) / entry_price
                    pnl = pct_pnl * POSITION_SIZE_USDT
                    trades.append(pnl)
                    num_longs += 1
                    i += 1
                    j += 1
                else:
                    j += 1
            if i < len(buy_idx):
                entry = buy_idx[i]
                entry_price = close[entry]
                stop = entry_price - atr[entry] * atr_mult
                exit = len(close) - 1
                for k in range(entry+1, exit+1):
                    stop = max(stop, close[k] - atr[k] * atr_mult)
                    if close[k] < stop:
                        exit = k
                        break
                pct_pnl = (close[exit] - entry_price) / entry_price
                pnl = pct_pnl * POSITION_SIZE_USDT
                trades.append(pnl)
                num_longs += 1
            pnl_sum = sum(trades)
            wins = sum(1 for t in trades if t > 0)
            losses = sum(1 for t in trades if t < 0)
            equity_curve = np.cumsum(trades)
            max_dd = 0
            if len(equity_curve) > 0:
                running_max = np.maximum.accumulate(equity_curve)
                drawdowns = running_max - equity_curve
                max_dd = np.max(drawdowns)
            ratio = pnl_sum / max_dd if max_dd != 0 else float('inf')
            if (best_result is None) or (pnl_sum > best_result['pnl']):
                best_result = {
                    'fast': fast,
                    'slow': slow,
                    'pnl': pnl_sum,
                    'wins': wins,
                    'losses': losses,
                    'max_dd': max_dd,
                    'num_trades': len(trades),
                    'ratio': ratio,
                    'num_longs': num_longs,
                    'num_shorts': num_shorts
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
            df['atr'] = compute_atr(df)
            tf_result = vectorized_ema_screener_trailing_atr(df, fast_range, slow_range)
            if tf_result:
                tf_result['timeframe'] = timeframe
                tf_results.append(tf_result)
        if tf_results:
            tf_results = sorted(tf_results, key=lambda x: x['pnl'], reverse=True)
            best = tf_results[0]
            final_results.append({
                'symbol': symbol,
                'timeframe': best['timeframe'],
                'fast': best['fast'],
                'slow': best['slow'],
                'pnl': best['pnl'],
                'max_dd': best['max_dd'],
                'ratio': best['ratio'],
                'num_longs': best['num_longs'],
                'num_shorts': best['num_shorts']
            })

    if final_results:
        # Sort by PNL descending
        final_results = sorted(final_results, key=lambda x: x['pnl'], reverse=True)
        print("\nFINAL TABLE (Best across all timeframes for each symbol, ATR trailing stop):")
        print("| Symbol | Timeframe | Fast EMA | Slow EMA | PNL      | Drawdown | PNL/DD  | Longs | Shorts |")
        print("|--------|-----------|----------|----------|----------|----------|---------|-------|--------|")
        for res in final_results:
            print(f"| {res['symbol']:6} | {res['timeframe']:9} | {res['fast']:8} | {res['slow']:8} | {res['pnl']:8.2f} | {-res['max_dd']:8.2f} | {res['ratio']:7.2f} | {res['num_longs']:5} | {res['num_shorts']:6} |")

if __name__ == "__main__":
    main()
