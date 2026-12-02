import os
import json
import requests
import yfinance as yf
from datetime import datetime, timezone

# ==========================================
# 1. UPGRADEABLE CONFIGURATION
# ==========================================
CONFIG = {
    "ntfy_topic": os.getenv("NTFY_TOPIC", ""),
    "dashboard_url": "https://mahdi121424-ai.github.io/econ-news-agent/",
    "feed_url": "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "currencies": ["USD", "EUR", "GBP"],
    "markets": [
        {
            "name": "Gold (XAU/USD)",
            "yf_ticker": "GC=F",
            "tv_symbol": "OANDA:XAUUSD",
            "run_pct_threshold": 0.8,   # Alert if price moves +/- 0.8% today
            "alert_above": None,        # Optional exact price level, e.g. 2750.0
            "alert_below": None,
        },
        {
            "name": "EUR/USD",
            "yf_ticker": "EURUSD=X",
            "tv_symbol": "FX:EURUSD",
            "run_pct_threshold": 0.5,
            "alert_above": None,
            "alert_below": None,
        },
        {
            "name": "Bitcoin (BTC)",
            "yf_ticker": "BTC-USD",
            "tv_symbol": "BINANCE:BTCUSDT",
            "run_pct_threshold": 2.5,
            "alert_above": None,
            "alert_below": None,
        },
        {
            "name": "S&P 500",
            "yf_ticker": "^GSPC",
            "tv_symbol": "SP:SPX",
            "run_pct_threshold": 1.0,
            "alert_above": None,
            "alert_below": None,
        },
    ],
}

# ==========================================
# 2. iOS PUSH NOTIFICATION MODULE (ntfy)
# ==========================================
def send_ios_alert(title, message, tv_symbol=None, priority="default", tags="chart_with_upwards_trend"):
    if not CONFIG["ntfy_topic"]:
        raise ValueError("NTFY_TOPIC secret is missing.")

    # Keep HTTP headers ASCII-safe; put emojis/symbols in the UTF-8 message body
    headers = {
        "Title": title,
        "Priority": priority,
        "Tags": tags,
    }

    if tv_symbol:
        chart_url = f"https://www.tradingview.com/chart/?symbol={tv_symbol}"
        app_url = f"{CONFIG['dashboard_url']}?symbol={tv_symbol}"
        headers["Click"] = chart_url
        headers["Actions"] = (
            f"view, TradingView Chart, {chart_url}; "
            f"view, Market Pulse App, {app_url}"
        )

    requests.post(
        f"https://ntfy.sh/{CONFIG['ntfy_topic']}",
        data=message.encode("utf-8"),
        headers=headers,
        timeout=15,
    )

# ==========================================
# 3. MULTI-MARKET PRICE-RUN DETECTOR
# ==========================================
def check_markets():
    market_snapshots = []

    for m in CONFIG["markets"]:
        try:
            hist = yf.Ticker(m["yf_ticker"]).history(period="5d", interval="15m")
            if hist.empty:
                continue

            latest_day = hist.index[-1].date()
            day_bars = hist[hist.index.date == latest_day]
            open_price = float(day_bars["Open"].iloc[0])
            current_price = float(day_bars["Close"].iloc[-1])
            pct_change = ((current_price - open_price) / open_price) * 100

            alert_reason = None
            ui_badge = None

            if abs(pct_change) >= m["run_pct_threshold"]:
                direction = "UP" if pct_change > 0 else "DOWN"
                arrow = "▲" if pct_change > 0 else "▼"
                alert_reason = f"Price Run {direction} ({pct_change:+.2f}%)"
                ui_badge = f"Price Run {arrow} {pct_change:+.2f}%"
            elif m["alert_above"] and current_price >= m["alert_above"]:
                alert_reason = f"Breakout ABOVE {m['alert_above']}"
                ui_badge = alert_reason
            elif m["alert_below"] and current_price <= m["alert_below"]:
                alert_reason = f"Breakdown BELOW {m['alert_below']}"
                ui_badge = alert_reason

            decimals = 4 if current_price < 10 else 2
            snapshot = {
                "name": m["name"],
                "tv_symbol": m["tv_symbol"],
                "price": round(current_price, decimals),
                "pct_change": round(pct_change, 2),
                "alert": ui_badge,
            }
            market_snapshots.append(snapshot)

            if alert_reason:
                send_ios_alert(
                    title=f"{m['name']} - {alert_reason}",
                    message=(
                        f"Current Price: {snapshot['price']} ({pct_change:+.2f}% today)\n"
                        f"Tap notification to jump straight to the live chart."
                    ),
                    tv_symbol=m["tv_symbol"],
                    priority="high",
                    tags="rocket" if pct_change > 0 else "rotating_light",
                )
        except Exception as e:
            print(f"Error checking {m['name']}: {e}")

    return market_snapshots

# ==========================================
# 4. ECONOMIC NEWS MODULE (HIGH & LOW IMPACT)
# ==========================================
def fetch_economic_news():
    headers = {"User-Agent": "MarketPulseAgent/2.0"}
    events = requests.get(CONFIG["feed_url"], headers=headers, timeout=15).json()
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    high_impact, low_impact = [], []
    for ev in events:
        if ev.get("date", "")[:10] != today_str:
            continue
        if CONFIG["currencies"] and ev.get("country") not in CONFIG["currencies"]:
            continue

        item = {
            "currency": ev.get("country", ""),
            "title": ev.get("title", ""),
            "time": ev.get("date", "")[11:16] + " UTC",
            "forecast": ev.get("forecast") or "-",
            "previous": ev.get("previous") or "-",
        }
        if ev.get("impact") == "High":
            high_impact.append(item)
        elif ev.get("impact") == "Low":
            low_impact.append(item)

    return high_impact, low_impact

# ==========================================
# 5. MAIN EXECUTION
# ==========================================
def run_agent():
    markets = check_markets()
    high_news, low_news = fetch_economic_news()

    # Send daily morning economic briefing between 07:30 and 08:30 UTC
    now_utc = datetime.now(timezone.utc)
    if now_utc.hour in (7, 8) and now_utc.minute < 35 and (high_news or low_news):
        high_lines = "\n".join(f"• [{x['currency']}] {x['title']} ({x['time']})" for x in high_news) or "• None today"
        low_lines = "\n".join(f"• [{x['currency']}] {x['title']} ({x['time']})" for x in low_news) or "• None today"
        send_ios_alert(
            title=f"Economic News ({len(high_news)} High / {len(low_news)} Low)",
            message=f"🔴 HIGH IMPACT:\n{high_lines}\n\n🔵 LOW IMPACT:\n{low_lines}",
            tv_symbol="OANDA:XAUUSD",
            priority="high" if high_news else "default",
            tags="newspaper",
        )

    output = {
        "updated_at": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
        "markets": markets,
        "high_impact": high_news,
        "low_impact": low_news,
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Saved data.json | {len(markets)} markets | {len(high_news)} High / {len(low_news)} Low events.")

if __name__ == "__main__":
    run_agent()
