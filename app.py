import streamlit as st
import requests
import time
import os
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

# ================== CONFIG ==================
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
REFRESH_SECONDS = 7
# ============================================

st.set_page_config(
    page_title="BTC 15m Dual Terminal",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ---------- Session State ----------
if "logs" not in st.session_state:
    st.session_state.logs = []
if "last_alert" not in st.session_state:
    st.session_state.last_alert = {}
if "positions" not in st.session_state:
    st.session_state.positions = []   # foundation for better tracking

def add_log(msg: str):
    ts = datetime.now().strftime("%H:%M:%S")
    entry = f"[{ts}] {msg}"
    st.session_state.logs.insert(0, entry)
    st.session_state.logs = st.session_state.logs[:60]

def send_telegram(message: str):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        requests.post(url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": message,
            "parse_mode": "HTML"
        }, timeout=8)
    except Exception as e:
        add_log(f"Telegram error: {e}")

def time_remaining(close_time_str):
    if not close_time_str:
        return "—"
    try:
        if isinstance(close_time_str, (int, float)):
            close = datetime.fromtimestamp(close_time_str, tz=timezone.utc)
        else:
            close = datetime.fromisoformat(str(close_time_str).replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        total = int((close - now).total_seconds())
        if total <= 0:
            return "CLOSED"
        return f"{total // 60}m {total % 60}s"
    except:
        return "—"

# ---------- KALSHI ----------
def get_kalshi():
    try:
        url = "https://api.elections.kalshi.com/trade-api/v2/markets"
        params = {"series_ticker": "KXBTC15M", "status": "open", "limit": 5}
        r = requests.get(url, params=params, timeout=10)
        markets = r.json().get("markets", [])
        if not markets:
            return None
        market = sorted(markets, key=lambda x: x.get("close_time", ""))[0]

        def to_prob(val):
            if val is None:
                return None
            v = float(val)
            return v / 100 if v > 1 else v

        return {
            "venue": "Kalshi",
            "ticker": market.get("ticker"),
            "title": market.get("title", "BTC 15m Up/Down"),
            "yes": to_prob(market.get("yes_ask") or market.get("yes_bid")),
            "no": to_prob(market.get("no_ask") or market.get("no_bid")),
            "close_time": market.get("close_time"),
            "volume": market.get("volume"),
        }
    except Exception as e:
        add_log(f"Kalshi: {e}")
        return None

# ---------- POLYMARKET ----------
def get_polymarket():
    try:
        url = "https://gamma-api.polymarket.com/markets"
        params = {"closed": "false", "limit": 80, "order": "endDate", "ascending": "true"}
        r = requests.get(url, params=params, timeout=12)
        markets = r.json()
        now = datetime.now(timezone.utc)

        for m in markets:
            q = (m.get("question") or "").lower()
            if ("bitcoin" in q or "btc" in q) and ("15" in q or "15-minute" in q or "15 min" in q):
                end_str = m.get("endDate") or m.get("end_date_iso")
                if not end_str:
                    continue
                try:
                    end = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
                    if end > now:
                        yes = no = None
                        prices = m.get("outcomePrices")
                        if prices:
                            if isinstance(prices, str):
                                import json
                                prices = json.loads(prices)
                            if len(prices) >= 2:
                                yes = float(prices[0])
                                no = float(prices[1])
                        return {
                            "venue": "Polymarket",
                            "ticker": m.get("slug") or m.get("id"),
                            "title": m.get("question"),
                            "yes": yes,
                            "no": no,
                            "close_time": end_str,
                        }
                except:
                    continue
        return None
    except Exception as e:
        add_log(f"Polymarket: {e}")
        return None

def maybe_alert(data):
    if not data or data.get("yes") is None:
        return
    key = f"{data['venue']}_{data.get('ticker')}"
    yes = data["yes"]
    if yes >= 0.82 and st.session_state.last_alert.get(key) != "high_yes":
        send_telegram(f"🔥 <b>{data['venue']}</b>\nYes ≥ {yes:.2f}\n{data.get('title','')[:80]}")
        st.session_state.last_alert[key] = "high_yes"
        add_log(f"Alert: {data['venue']} Yes high ({yes:.2f})")
    elif yes <= 0.18 and st.session_state.last_alert.get(key) != "low_yes":
        send_telegram(f"🔥 <b>{data['venue']}</b>\nYes ≤ {yes:.2f} (No strong)\n{data.get('title','')[:80]}")
        st.session_state.last_alert[key] = "low_yes"
        add_log(f"Alert: {data['venue']} Yes low ({yes:.2f})")

# ================== UI ==================
st.title("⚡ BTC 15-Minute Dual Terminal")
st.caption("Kalshi (Coinbase) + Polymarket • Real-time • Telegram • iPhone ready")

# Sidebar
with st.sidebar:
    st.header("Controls")
    auto_refresh = st.toggle("Auto Refresh", value=True)
    st.markdown("---")
    st.subheader("Telegram")
    if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
        st.success("Connected ✓")
    else:
        st.warning("Add secrets for Telegram")
    if st.button("Send Test Alert"):
        send_telegram("✅ Test from BTC 15m Terminal")
        st.toast("Sent")

    st.markdown("---")
    st.subheader("Position Tracking (Foundation)")
    st.caption("Ready for live positions later")
    if st.session_state.positions:
        for p in st.session_state.positions:
            st.write(p)
    else:
        st.info("No open positions yet")

# Fetch data
with st.spinner("Loading live markets..."):
    kalshi = get_kalshi()
    poly = get_polymarket()

# Cards
c1, c2 = st.columns(2)

with c1:
    st.subheader("🔵 Kalshi / Coinbase")
    if kalshi:
        r1, r2, r3 = st.columns(3)
        r1.metric("Yes (Up)", f"{kalshi['yes']:.2f}" if kalshi['yes'] is not None else "—")
        r2.metric("No (Down)", f"{kalshi['no']:.2f}" if kalshi['no'] is not None else "—")
        r3.metric("Time Left", time_remaining(kalshi.get("close_time")))
        st.caption(f"`{kalshi.get('ticker')}`")
        st.write(kalshi.get("title", ""))
        maybe_alert(kalshi)
    else:
        st.warning("No open Kalshi 15m window right now")

with c2:
    st.subheader("🟣 Polymarket")
    if poly:
        r1, r2, r3 = st.columns(3)
        r1.metric("Yes (Up)", f"{poly['yes']:.2f}" if poly['yes'] is not None else "—")
        r2.metric("No (Down)", f"{poly['no']:.2f}" if poly['no'] is not None else "—")
        r3.metric("Time Left", time_remaining(poly.get("close_time")))
        st.caption(f"`{poly.get('ticker')}`")
        st.write((poly.get("title") or "")[:130])
        maybe_alert(poly)
    else:
        st.warning("No active Polymarket 15m BTC market found")

st.divider()
st.subheader("Live Logs")
for log in st.session_state.logs[:12]:
    st.text(log)

# Auto refresh
if auto_refresh:
    time.sleep(REFRESH_SECONDS)
    st.rerun()
