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
LOOKBACK = 20000

# Helper for ccxt symbol format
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

def backtest_ema_cross(df, fast, slow):
    df = df.copy()
    df['ema_fast'] = df['close'].ewm(span=fast, adjust=False).mean()
    df['ema_slow'] = df['close'].ewm(span=slow, adjust=False).mean()
    df['signal'] = 0
    df.loc[df['ema_fast'] > df['ema_slow'], 'signal'] = 1
    df.loc[df['ema_fast'] < df['ema_slow'], 'signal'] = -1
    df['trade'] = df['signal'].diff().fillna(0)
    # Vectorized trade simulation
    long_entries = (df['trade'] == 1)
    long_exits = (df['trade'] == -1) & (df['signal'].shift(1) == 1)
    short_entries = (df['trade'] == -1)
    short_exits = (df['trade'] == 1) & (df['signal'].shift(1) == -1)
    long_pnl = (df.loc[long_exits, 'close'].values - df.loc[long_entries, 'close'].values).sum() if long_entries.any() and long_exits.any() else 0.0
    short_pnl = (df.loc[short_entries, 'close'].values - df.loc[short_exits, 'close'].values).sum() if short_entries.any() and short_exits.any() else 0.0
    num_trades = int(long_entries.sum() + short_entries.sum())
    return long_pnl + short_pnl, num_trades

def main():
    exchange = make_exchange()
    exchange.load_markets()
    print("EMA Optimizer Results:")
    for symbol in SYMBOLS:
        ccxt_symbol = symbol_to_ccxt(symbol)
        if ccxt_symbol not in exchange.markets:
            print(f"{symbol}: Market not found.")
            continue
        print(f"\nSymbol: {symbol}")
        df = fetch_ohlcv_df(exchange, ccxt_symbol, TIMEFRAME)
        results = []
        for fast in range(6, 41):
            for slow in range(11, 100):
                if slow > fast:
                    pnl, num_trades = backtest_ema_cross(df, fast, slow)
                    results.append({'fast': fast, 'slow': slow, 'pnl': pnl, 'trades': num_trades})
        top3 = sorted(results, key=lambda x: x['pnl'], reverse=True)[:3]
        for r in top3:
            print(f"Fast EMA: {r['fast']}, Slow EMA: {r['slow']}, PNL: {r['pnl']:.2f}, Trades: {r['trades']}")

if __name__ == "__main__":
    main()
