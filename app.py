"""
NIFTY Live Market + Paper Analytics Terminal
READ-ONLY Angel One market data. No real order placement.
Greeks/IV are accepted only from Angel One Option Greeks API; missing values stay NaN.
"""

import os
import json
import time
import threading
from datetime import datetime, date
from pathlib import Path

import pandas as pd
import streamlit as st

try:
    import pyotp
    from SmartApi import SmartConnect
    from SmartApi.smartWebSocketV2 import SmartWebSocketV2
except Exception:
    pyotp = None
    SmartConnect = None
    SmartWebSocketV2 = None


st.set_page_config(page_title="NIFTY Live Market & Paper Terminal", layout="wide")

st.markdown("""
<style>
.block-container{padding-top:.7rem;padding-left:.8rem;padding-right:.8rem}
.small-note{font-size:12px;color:#64748b}
</style>
""", unsafe_allow_html=True)

OPEN_FILE = Path("paper_open_trades.json")
HIST_FILE = Path("paper_trade_history.csv")
MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
GREEKS_URL = "https://apiconnect.angelone.in/rest/secure/angelbroking/marketData/v1/optionGreek"

# Shared background feed object. The websocket thread only writes to this object,
# never to Streamlit session_state.
@st.cache_resource
def shared_feed():
    return {
        "lock": threading.RLock(),
        "ltp": {},
        "volume": {},
        "oi": {},
        "last_tick": {},
        "ws": None,
        "thread": None,
        "subscribed": set(),
        "connected": False,
        "error": "",
    }

FEED = shared_feed()


def init_state():
    defaults = {
        "angel": None, "jwt": "", "feed_token": "", "login_error": "",
        "master": pd.DataFrame(), "paper_trades": {}, "paper_history": [],
        "greeks_cache": {}, "greeks_last_call": 0.0,
        "selected_expiry": "", "paper_cash": 100000.0,
        "last_refresh": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


init_state()


def load_paper_state():
    if st.session_state.get("_paper_loaded"):
        return
    st.session_state["_paper_loaded"] = True
    try:
        if OPEN_FILE.exists():
            raw = json.loads(OPEN_FILE.read_text(encoding="utf-8"))
            st.session_state.paper_trades = raw.get("trades", {})
            st.session_state.paper_cash = float(raw.get("paper_cash", 100000))
        if HIST_FILE.exists():
            st.session_state.paper_history = pd.read_csv(HIST_FILE).to_dict("records")
    except Exception as exc:
        st.warning(f"আগের পেপার ট্রেডের ফাইল পড়া যায়নি: {exc}")


def save_paper_state():
    try:
        OPEN_FILE.write_text(
            json.dumps({
                "trades": st.session_state.paper_trades,
                "paper_cash": st.session_state.paper_cash,
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        pd.DataFrame(st.session_state.paper_history).to_csv(HIST_FILE, index=False)
    except Exception as exc:
        st.error(f"পেপার হিস্ট্রি সংরক্ষণ করা যায়নি: {exc}")


load_paper_state()


def login_angel(api_key, client_code, pin, totp_secret):
    if not all([api_key, client_code, pin, totp_secret]):
        return None, "Angel One-এর চারটি লগইন তথ্য পূরণ করুন।"
    if SmartConnect is None or pyotp is None:
        return None, "প্যাকেজ ইনস্টল নেই: smartapi-python এবং pyotp ইনস্টল করুন।"
    try:
        obj = SmartConnect(api_key=api_key.strip())
        otp = pyotp.TOTP(totp_secret.strip()).now()
        result = obj.generateSession(client_code.strip(), pin.strip(), otp)
        if result and result.get("status"):
            data = result.get("data") or {}
            st.session_state.jwt = data.get("jwtToken", "")
            st.session_state.feed_token = data.get("feedToken", "")
            st.session_state.angel = obj
            st.session_state.login_error = ""
            return obj, ""
        return None, (result or {}).get("message", "Angel One login ব্যর্থ।")
    except Exception as exc:
        return None, str(exc)


@st.cache_data(ttl=3600, show_spinner=False)
def download_nfo_master():
    import requests
    response = requests.get(MASTER_URL, timeout=25)
    response.raise_for_status()
    master = pd.DataFrame(response.json())
    required = {"exch_seg", "name", "instrumenttype", "expiry", "strike", "symbol", "token"}
    if not required.issubset(master.columns):
        raise ValueError("Angel instrument master-এর প্রয়োজনীয় কলাম পাওয়া যায়নি।")
    nifty = master[
        (master["exch_seg"] == "NFO")
        & (master["name"] == "NIFTY")
        & (master["instrumenttype"] == "OPTIDX")
    ].copy()
    if "lotsize" in nifty.columns:
        nifty["lotsize"] = pd.to_numeric(nifty["lotsize"], errors="coerce")
    nifty["strike_num"] = pd.to_numeric(nifty["strike"], errors="coerce") / 100
    nifty["expiry_date"] = pd.to_datetime(nifty["expiry"], format="%d%b%Y", errors="coerce").dt.date
    return nifty.dropna(subset=["expiry_date", "strike_num"])


def get_master():
    if st.session_state.master.empty:
        try:
            st.session_state.master = download_nfo_master()
        except Exception as exc:
            st.error(f"Instrument master লোড হয়নি: {exc}")
            return pd.DataFrame()
    return st.session_state.master


def start_websocket(api_key, client_code):
    if SmartWebSocketV2 is None:
        return "smartapi-python প্যাকেজ পাওয়া যায়নি।"
    if not (st.session_state.jwt and st.session_state.feed_token):
        return "প্রথমে Angel One-এ লগইন করুন।"
    with FEED["lock"]:
        if FEED["ws"] is not None and FEED["connected"]:
            return ""
        try:
            ws = SmartWebSocketV2(
                st.session_state.jwt,
                api_key.strip(),
                client_code.strip(),
                st.session_state.feed_token,
            )

            def on_data(wsapp, message):
                try:
                    token = str(message.get("token", ""))
                    if not token:
                        return
                    with FEED["lock"]:
                        if "last_traded_price" in message:
                            FEED["ltp"][token] = float(message["last_traded_price"]) / 100.0
                        if "volume_trade_for_the_day" in message:
                            FEED["volume"][token] = int(message["volume_trade_for_the_day"])
                        if "open_interest" in message:
                            FEED["oi"][token] = int(message["open_interest"])
                        FEED["last_tick"][token] = time.time()
                except Exception:
                    pass

            def on_open(wsapp):
                with FEED["lock"]:
                    FEED["connected"] = True
                    FEED["error"] = ""
                try:
                    ws.subscribe(
                        "nifty-readonly",
                        3,
                        [{"exchangeType": 1, "tokens": ["99926000", "99926017"]}],
                    )
                except Exception as exc:
                    with FEED["lock"]:
                        FEED["error"] = str(exc)

            def on_error(wsapp, error):
                with FEED["lock"]:
                    FEED["error"] = str(error)
                    FEED["connected"] = False

            def on_close(wsapp):
                with FEED["lock"]:
                    FEED["connected"] = False

            ws.on_data = on_data
            ws.on_open = on_open
            ws.on_error = on_error
            ws.on_close = on_close
            FEED["ws"] = ws
            thread = threading.Thread(target=ws.connect, daemon=True)
            FEED["thread"] = thread
            thread.start()
            return ""
        except Exception as exc:
            FEED["error"] = str(exc)
            return str(exc)


def subscribe_option_tokens(tokens):
    tokens = sorted(set(str(x) for x in tokens if str(x)))
    with FEED["lock"]:
        new_tokens = [t for t in tokens if t not in FEED["subscribed"]]
        ws = FEED["ws"]
        connected = FEED["connected"]
        if not new_tokens or ws is None or not connected:
            return
        # Keep below the documented per-session subscription quota.
        new_tokens = new_tokens[:900 - len(FEED["subscribed"])]
        if not new_tokens:
            return
        try:
            ws.subscribe(
                "nifty-options",
                3,
                [{"exchangeType": 2, "tokens": new_tokens}],
            )
            FEED["subscribed"].update(new_tokens)
        except Exception as exc:
            FEED["error"] = str(exc)


def option_greeks_api(angel, expiry_raw):
    """
    Angel One Option Greeks API. This API is rate-limited to one request/second.
    The function deliberately returns an empty frame on failure; it never
    estimates Greeks or IV from LTP.
    """
    try:
        # SDK versions differ: use the SDK method if present, otherwise register
        # the documented route for SmartConnect's internal request helper.
        if hasattr(angel, "getOptionGreeks"):
            result = angel.getOptionGreeks("NIFTY", expiry_raw)
        elif hasattr(angel, "_postRequest"):
            routes = getattr(angel, "_routes", None)
            if isinstance(routes, dict):
                routes["api.market.optiongreeks"] = GREEKS_URL.replace(
                    "https://apiconnect.angelone.in", ""
                )
            result = angel._postRequest(
                "api.market.optiongreeks",
                {"name": "NIFTY", "expirydate": expiry_raw},
            )
        else:
            return pd.DataFrame(), "SDK-এর এই সংস্করণে Greeks API method নেই।"

        if not result or not result.get("status") or not isinstance(result.get("data"), list):
            return pd.DataFrame(), (result or {}).get("message", "Greeks API-তে ডেটা নেই।")

        raw = pd.DataFrame(result["data"])
        if raw.empty:
            return pd.DataFrame(), "Greeks API খালি ডেটা দিয়েছে।"

        rename = {
            "strikePrice": "strike_num",
            "optionType": "option_type",
            "delta": "delta",
            "gamma": "gamma",
            "theta": "theta",
            "vega": "vega",
            "impliedVolatility": "iv",
            "tradeVolume": "greeks_volume",
        }
        raw = raw.rename(columns=rename)
        for col in ["strike_num", "delta", "gamma", "theta", "vega", "iv"]:
            if col in raw:
                raw[col] = pd.to_numeric(raw[col], errors="coerce")
        raw["strike_num"] = raw["strike_num"] / 1.0
        return raw, ""
    except Exception as exc:
        return pd.DataFrame(), str(exc)


def get_greeks_cached(angel, expiry_raw, refresh_seconds):
    now = time.time()
    cache_key = expiry_raw
    cached = st.session_state.greeks_cache.get(cache_key)
    last_call = st.session_state.greeks_last_call
    if cached and (now - cached["time"] < refresh_seconds):
        return cached["data"], cached["error"]

    # Angel documents one Option Greeks request per second per client.
    wait = 1.05 - (now - last_call)
    if wait > 0:
        time.sleep(wait)
    data, error = option_greeks_api(angel, expiry_raw)
    st.session_state.greeks_last_call = time.time()
    st.session_state.greeks_cache[cache_key] = {
        "time": time.time(), "data": data, "error": error
    }
    return data, error


def make_option_chain(master, expiry_date, spot, angel, greeks_refresh):
    day = master[master["expiry_date"] == expiry_date].copy()
    if day.empty:
        return pd.DataFrame(), "এই expiry-র contract master-এ নেই।"

    # Select nearby strikes; retain a manageable subscription count.
    day["distance"] = (day["strike_num"] - spot).abs()
    strikes = sorted(day["strike_num"].dropna().unique(), key=lambda x: abs(x - spot))[:25]
    day = day[day["strike_num"].isin(strikes)]
    tokens = day["token"].astype(str).tolist()
    subscribe_option_tokens(tokens)

    expiry_raw = day["expiry"].iloc[0]
    greek_df, greek_error = get_greeks_cached(angel, expiry_raw, greeks_refresh)

    with FEED["lock"]:
        ltp_map = dict(FEED["ltp"])
        vol_map = dict(FEED["volume"])
        oi_map = dict(FEED["oi"])
        tick_map = dict(FEED["last_tick"])

    rows = []
    for strike in sorted(day["strike_num"].unique()):
        row = {"Strike": float(strike)}
        for opt in ("CE", "PE"):
            leg = day[
                (day["strike_num"] == strike)
                & day["symbol"].astype(str).str.endswith(opt)
            ]
            if leg.empty:
                row.update({
                    f"{opt}_Token": None, f"{opt}_LTP": None,
                    f"{opt}_Volume": None, f"{opt}_OI": None,
                    f"{opt}_Delta": None, f"{opt}_Gamma": None,
                    f"{opt}_Theta": None, f"{opt}_Vega": None, f"{opt}_IV": None,
                    f"{opt}_TickTime": None,
                })
                continue
            contract = leg.iloc[0]
            token = str(contract["token"])
            g = pd.DataFrame()
            if not greek_df.empty:
                g = greek_df[
                    (greek_df.get("option_type") == opt)
                    & (pd.to_numeric(greek_df.get("strike_num"), errors="coerce") == float(strike))
                ]
            g = g.iloc[0] if not g.empty else None
            row.update({
                f"{opt}_Token": token,
                f"{opt}_LTP": ltp_map.get(token),
                f"{opt}_Volume": vol_map.get(token),
                f"{opt}_OI": oi_map.get(token),
                f"{opt}_Delta": g.get("delta") if g is not None else None,
                f"{opt}_Gamma": g.get("gamma") if g is not None else None,
                f"{opt}_Theta": g.get("theta") if g is not None else None,
                f"{opt}_Vega": g.get("vega") if g is not None else None,
                f"{opt}_IV": g.get("iv") if g is not None else None,
                f"{opt}_TickTime": datetime.fromtimestamp(tick_map[token]).strftime("%H:%M:%S")
                if token in tick_map else None,
            })
        rows.append(row)

    return pd.DataFrame(rows), greek_error


def paper_open(chain, expiry_text, option_type, strike, side, lots, lot_size):
    row = chain[chain["Strike"] == float(strike)]
    if row.empty:
        st.error("নির্বাচিত Strike পাওয়া যায়নি।")
        return
    ltp = row.iloc[0].get(f"{option_type}_LTP")
    if ltp is None or pd.isna(ltp) or float(ltp) <= 0:
        st.error("লাইভ LTP নেই; পেপার এন্ট্রি করা হয়নি।")
        return
    qty = int(lots) * int(lot_size)
    trade_id = f"PAPER-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}"
    st.session_state.paper_trades[trade_id] = {
        "id": trade_id, "expiry": expiry_text, "type": option_type,
        "strike": float(strike), "side": side, "lots": int(lots),
        "lot_size": int(lot_size), "qty": qty, "entry": float(ltp),
        "opened": datetime.now().isoformat(timespec="seconds"),
    }
    save_paper_state()
    st.success(f"ভার্চুয়াল পেপার ট্রেড খোলা হয়েছে: {trade_id}")


def main():
    st.title("NIFTY Live Market & Paper Analytics Terminal")
    st.warning(
        "এটি শুধু লাইভ ডেটা দেখা ও ভার্চুয়াল পেপার অনুশীলনের জন্য। "
        "কোনো বাস্তব BUY/SELL অর্ডার পাঠানোর কোড নেই।"
    )

    with st.sidebar:
        st.header("Angel One — Read-only Market Data")
        api_key = st.text_input("API Key", value=st.secrets.get("A_KEY", ""), type="password")
        client_code = st.text_input("Client Code", value=st.secrets.get("A_CID", ""))
        pin = st.text_input("PIN", value=st.secrets.get("A_PIN", ""), type="password")
        totp_secret = st.text_input("TOTP Secret", value=st.secrets.get("A_TOTP", ""), type="password")
        if st.button("Angel One-এ লগইন", use_container_width=True):
            obj, err = login_angel(api_key, client_code, pin, totp_secret)
            if err:
                st.session_state.login_error = err
            else:
                st.success("Angel One লগইন সফল।")
        if st.session_state.login_error:
            st.error(st.session_state.login_error)

        st.divider()
        st.subheader("ডেটা আপডেট")
        auto_refresh = st.toggle("১ সেকেন্ডে স্ক্রিন রিফ্রেশ", value=True)
        greek_refresh = st.number_input(
            "Greeks API cache (সেকেন্ড)", min_value=2, max_value=60, value=5, step=1,
            help="Angel Greeks API প্রতি সেকেন্ডে সর্বোচ্চ একটি অনুরোধ গ্রহণ করে।"
        )

    if not st.session_state.angel:
        st.info("বাম পাশ থেকে Angel One লগইন করুন। API key/PIN/TOTP কাউকে শেয়ার করবেন না।")
        return

    ws_error = start_websocket(api_key, client_code)
    if ws_error:
        st.error(f"WebSocket: {ws_error}")

    master = get_master()
    if master.empty:
        return

    expiry_dates = sorted([x for x in master["expiry_date"].dropna().unique() if x >= date.today()])
    if not expiry_dates:
        st.error("Instrument master-এ ভবিষ্যতের NIFTY expiry পাওয়া যায়নি।")
        return

    with st.sidebar:
        selected_expiry = st.selectbox(
            "Option Chain Expiry",
            expiry_dates,
            format_func=lambda x: x.strftime("%d %b %Y"),
        )
        st.caption("ডেটা উৎস: Angel One SmartAPI")

    with FEED["lock"]:
        spot = FEED["ltp"].get("99926000")
        vix = FEED["ltp"].get("99926017")
        connected = FEED["connected"]
        feed_error = FEED["error"]
        spot_time = FEED["last_tick"].get("99926000")

    status_col, spot_col, vix_col, time_col = st.columns(4)
    status_col.metric("WebSocket", "CONNECTED" if connected else "CONNECTING")
    spot_col.metric("NIFTY Spot", f"{spot:,.2f}" if spot else "N/A")
    vix_col.metric("India VIX", f"{vix:,.2f}" if vix else "N/A")
    time_col.metric(
        "শেষ Spot Tick",
        datetime.fromtimestamp(spot_time).strftime("%H:%M:%S") if spot_time else "N/A"
    )
    if feed_error:
        st.caption(f"Feed message: {feed_error}")

    if not spot:
        st.info("NIFTY Spot-এর প্রথম WebSocket tick-এর অপেক্ষায়। বাজার বন্ধ থাকলে নতুন tick নাও আসতে পারে।")
        if auto_refresh:
            time.sleep(1)
            st.rerun()
        return

    chain, greek_error = make_option_chain(
        master, selected_expiry, float(spot), st.session_state.angel, int(greek_refresh)
    )
    if chain.empty:
        st.error("Option Chain তৈরি করা যায়নি।")
        return

    st.subheader(f"লাইভ Option Chain — {selected_expiry:%d %b %Y}")
    st.caption(
        "LTP/Volume/OI WebSocket থেকে; Greeks/IV Angel One Option Greeks API থেকে। "
        "যে মান পাওয়া যায়নি তা N/A—কোনো মডেল-ভিত্তিক অনুমান নয়।"
    )
    if greek_error:
        st.warning(f"Greeks/IV API বার্তা: {greek_error}")

    display_cols = [
        "CE_Gamma", "CE_Vega", "CE_Theta", "CE_Delta", "CE_IV",
        "CE_Volume", "CE_OI", "CE_LTP", "Strike",
        "PE_LTP", "PE_OI", "PE_Volume", "PE_IV",
        "PE_Delta", "PE_Theta", "PE_Vega", "PE_Gamma",
    ]
    view = chain[display_cols].copy()
    st.dataframe(view, use_container_width=True, hide_index=True)

    st.subheader("ভার্চুয়াল Paper Trade")
    with st.form("paper_entry_form"):
        c1, c2, c3, c4, c5 = st.columns(5)
        option_type = c1.selectbox("Option", ["CE", "PE"])
        side = c2.selectbox("দিক", ["BUY", "SELL"])
        strike = c3.selectbox("Strike", sorted(chain["Strike"].dropna().astype(float).unique()))
        lots = c4.number_input("Lots", min_value=1, max_value=20, value=1, step=1)
        lot_default = 0
        lot_values = master.loc[master["expiry_date"] == selected_expiry, "lotsize"].dropna()
        if not lot_values.empty:
            lot_default = int(lot_values.iloc[0])
        lot_size = c5.number_input(
            "Lot Size (Master থেকে)", min_value=1, max_value=10000,
            value=max(1, lot_default), step=1
        )
        submit = st.form_submit_button("শুধু Paper Trade খুলুন")
        if submit:
            st.info("Paper Trade form submitted.")
            
         
            
