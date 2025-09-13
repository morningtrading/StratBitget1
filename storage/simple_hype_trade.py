import ccxt
import time
import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv('BITGET_API_KEY', '')
API_SECRET = os.getenv('BITGET_API_SECRET', '')
API_PASSWORD = os.getenv('BITGET_API_PASSWORD', '')

symbol = 'HYPE/USDT:USDT'  # Bitget futures symbol for HYPE
amount = 0.1

exchange = ccxt.bitget({
    'apiKey': API_KEY,
    'secret': API_SECRET,
    'password': API_PASSWORD,
    'enableRateLimit': True,
    'options': {'defaultType': 'swap'}
})

try:
    print("Fetching balance...")
    balance = exchange.fetch_balance()
    print("Balance fetched:", balance['total'])
except Exception as e:
    print("Error fetching balance:", e)

try:
    print(f"Placing market buy order for {amount} HYPE...")
    buy_order = exchange.create_market_buy_order(symbol, amount)
    print("Buy order result:", buy_order)
    order_id = buy_order.get('id')
    if order_id:
        print(f"Checking buy order status for id {order_id}...")
        order_status = exchange.fetch_order(order_id, symbol)
        print("Buy order status:", order_status)
except Exception as e:
    print("Error placing buy order:", e)
    exit(1)

print("Waiting 20 seconds...")
for i in range(20):
    print(f"...{i+1} seconds elapsed", end='\r')
    time.sleep(1)
print()

try:
    print(f"Placing market sell order for {amount} HYPE...")
    sell_order = exchange.create_market_sell_order(symbol, amount)
    print("Sell order result:", sell_order)
    order_id = sell_order.get('id')
    if order_id:
        print(f"Checking sell order status for id {order_id}...")
        order_status = exchange.fetch_order(order_id, symbol)
        print("Sell order status:", order_status)
except Exception as e:
    print("Error placing sell order:", e)
    exit(1)
# Place a market buy order
print(f"Placing market buy order for {amount} HYPE...")
buy_order = exchange.create_market_buy_order(symbol, amount)
print("Buy order result:", buy_order)

# Wait 20 seconds
print("Waiting 20 seconds...")
time.sleep(20)

# Place a market sell order
print(f"Placing market sell order for {amount} HYPE...")
sell_order = exchange.create_market_sell_order(symbol, amount)
print("Sell order result:", sell_order)
