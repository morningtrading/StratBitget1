import ccxt
import requests

exchange = ccxt.bitget({'enableRateLimit': True, 'options': {'defaultType': 'swap'}})
markets = exchange.load_markets()
future_symbols = [s for s, m in markets.items() if m.get('future', False) or m.get('swap', False)]
# Extract base tokens (e.g., STEEM from STEEM/USDT:USDT)
tokens = set()
for symbol in future_symbols:
    base = symbol.split('/')[0]
    tokens.add(base)
tokens = sorted(tokens)

# Fetch marketcap data from CoinGecko

# Fetch both marketcap and 24h volume from CoinGecko
def get_marketcap_and_volume_dict():
    url = 'https://api.coingecko.com/api/v3/coins/markets'
    params = {
        'vs_currency': 'usd',
        'order': 'market_cap_desc',
        'per_page': 250,
        'page': 1,
        'sparkline': 'false'
    }
    marketcap_dict = {}
    volume_dict = {}
    for page in range(1, 10):  # up to 2500 coins
        params['page'] = page
        resp = requests.get(url, params=params)
        if resp.status_code != 200:
            break
        data = resp.json()
        if not data:
            break
        for coin in data:
            symbol = coin['symbol'].upper()
            marketcap_dict[symbol] = coin['market_cap']
            volume_dict[symbol] = coin.get('total_volume', 0)
    return marketcap_dict, volume_dict


print("Fetching marketcap and volume data from CoinGecko...")
marketcap_dict, volume_dict = get_marketcap_and_volume_dict()

# Filter tokens by marketcap > 100,000,000 and 24h volume > 5,000,000
filtered_tokens = [
    t for t in tokens
    if marketcap_dict.get(t.upper(), 0) > 100_000_000 and volume_dict.get(t.upper(), 0) > 5_000_000
]
tokens_csv = ','.join(filtered_tokens)
print(tokens_csv)
print("counting tokens...", len(filtered_tokens),"   /n")
# Output a CSV file with only one line, suitable for bot.conf inclusion
with open('bitget_futures_tokens.csv', 'w') as f:
    f.write(tokens_csv)
