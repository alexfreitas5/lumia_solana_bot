
# Lúmia • Solana Radar (Telegram Bot)

24/7 Telegram bot that reads group/channel messages, extracts Solana token mints,
and returns a fast risk/market scan using DexScreener + RugCheck/GoPlus.

## Environment variables
- TELEGRAM_BOT_TOKEN (required)
- RUGCHECK_API_KEY (optional)

## Run locally
```
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN=your_token_here
python main.py
```
