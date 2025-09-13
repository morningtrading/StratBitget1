# Bitget EMA Cross Strategy (SOLUSDT Perps)

This is a minimal EMA crossover strategy for Bitget USDT-margined perpetual futures on SOLUSDT, using ccxt. It opens a position when a fast EMA crosses a slow EMA and manages take-profit and stop-loss via market exits managed by the bot.

Important: Use at your own risk. Test on paper or with very small size first.

## Features
- Exchange access via `ccxt` (Bitget)
- Uses symbol: `SOLUSDT` (USDT-M perpetual) with linear contracts
- Fast/slow EMA crossover on close prices
- Single position mode: one open position at a time
- Risk params: position size in USDT, take-profit %, stop-loss %
- Polling loop with rate limiting and basic error handling

## Setup

### 1. Create your `.env` file (API credentials, never share this file!):
```
BITGET_API_KEY=your_bitget_api_key
BITGET_API_SECRET=your_bitget_api_secret
BITGET_API_PASSWORD=your_bitget_api_passphrase
```
You can copy `.env.example` and fill in your real keys.

### 2. Create or edit `bot.conf` for strategy and symbol settings:
```
[strategy]
SYMBOLS = SOL,ETH,XRP,HYPER,LTC
TIMEFRAME = 1m
FAST_EMA = 21
SLOW_EMA = 55
POSITION_SIZE_USDT = 50
TP_PCT = 0.01
SL_PCT = 0.005
POLL_SECONDS = 90
LEVERAGE = 3
```
- `SYMBOLS`: Comma-separated list of symbols (no /USDT, just base, e.g. SOL,ETH)
- `TP_PCT` and `SL_PCT` are decimals (e.g. 0.01 for 1%)
- All values can be tuned; see comments in the file for details.

### 3. Install packages
```
pip install -r requirements.txt
```

## Run
```
python src/run_strat1.py
```

## Notes
- The bot uses market orders and does not place resting TP/SL orders; it monitors price and exits when TP or SL hit.
- Ensure your Bitget account is in USDT-M linear contracts and has one-way mode.
- Mind ccxt/Bitget min trade size and lot step. The bot rounds to the symbol's amount precision.
- This code is educational; extend with logging, persistence, and better state handling for production use.
