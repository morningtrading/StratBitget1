import os
import configparser
import ccxt
import pandas as pd
from dotenv import load_dotenv

# Load config and .env
load_dotenv()
config = configparser.ConfigParser()
conf_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bot.conf')
if os.path.exists(conf_path):
    config.read(conf_path)
    conf = config['strategy'] if 'strategy' in config else {}
else:
    conf = {}

def get_conf(key, typ, env=None, default=None):
    if key in conf:
        return typ(conf[key])
    if env and os.getenv(env) is not None:
        return typ(os.getenv(env))
    return default

API_KEY = os.getenv('BITGET_API_KEY', '')
API_SECRET = os.getenv('BITGET_API_SECRET', '')
API_PASSWORD = os.getenv('BITGET_API_PASSWORD', '')
SYMBOLS_RAW = get_conf('SYMBOLS', str, 'SYMBOLS', 'SOL')
SYMBOLS = [s.strip().upper() for s in SYMBOLS_RAW.split(',') if s.strip()]
MARKET_TYPE = 'swap'
TIMEFRAME = get_conf('TIMEFRAME', str, 'TIMEFRAME', '5m')
LOOKBACK = 2500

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

def analyze_ema_pairs(df, fast_range, slow_range):
    import sys
    results = []
    debug_printed = False
    total_pairs = sum(1 for fast in fast_range for slow in slow_range if fast < slow)
    pair_count = 0
    for fast in fast_range:
        for slow in slow_range:
            if fast >= slow:
                continue
            pair_count += 1
            # Progress bar for EMA pairs
            progress = int(50 * pair_count / total_pairs)
            sys.stdout.write(f"\rEMA Progress: [{'#'*progress}{'.'*(50-progress)}] {pair_count}/{total_pairs}")
            sys.stdout.flush()
            df2 = df.copy()
            df2['ema_fast'] = df2['close'].ewm(span=fast, adjust=False).mean()
            df2['ema_slow'] = df2['close'].ewm(span=slow, adjust=False).mean()
            df2['signal'] = 0
            df2.loc[df2['ema_fast'] > df2['ema_slow'], 'signal'] = 1
            df2.loc[df2['ema_fast'] < df2['ema_slow'], 'signal'] = -1
            df2['trade'] = df2['signal'].diff().fillna(0)
            # Add trade_type column: 'Buy' if signal changes from -1 to 1, 'Sell' if 1 to -1, else ''
            df2['trade_type'] = ''
            df2.loc[(df2['trade'] == 2), 'trade_type'] = 'Buy'   # -1 to 1
            df2.loc[(df2['trade'] == -2), 'trade_type'] = 'Sell' # 1 to -1
            if not debug_printed:
                debug_printed = True
            results = []
            debug_printed = False
            import sys
            total_pairs = sum(1 for fast in fast_range for slow in slow_range if fast < slow)
            pair_count = 0
            for fast in fast_range:
                for slow in slow_range:
                    if fast >= slow:
                        continue
                    pair_count += 1
                    # Progress bar for EMA pairs
                    progress = int(50 * pair_count / total_pairs)
                    sys.stdout.write(f"\rEMA Progress: [{'#'*progress}{'.'*(50-progress)}] {pair_count}/{total_pairs}")
                    sys.stdout.flush()
                    df2 = df.copy()
                    df2['ema_fast'] = df2['close'].ewm(span=fast, adjust=False).mean()
                    df2['ema_slow'] = df2['close'].ewm(span=slow, adjust=False).mean()
                    df2['signal'] = 0
                    df2.loc[df2['ema_fast'] > df2['ema_slow'], 'signal'] = 1
                    df2.loc[df2['ema_fast'] < df2['ema_slow'], 'signal'] = -1
                    df2['trade'] = df2['signal'].diff().fillna(0)
                    # Add trade_type column: 'Buy' if signal changes from -1 to 1, 'Sell' if 1 to -1, else ''
                    df2['trade_type'] = ''
                    df2.loc[(df2['trade'] == 2), 'trade_type'] = 'Buy'   # -1 to 1
                    df2.loc[(df2['trade'] == -2), 'trade_type'] = 'Sell' # 1 to -1
                    if not debug_printed:
                        debug_printed = True
                    trades = []
                    entry_price = None
                    last_trade_type = None
                    for idx, row in df2.iterrows():
                        if row['trade_type'] == 'Buy':
                            entry_price = row['close']
                            last_trade_type = 'Buy'
                        elif row['trade_type'] == 'Sell' and entry_price is not None:
                            # Calculate PNL for completed trade (raw percentage, not normalized)
                            pnl = (row['close'] - entry_price) / entry_price
                            trades.append(pnl)
                            entry_price = None
                            last_trade_type = 'Sell'
                    # If last trade was Buy and still open at end, close at last price
                    if entry_price is not None and last_trade_type == 'Buy':
                        pnl = (df2.iloc[-1]['close'] - entry_price) / entry_price
                        trades.append(pnl)
                    cum_pnl = sum(trades)
                    results.append({
                        'fast': fast,
                        'slow': slow,
                        'cum_pnl': cum_pnl,
                        'trades': trades
                    })
            print()  # Newline after progress bar
            return results

