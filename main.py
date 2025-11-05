
# main.py — Lúmia • Solana Radar (Telegram Bot 24/7)
# Dependencies: python-telegram-bot==21.6, httpx==0.27, python-dotenv==1.0
# Env vars: TELEGRAM_BOT_TOKEN (required), RUGCHECK_API_KEY (optional)

import os, re, asyncio
from typing import Dict, Any, Optional
import httpx
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    ApplicationBuilder, MessageHandler, CommandHandler, ContextTypes, filters
)

load_dotenv()
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
RUGCHECK_API_KEY = os.getenv("RUGCHECK_API_KEY")  # optional

if not BOT_TOKEN:
    raise RuntimeError("Missing TELEGRAM_BOT_TOKEN env var. Set it in Railway Variables.")

# --- Regex para extrair mints Solana ---
SOL_MINT_RX = re.compile(r'(?P<mint>[1-9A-HJ-NP-Za-km-z]{32,44})')
PUMP_RX     = re.compile(r'(?:pump\.fun|birdeye\.so|rugcheck|photon|raydium)[^\s]*([1-9A-HJ-NP-Za-km-z]{32,44})', re.I)

# --- Endpoints ---
DEX_TOKEN_URL = "https://api.dexscreener.com/latest/dex/tokens/{mint}"
RUGCHECK_SUMMARY = "https://api.rugcheck.xyz/v1/bulk/tokens/summary"
GOPLUS_SOL_URL = "https://api.gopluslabs.io/api/v1/solana/token_security/{mint}"

def short(v, d=2):
    if v is None: return "-"
    try:
        v = float(v)
    except Exception:
        return str(v)
    for u in ["","K","M","B","T"]:
        if abs(v) < 1000:
            return f"{v:.{d}f}{u}"
        v /= 1000
    return f"{v:.{d}f}P"

async def fetch(url, method="GET", json=None, headers=None, timeout=12):
    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.request(method, url, json=json, headers=headers)
        r.raise_for_status()
        return r.json()

def best_pair(pairs):
    if not pairs: return None
    return max(pairs, key=lambda p: (p.get("liquidity",{}).get("usd") or 0))

async def risk_rugcheck(mint:str) -> Optional[Dict[str, Any]]:
    if not RUGCHECK_API_KEY:
        return None
    hdr = {"Authorization": f"Bearer {RUGCHECK_API_KEY}"}
    body = {"tokens":[mint]}
    try:
        js = await fetch(RUGCHECK_SUMMARY, method="POST", json=body, headers=hdr)
        it = js[0] if isinstance(js, list) and js else None
        if not it:
            return None
        return {
            "source":"RugCheck",
            "riskLevel": it.get("riskLevel"),
            "trustScore": (it.get("trustScore") or {}).get("value"),
            "flags": [f.get("name") for f in (it.get("alerts") or []) if isinstance(f, dict)],
        }
    except Exception:
        return None

async def risk_goplus(mint:str) -> Optional[Dict[str, Any]]:
    try:
        js = await fetch(GOPLUS_SOL_URL.format(mint=mint))
        data = (js.get("result") or {}).get(mint) or {}
        flags = []
        for k,label in [
            ("is_honeypot","honeypot"), ("freeze_authority","freeze"),
            ("is_mintable","mintable"), ("is_proxy","proxy")
        ]:
            v = data.get(k)
            if str(v).lower() in ("1","true"):
                flags.append(label)
        return {
            "source":"GoPlus",
            "riskLevel": None,
            "trustScore": None,
            "flags": flags,
            "buy_tax": data.get("buy_tax"), "sell_tax": data.get("sell_tax")
        }
    except Exception:
        return None

async def analyze_solana_mint(mint:str) -> str:
    # DexScreener
    dx = await fetch(DEX_TOKEN_URL.format(mint=mint))
    pairs = dx.get("pairs") or []
    pair = best_pair(pairs)
    if not pair:
        return (f"🧠 <b>Lúmia – Análise Solana</b>\n"
                f"🔗 <b>Mint:</b> <code>{mint}</code>\n"
                f"⚠️ Sem pares no DexScreener no momento.")
    name = pair.get("baseToken",{}).get("name") or "-"
    sym  = pair.get("baseToken",{}).get("symbol") or "-"
    price = pair.get("priceUsd")
    liq   = (pair.get("liquidity") or {}).get("usd")
    fdv   = pair.get("fdv")
    tx5   = (pair.get("txns") or {}).get("m5",{})
    vol5  = (pair.get("volume") or {}).get("m5")
    url   = pair.get("url")

    # Segurança (RugCheck preferencial; fallback GoPlus)
    sec = await risk_rugcheck(mint) or await risk_goplus(mint)
    flags = "Sem flags críticas" if not sec or not sec.get("flags") else " | ".join(f"⚠ {f}" for f in sec["flags"])
    trust = f" | Trust: {sec['trustScore']}" if sec and sec.get("trustScore") is not None else ""
    src   = f" ({sec['source']})" if sec else ""

    msg = [
        "🧠 <b>Lúmia – Análise Solana</b>",
        f"🔗 <b>Mint:</b> <code>{mint}</code>",
        f"💠 <b>Token:</b> {name} ({sym})",
        f"💵 <b>Preço:</b> ${price or '-'} | 💧 <b>Liquidez:</b> ${short(liq)} | 🧮 <b>FDV:</b> ${short(fdv)}",
        f"⏱️ <b>5m:</b> {tx5.get('buys',0)} buys / {tx5.get('sells',0)} sells | Vol: ${short(vol5)}",
        f"🧪 <b>Segurança{src}:</b> {flags}{trust}",
        f"🔗 <a href='{url}'>DexScreener</a>",
        "⚠️ <i>Conteúdo educacional. Não é recomendação.</i>",
    ]
    return "\n".join(msg)

def extract_mint(text:str):
    m = PUMP_RX.search(text) or SOL_MINT_RX.search(text)
    return m.group(1) if (m and m.lastindex) else (m.group("mint") if m else None)

# --- Handlers ---
async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    t = update.message.text
    mint = extract_mint(t)
    if not mint:
        return
    await update.message.reply_html("⏳ Analisando mint na Solana…")
    try:
        report = await analyze_solana_mint(mint)
        await update.message.reply_html(report, disable_web_page_preview=True)
    except Exception as e:
        await update.message.reply_text(f"Erro na análise: {e}")

async def scan_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    args = context.args or []
    if not args:
        await update.message.reply_text("Uso: /scan <MINT>\nEx.: /scan So11111111111111111111111111111111111111112")
        return
    mint = args[0].strip()
    await update.message.reply_html("⏳ Analisando mint na Solana…")
    try:
        report = await analyze_solana_mint(mint)
        await update.message.reply_html(report, disable_web_page_preview=True)
    except Exception as e:
        await update.message.reply_text(f"Erro na análise: {e}")

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "Eu sou a <b>Lúmia • Solana Radar</b>.\n"
        "• Ouça o grupo/canal e analiso mensagens que contém um <i>mint</i> (Solana).\n"
        "• Também posso analisar manualmente: <code>/scan &lt;MINT&gt;</code>\n"
        "Ex.: <code>/scan So11111111111111111111111111111111111111112</code>"
    )
    await update.message.reply_html(text, disable_web_page_preview=True)

async def risk_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "<b>Score/flags de risco</b>\n"
        "• Flags do RugCheck/GoPlus quando disponíveis (honeypot, mint, proxy, freeze...)\n"
        "• Observações de liquidez/volume servem como contexto (não pontuação financeira)\n"
        "⚠️ Lançamentos têm alto risco."
    )
    await update.message.reply_html(text)

async def about_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "<b>Lúmia • Solana Radar</b>\n"
        "Análise automática de tokens novos na Solana.\n"
        "Parte do projeto apoia terapias para crianças autistas. 💙\n"
        "⚠️ Conteúdo educacional. Não é recomendação financeira."
    )
    await update.message.reply_html(text)

def build_app():
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    # Mensagens com texto (sem comando)
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), on_message))
    # Comandos
    app.add_handler(CommandHandler("scan", scan_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("risk", risk_cmd))
    app.add_handler(CommandHandler("about", about_cmd))
    return app

def main():
    app = build_app()
    # run_polling bloqueia e mantém 24/7
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
