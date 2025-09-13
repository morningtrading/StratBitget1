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

def backtest_ema_cross_realistic(df, fast, slow):
    df = df.copy()
    df['ema_fast'] = df['close'].ewm(span=fast, adjust=False).mean()
    df['ema_slow'] = df['close'].ewm(span=slow, adjust=False).mean()
    df['signal'] = 0
    df.loc[df['ema_fast'] > df['ema_slow'], 'signal'] = 1
    df.loc[df['ema_fast'] < df['ema_slow'], 'signal'] = -1
    df['trade'] = df['signal'].diff().fillna(0)
    # Count all entry/exit signals (crosses)
    trade_events = df[df['trade'] != 0]
    num_signals = len(trade_events)
    trades = 0
    pnl = 0.0
    position = 0
    entry_price = 0.0
    for idx, row in df.iterrows():
        if position == 0:
            if row['trade'] == 1:
                position = 1
                entry_price = row['close']
            elif row['trade'] == -1:
                position = -1
                entry_price = row['close']
        elif position == 1:
            if row['trade'] == -1:
                pnl += row['close'] - entry_price
                trades += 1
                position = -1
                entry_price = row['close']
        elif position == -1:
            if row['trade'] == 1:
                pnl += entry_price - row['close']
                trades += 1
                position = 1
                entry_price = row['close']
    # Close any open position at the end
    if position == 1:
        pnl += df.iloc[-1]['close'] - entry_price
        trades += 1
    elif position == -1:
        pnl += entry_price - df.iloc[-1]['close']
        trades += 1
    return pnl, trades, num_signals

def main():
    exchange = make_exchange()
    exchange.load_markets()
    print("EMA Optimizer Results (Realistic):")
    for symbol in SYMBOLS:
        ccxt_symbol = symbol_to_ccxt(symbol)
        if ccxt_symbol not in exchange.markets:
            print(f"{symbol}: Market not found.")
            continue
        print(f"\nSymbol: {symbol}")
        df = fetch_ohlcv_df(exchange, ccxt_symbol, TIMEFRAME)
        print("First 5 rows of OHLCV data:")
        print(df.head())
        results = []
        debug_count = 0
        for fast in range(6, 41):
            for slow in range(11, 100):
                if slow > fast:
                    pnl, num_trades, num_signals = backtest_ema_cross_realistic(df, fast, slow)
                    results.append({'fast': fast, 'slow': slow, 'pnl': pnl, 'trades': num_trades, 'signals': num_signals})
                    # Print debug info for first EMA pair only
                    if debug_count == 0:
                        print(f"\nDEBUG: Fast EMA={fast}, Slow EMA={slow}")
                        print(f"Signals detected: {num_signals}, Trades: {num_trades}, PNL: {pnl:.2f}")
                        # Calculate and print EMA columns and trade column
                        df_debug = df.copy()
                        df_debug['ema_fast'] = df_debug['close'].ewm(span=fast, adjust=False).mean()
                        df_debug['ema_slow'] = df_debug['close'].ewm(span=slow, adjust=False).mean()
                        df_debug['signal'] = 0
                        df_debug.loc[df_debug['ema_fast'] > df_debug['ema_slow'], 'signal'] = 1
                        df_debug.loc[df_debug['ema_fast'] < df_debug['ema_slow'], 'signal'] = -1
                        df_debug['trade'] = df_debug['signal'].diff().fillna(0)
                        print("\nFirst 10 rows of EMA and trade columns:")
                        print(df_debug[['timestamp', 'close', 'ema_fast', 'ema_slow', 'signal', 'trade']].head(10))
                        print("\nAll trade events (nonzero 'trade' values):")
                        print(df_debug[df_debug['trade'] != 0][['timestamp', 'close', 'ema_fast', 'ema_slow', 'signal', 'trade']])
                        debug_count += 1
        top3 = sorted(results, key=lambda x: x['pnl'], reverse=True)[:3]
        for r in top3:
            print(f"Fast EMA: {r['fast']}, Slow EMA: {r['slow']}, PNL: {r['pnl']:.2f}, Trades: {r['trades']}, Signals: {r['signals']}")

if __name__ == "__main__":
    main()
