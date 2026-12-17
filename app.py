import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import math, pyotp, os, json, requests, time
from datetime import datetime
from dhanhq import dhanhq
from SmartApi import SmartConnect

st.set_page_config(page_title="NIFTY 100% Real-Exchange Terminal", layout="wide")
st.markdown("""<style>
.block-container{padding-top:0.5rem;padding-left:0.4rem;padding-right:0.4rem;}
div[data-stale="true"],[data-stale="true"] *{opacity:1 !important;transition:none !important;}
.white-oc table{background-color:#FFFFFF !important;color:#111111 !important;font-size:10px !important;width:100% !important;border-collapse:collapse !important;}
.white-oc th{background-color:#F1F5F9 !important;color:#0F172A !important;padding:3px 2px !important;border:1px solid #CBD5E1 !important;text-align:center !important;}
.white-oc td{padding:2px 2px !important;border:1px solid #E2E8F0 !important;text-align:center !important;font-weight:600 !important;}
</style>""", unsafe_allow_html=True)

OPEN_FILE = "sagar_open_trades.json"
HIST_FILE = "sagar_order_history.csv"
LOT = 65

def save_all_state():
    try:
        ser_trades = {}
        for k, v in st.session_state.trades.items():
            item = dict(v)
            item["df"] = v["df"].to_dict("records")
            ser_trades[k] = item
        with open(OPEN_FILE, "w") as f:
            json.dump({"trades": ser_trades, "scalp": st.session_state.scalp_orders, "seq": st.session_state.ord_seq}, f)
        if st.session_state.history_log:
            pd.DataFrame(st.session_state.history_log).to_csv(HIST_FILE, index=False)
    except Exception:
        pass

def load_all_state():
    if "state_loaded" not in st.session_state:
        st.session_state.state_loaded = True
        if os.path.exists(OPEN_FILE):
            try:
                with open(OPEN_FILE, "r") as f:
                    d = json.load(f)
                st.session_state.ord_seq = d.get("seq", 0)
                st.session_state.scalp_orders = d.get("scalp", [])
                for k, v in d.get("trades", {}).items():
                    v["df"] = pd.DataFrame(v["df"])
                    st.session_state.trades[k] = v
            except Exception:
                pass
        if os.path.exists(HIST_FILE):
            try:
                st.session_state.history_log = pd.read_csv(HIST_FILE).to_dict("records")
            except Exception:
                pass

for k, v in [
    ("trades", {}), ("scalp_orders", []), ("history_log", []),
    ("ord_seq", 0), ("lvl_fills", {}), ("news", False),
    ("hist", []), ("opt_ticks", {}), ("sel_chart_strike", None),
    ("sel_chart_opt", "CE"), ("angel_obj", None), ("angel_err", "")
]:
    if k not in st.session_state:
        st.session_state[k] = v
load_all_state()
     st.sidebar.header("📡 Angel One & Dhan লাইভ API")
a_key = st.sidebar.text_input("Angel API Key:", value=st.secrets.get("A_KEY", ""), type="password")
a_cid = st.sidebar.text_input("Angel Client Code:", value=st.secrets.get("A_CID", ""))
a_pin = st.sidebar.text_input("Angel 4-Digit PIN:", value=st.secrets.get("A_PIN", ""), type="password")
a_totp = st.sidebar.text_input("Angel TOTP Secret:", value=st.secrets.get("A_TOTP", ""), type="password")
cid = st.sidebar.text_input("Dhan Client ID:", value=st.secrets.get("D_CID", ""), type="password")
tok = st.sidebar.text_input("Dhan Access Token:", value=st.secrets.get("D_TOK", ""), type="password")

st.sidebar.header("⚙️ ট্রেডিং ও এক্সিট কন্ট্রোল")
mode = st.sidebar.radio("মোড:", ["🟢 Paper Demo (100% Real Price)", "🔴 Dhan LIVE Trade"])
live_stream = st.sidebar.toggle("📡 Real Market Tick (4s)", True)
spot_tol = st.sidebar.number_input("50/100 লেভেল দূরত্ব (pts):", 1.0, 45.0, 10.0, 1.0)
max_lvl_fills = st.sidebar.number_input("ওই স্পট লেভেলে কয়বার অর্ডার:", 1, 10, 1, 1)
max_open_tot = st.sidebar.number_input("সর্বোচ্চ খোলা অর্ডার:", 1, 50, 10, 1)
mult = st.sidebar.number_input("গুণিতক (1=Base, 10=10x):", 1, 25, 1, 1)
avail_ratio_cap = st.sidebar.number_input("লিকুইডিটি রেশিও ক্যাপ:", 1, 25, 10, 1)
sl_on = st.sidebar.toggle("Hard Stop-Loss চালু", True)
max_sl = st.sidebar.number_input("Max Stop-Loss প্রতি ট্রেড (₹):", 500, 50000, 3500, 500, disabled=not sl_on)
unlim_tgt = st.sidebar.number_input("12-Lot / 6-Lot Profit Target (₹):", 1000, 200000, 10000, 1000)
exit_peak_on = st.sidebar.toggle("Peak + Guard Auto-Exit", True)
buf_on = st.sidebar.toggle("Auto LTP Buffer", True)
b_buf = st.sidebar.number_input("Buy Buffer (+):", 0.0, 15.0, 0.50, 0.05, disabled=not buf_on)
s_buf = st.sidebar.number_input("Sell Buffer (-):", 0.0, 15.0, 0.50, 0.05, disabled=not buf_on)
sc_sl = st.sidebar.number_input("Scalp SL (₹1.00):", 0.5, 25.0, 1.0, 0.5)
sc_c2c = st.sidebar.number_input("Cost-to-Cost (+₹):", 0.25, 10.0, 0.5, 0.25)
sc_lock = st.sidebar.number_input("Profit Lock (+₹3.00):", 1.0, 50.0, 3.0, 0.5)
sc_close = st.sidebar.number_input("Auto-Close (+₹5.00):", 2.0, 100.0, 5.0, 0.5)

st.title("🏛️ NIFTY 100% Real-Exchange Option Chain & Strategy Terminal")
c_t1, c_t2, c_t3, c_t4 = st.columns([1.4, 1.0, 1.0, 1.0])
with c_t1:
    st.session_state.news = st.checkbox("🚨 আজ বড় নিউজ / ইভেন্ট আছে")
    wk_mode = st.radio("সপ্তাহ:", ["৩য় সপ্তাহ (22 Dec ➔ 29 Dec)", "শেষ সপ্তাহ (29 Dec ➔ 05 Jan)"], horizontal=True)
is_last_wk = ("শেষ সপ্তাহ" in wk_mode)
with c_t2:
    exp_cur = st.selectbox("📅 Current Sell:", ["29 Dec 2026", "22 Dec 2026"], index=(0 if is_last_wk else 1))
with c_t3:
    exp_nxt = st.selectbox("📅 Next Wk Buy:", ["05 Jan 2027", "29 Dec 2026"], index=(0 if is_last_wk else 1))
with c_t4:
    exp_mon = st.selectbox("📅 Monthly:", ["29 Dec 2026", "28 Jan 2027"], index=(1 if is_last_wk else 0))

def get_angel():
    if not (a_key and a_cid and a_pin and a_totp):
        return None
    if st.session_state.angel_obj is not None:
        return st.session_state.angel_obj
    try:
        obj = SmartConnect(api_key=a_key)
        otp = pyotp.TOTP(a_totp.strip()).now()
        res = obj.generateSession(a_cid.strip(), a_pin.strip(), otp)
        if res.get("status"):
            st.session_state.angel_obj = obj
            st.session_state.angel_err = ""
            return obj
        st.session_state.angel_err = res.get("message", "Login Failed")
    except Exception as e:
        st.session_state.angel_err = str(e)
    return None

@st.cache_data(ttl=86400)
def load_angel_nfo():
    cache_csv = "angel_nifty_nfo.csv"
    if os.path.exists(cache_csv):
        try:
            return pd.read_csv(cache_csv)
        except Exception:
            pass
    try:
        u = "https://margincalculator." + "angelbroking.com" + "/OpenAPI_File/files/OpenAPIScripMaster.json"
        r = requests.get(u, timeout=8).json()
        df_m = pd.DataFrame(r)
        sub_m = df_m[(df_m["exch_seg"] == "NFO") & (df_m["name"] == "NIFTY") & (df_m["instrumenttype"] == "OPTIDX")]
        if not sub_m.empty:
            sub_m.to_csv(cache_csv, index=False)
        return sub_m
    except Exception:
        return pd.DataFrame()
def calc_greeks_from_real_ltp(F, K, T, ltp, opt):
    if ltp <= 0.5 or T <= 0 or F <= 0:
        return (0.5 if opt == "CE" else -0.5), 0.0, -5.0, 0.0, 15.0
    iv = 15.0
    for _ in range(12):
        v, sqT, disc = iv / 100.0, math.sqrt(T), math.exp(-0.065 * T)
        d1 = (math.log(F / K) + 0.5 * v * v * T) / (v * sqT)
        d2 = d1 - v * sqT
        nd1 = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0)))
        nd2 = 0.5 * (1.0 + math.erf(d2 / math.sqrt(2.0)))
        pdf = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
        theo = disc * (F * nd1 - K * nd2) if opt == "CE" else disc * (K * (1.0 - nd2) - F * (1.0 - nd1))
        vega = F * disc * pdf * sqT
        if vega < 0.01:
            break
        iv = max(5.0, min(60.0, iv - (theo - ltp) / (vega / 100.0)))
    v, sqT, disc = iv / 100.0, math.sqrt(T), math.exp(-0.065 * T)
    d1 = (math.log(F / K) + 0.5 * v * v * T) / (v * sqT)
    nd1 = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0)))
    pdf = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    d = disc * nd1 if opt == "CE" else disc * (nd1 - 1.0)
    gam = (disc * pdf) / (F * v * sqT)
    tht = (-(F * disc * pdf * v) / (2.0 * sqT)) / 365.0
    veg = (F * disc * pdf * sqT) / 100.0
    return round(d, 3), round(gam, 4), round(tht, 1), round(veg, 1), round(iv, 2)

@st.cache_data(ttl=3)
def fetch_real_oc_snapshot(exp_name, a_k, a_c, a_p, a_t, d_c, d_t):
    spot, vix, src = 0.0, 0.0, "FEED_OFFLINE"
    ang = get_angel()
    if ang is not None:
        try:
            q = ang.getMarketData("FULL", {"NSE": ["99926000", "99926017"]})
            for item in q.get("data", {}).get("fetched", []):
                if str(item.get("symbolToken")) == "99926000":
                    spot = float(item["ltp"])
                elif str(item.get("symbolToken")) == "99926017":
                    vix = round(float(item["ltp"]), 2)
        except Exception:
            pass

    if spot <= 0 and d_c and d_t:
        try:
            dh = dhanhq(d_c, d_t)
            ohlc_d = dh.ohlc_data(securities={"IDX_I": [13]}).get("data", {}).get("IDX_I", {}).get("13", {})
            spot = float(ohlc_d.get("last_price", 0))
        except Exception:
            pass

    if spot <= 0:
        return 0.0, 0.0, pd.DataFrame(), "FEED_OFFLINE"

    atm = round(spot / 50.0) * 50
    strikes = list(range(atm - 550, atm + 600, 50))
    live_oc = {}

    if d_c and d_t:
        try:
            dh = dhanhq(d_c, d_t)
            exps = dh.expiry_list(under_security_id=13, under_exchange_segment="IDX_I").get("data", [])
            t_exp = next((e for e in exps if exp_name.split()[0] in e), exps[0] if exps else "")
            oc_d = dh.option_chain(under_security_id=13, under_exchange_segment="IDX_I", expiry=t_exp).get("data", {}).get("oc", {})
            for k_s, v_o in oc_d.items():
                sp_k = int(float(k_s))
                for ot_k in ["ce", "pe"]:
                    dl = v_o.get(ot_k, {})
                    if float(dl.get("last_price", 0)) > 0:
                        live_oc[(sp_k, ot_k.upper())] = {"ltp": float(dl["last_price"]), "vol": int(dl.get("volume", 0)), "oi": int(dl.get("oi", 0))}
            if live_oc:
                src = "Dhan 100% Real NSE Live"
        except Exception:
            pass

    if not live_oc and ang is not None:
        try:
            mdf = load_angel_nfo()
            if not mdf.empty:
                d_str, m_str = exp_name.split()[0], exp_name.split()[1].upper()
                sub = mdf[mdf["expiry"].astype(str).str.upper().str.contains(d_str) & mdf["expiry"].astype(str).str.upper().str.contains(m_str)]
                t_map = {}
                for sp in strikes:
                    for ot_k in ["CE", "PE"]:
                        mr = sub[(sub["strike"].astype(float) == float(sp * 100)) & (sub["symbol"].astype(str).str.endswith(ot_k))]
                        if not mr.empty:
                            t_map[str(mr.iloc[0]["token"])] = (sp, ot_k)
                if t_map:
                    nq = ang.getMarketData("FULL", {"NFO": list(t_map.keys())[:50]})
                    for it in nq.get("data", {}).get("fetched", []):
                        tk = str(it.get("symbolToken"))
                        if tk in t_map and float(it.get("ltp", 0)) > 0:
                            live_oc[t_map[tk]] = {"ltp": float(it["ltp"]), "vol": int(it.get("tradeVolume", 0)), "oi": int(it.get("opnInterest", 0))}
                    if live_oc:
                        src = "Angel One 100% Real NSE Live"
        except Exception:
            pass

    if not live_oc:
        return spot, vix, pd.DataFrame(), "NO_REAL_OC_FEED"

    T, rows = 6.0 / 365.0, []
    for sp in strikes:
        c_d, p_d = live_oc.get((sp, "CE"), {}), live_oc.get((sp, "PE"), {})
        cl, pl = float(c_d.get("ltp", 0.0)), float(p_d.get("ltp", 0.0))
        cd, cg, ct, cv, civ = calc_greeks_from_real_ltp(spot, sp, T, cl, "CE")
        pd_v, pg, pt, pv, piv = calc_greeks_from_real_ltp(spot, sp, T, pl, "PE")
        rows.append({
            "strike": sp, "ce_g": cg, "ce_v": cv, "ce_t": ct, "ce_d": cd, "ce_iv": civ, "ce_ltp": cl, "ce_vol": c_d.get("vol", 0), "ce_oi": c_d.get("oi", 0),
            "pe_d": pd_v, "pe_t": pt, "pe_v": pv, "pe_g": pg, "pe_iv": piv, "pe_ltp": pl, "pe_vol": p_d.get("vol", 0), "pe_oi": p_d.get("oi", 0)
        })
    return spot, vix, pd.DataFrame(rows), src

            def pick_real_delta_strike(df_exp, lvl, opt):
    best_k, best_diff = (lvl - 100 if opt == "CE" else lvl + 100), 99.0
    col_d = "ce_d" if opt == "CE" else "pe_d"
    col_ltp = "ce_ltp" if opt == "CE" else "pe_ltp"
    for _, r in df_exp.iterrows():
        if float(r[col_ltp]) > 0:
            d_abs = abs(float(r[col_d]))
            if 0.58 <= d_abs <= 0.65 and abs(d_abs - 0.615) < best_diff:
                best_k, best_diff = int(r["strike"]), abs(d_abs - 0.615)
    return best_k

def enrich_leg_preview(df, pk_pts, gd_pts, is_unlimited):
    cr_list, pk_list, gd_list = [], [], []
    eff_m = min(int(mult), int(avail_ratio_cap))
    mv_pk = 150.0 if is_unlimited else abs(pk_pts)
    mv_gd = abs(gd_pts)
    for _, r in df.iterrows():
        sgn = -1 if r["Side"] == "BUY" else 1
        cr_val = round(sgn * r["Order_Price"] * r["Lots"] * LOT, 0)
        d_abs = abs(float(r["Delta"]))
        pk_est = round((-sgn) * d_abs * mv_pk * r["Lots"] * LOT * 0.55, 0)
        gd_est = round((-sgn) * d_abs * mv_gd * r["Lots"] * LOT * 0.35, 0)
        cr_list.append(cr_val)
        pk_list.append(pk_est)
        gd_list.append(gd_est)
    df["Credit/Debit (₹)"] = cr_list
    df["Peak_Leg_P&L (₹)"] = pk_list
    df["Guard_Leg_P&L (₹)"] = gd_list
    tot_cr = round(sum(cr_list), 0)
    tot_pk = round(unlim_tgt if is_unlimited else max(sum(pk_list), 50.0 * LOT * eff_m), 0)
    tot_gd = round(-abs(max_sl) if sl_on else sum(gd_list), 0)
    return df, tot_cr, tot_pk, tot_gd

def make_real_pack(sys_id, title, spot, vix, base_specs, pk_pts, gd_pts, is_unlimited, oc_full):
    eff_m = min(int(mult), int(avail_ratio_cap))
    rows, missing = [], False
    for name, ex, ot, st_k, sd, base_l in base_specs:
        sgn = 1 if sd == "BUY" else -1
        rec = oc_full.get((ex, int(st_k), ot))
        if not rec or rec["ltp"] <= 0:
            missing = True
            ltp, d, g, t, v, ivx = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
        else:
            ltp, d, g, t, v, ivx = rec["ltp"], rec["d"], rec["g"], rec["t"], rec["v"], rec["iv"]
        op = round(ltp + b_buf, 2) if (buf_on and sd == "BUY") else (max(0.5, round(ltp - s_buf, 2)) if buf_on else ltp)
        rows.append({
            "Leg": name, "Expiry": ex, "Type": ot, "Strike": int(st_k), "Side": sd,
            "Base_Lots": int(base_l), "Lots": int(base_l * eff_m), "IV": ivx,
            "Delta": round(d * sgn, 3), "Gamma": round(g * sgn, 4),
            "Theta": round(t * sgn, 1), "Vega": round(v * sgn, 1),
            "LTP": ltp, "Order_Price": op
        })
    df = pd.DataFrame(rows)
    df, net_cr_rs, est_pk_rs, est_gd_rs = enrich_leg_preview(df, pk_pts, gd_pts, is_unlimited)
    net_d = round((df["Delta"] * df["Lots"]).sum(), 3)
    net_t = round((df["Theta"] * df["Lots"]).sum(), 1)
    alerts = []
    if missing:
        alerts.append("Real Option LTP Missing")
    if abs(net_d) > 0.08:
        alerts.append(f"Net Delta ({net_d}) != 0")
    if vix > 19.0:
        alerts.append(f"VIX ({vix}) > 19.0")
    if st.session_state.news:
        alerts.append("News Alert চালু")
    return {
        "sys": sys_id, "title": title, "df": df, "eff_m": eff_m, "req_m": int(mult),
        "entry_sp": spot, "up_pk": spot + pk_pts, "dn_pk": spot - pk_pts,
        "up_guard": spot + gd_pts, "dn_guard": spot - gd_pts,
        "is_unlimited": is_unlimited, "net_d": net_d, "net_t": net_t,
        "net_cr_rs": net_cr_rs, "est_pk_rs": est_pk_rs, "est_gd_rs": est_gd_rs, "alerts": alerts
    }

def build_all_systems(spot, vix, df_cur, df_nxt, df_mon):
    atm, lvl100 = round(spot / 50) * 50, round(spot / 100) * 100
    eff_m = min(int(mult), int(avail_ratio_cap))
    oc_full = {}
    for ex_n, df_x in [(exp_cur, df_cur), (exp_nxt, df_nxt), (exp_mon, df_mon)]:
        for _, r in df_x.iterrows():
            sp_i = int(r["strike"])
            oc_full[(ex_n, sp_i, "CE")] = {"ltp": float(r["ce_ltp"]), "d": float(r["ce_d"]), "g": float(r["ce_g"]), "t": float(r["ce_t"]), "v": float(r["ce_v"]), "iv": float(r["ce_iv"])}
            oc_full[(ex_n, sp_i, "PE")] = {"ltp": float(r["pe_ltp"]), "d": float(r["pe_d"]), "g": float(r["pe_g"]), "t": float(r["pe_t"]), "v": float(r["pe_v"]), "iv": float(r["pe_iv"])}

    systems = {}
    for idx_n, side in [("1", "BULLISH"), ("2", "BEARISH")]:
        s1, s2, s3 = (atm - 50, atm + 50, atm + 250) if side == "BULLISH" else (atm + 50, atm - 50, atm - 250)
        ot, px = ("CE", "ce") if side == "BULLISH" else ("PE", "pe")
        r1 = df_cur[df_cur["strike"] == s1].iloc[0]
        r2 = df_cur[df_cur["strike"] == s2].iloc[0]
        r3 = df_cur[df_cur["strike"] == s3].iloc[0]
        df = pd.DataFrame([
            {"Leg": f"1.ITM {ot} Buy", "Expiry": exp_cur, "Type": ot, "Strike": int(s1), "Side": "BUY", "Base_Lots": 1, "Lots": 1*eff_m, "Delta": r1[f"{px}_d"], "Gamma": r1[f"{px}_g"], "Theta": r1[f"{px}_t"], "Vega": r1[f"{px}_v"], "IV": r1[f"{px}_iv"], "LTP": r1[f"{px}_ltp"]},
            {"Leg": f"2.Peak {ot} Sell", "Expiry": exp_cur, "Type": ot, "Strike": int(s2), "Side": "SELL", "Base_Lots": 3, "Lots": 3*eff_m, "Delta": -r2[f"{px}_d"], "Gamma": -r2[f"{px}_g"], "Theta": -r2[f"{px}_t"], "Vega": -r2[f"{px}_v"], "IV": r2[f"{px}_iv"], "LTP": r2[f"{px}_ltp"]},
            {"Leg": f"3.OTM {ot} Buy", "Expiry": exp_cur, "Type": ot, "Strike": int(s3), "Side": "BUY", "Base_Lots": 2, "Lots": 2*eff_m, "Delta": r3[f"{px}_d"], "Gamma": r3[f"{px}_g"], "Theta": r3[f"{px}_t"], "Vega": r3[f"{px}_v"], "IV": r3[f"{px}_iv"], "LTP": r3[f"{px}_ltp"]},
        ])
        df["Order_Price"] = df.apply(lambda r: round(r["LTP"] + b_buf, 2) if (buf_on and r["Side"] == "BUY") else (max(0.05, round(r["LTP"] - s_buf, 2)) if buf_on else r["LTP"]), axis=1)
        net_d, net_t = round((df["Delta"] * df["Lots"]).sum(), 3), round((df["Theta"] * df["Lots"]).sum(), 2)
        nc_pts = ((df[df["Side"] == "SELL"]["Order_Price"] * df[df["Side"] == "SELL"]["Lots"]).sum() - (df[df["Side"] == "BUY"]["Order_Price"] * df[df["Side"] == "BUY"]["Lots"]).sum()) / eff_m
        hp_pts = nc_pts + 100.0
        be = (s2 + hp_pts) if side == "BULLISH" else (s2 - hp_pts)
        guard = (be - 12.0) if side == "BULLISH" else (be + 12.0)
        df, net_cr_rs, est_pk_rs, est_gd_rs = enrich_leg_preview(df, 50.0, abs(guard - spot), False)
        est_pk_rs = round(hp_pts * LOT * eff_m, 0)
        al = []
        if nc_pts < 25.0:
            al.append(f"Credit ({nc_pts:.1f}p) < 25p")
        if vix > 19.0:
            al.append("VIX > 19.0")
        if st.session_state.news:
            al.append("News Alert")
        systems[f"{idx_n}. Butterfly {side}"] = {"sys": f"BF-{side}", "title": f"🦋 {idx_n}. 1:3:2 Butterfly {side} (50pt Peak: {int(s2)} | Guard: {int(guard)})", "df": df, "eff_m": eff_m, "req_m": int(mult), "entry_sp": spot, "peak_sp": s2, "guard_sp": guard, "is_unlimited": False, "net_d": net_d, "net_t": net_t, "net_cr_rs": net_cr_rs, "est_pk_rs": est_pk_rs, "est_gd_rs": est_gd_rs, "alerts": al}

    ce_b12, pe_b12 = pick_real_delta_strike(df_nxt, lvl100, "CE"), pick_real_delta_strike(df_nxt, lvl100, "PE")
    systems["3. 12-Lot Zero-Delta"] = make_real_pack("12LOT-ZD", "⚖️ 3. 12-Lot Zero-Delta (Unlimited Profit)", spot, vix, [
        ("CE Buy 3L (Next Wk)", exp_nxt, "CE", ce_b12, "BUY", 3), ("CE Buy 1L (Monthly)", exp_mon, "CE", ce_b12, "BUY", 1),
        ("CE Sell 1L (Curr Wk)", exp_cur, "CE", lvl100+100, "SELL", 1), ("CE Sell 1L (Monthly)", exp_mon, "CE", lvl100+150, "SELL", 1),
        ("PE Buy 3L (Next Wk)", exp_nxt, "PE", pe_b12, "BUY", 3), ("PE Buy 1L (Monthly)", exp_mon, "PE", pe_b12, "BUY", 1),
        ("PE Sell 1L (Curr Wk)", exp_cur, "PE", lvl100-100, "SELL", 1), ("PE Sell 1L (Monthly)", exp_mon, "PE", lvl100-150, "SELL", 1),
    ], 999.0, 235.0, True, oc_full)

    ce_bm, pe_bm = pick_real_delta_strike(df_mon, lvl100, "CE"), pick_real_delta_strike(df_mon, lvl100, "PE")
    systems["4. 6-Lot Monthly-Curr"] = make_real_pack("6LOT-MC", "💎 4. 6-Lot Monthly-Curr (Unlimited Profit)", spot, vix, [
        ("CE Buy 2L (Monthly)", exp_mon, "CE", ce_bm, "BUY", 2), ("PE Buy 2L (Monthly)", exp_mon, "PE", pe_bm, "BUY", 2),
        ("CE Sell 1L (Curr Wk)", exp_cur, "CE", lvl100+50, "SELL", 1), ("PE Sell 1L (Curr Wk)", exp_cur, "PE", lvl100-50, "SELL", 1),
    ], 999.0, 215.0, True, oc_full)

    ce_bc, pe_bc = pick_real_delta_strike(df_cur, lvl100, "CE"), pick_real_delta_strike(df_cur, lvl100, "PE")
    systems["5. 6-Lot Curr-Monthly"] = make_real_pack("6LOT-CM", "💠 5. 6-Lot Curr-Monthly (Unlimited Profit)", spot, vix, [
        ("CE Buy 2L (Curr Wk)", exp_cur, "CE", ce_bc, "BUY", 2), ("PE Buy 2L (Curr Wk)", exp_cur, "PE", pe_bc, "BUY", 2),
        ("CE Sell 1L (Monthly)", exp_mon, "CE", lvl100+150, "SELL", 1), ("PE Sell 1L (Monthly)", exp_mon, "PE", lvl100-150, "SELL", 1),
    ], 999.0, 205.0, True, oc_full)

    systems["6. Calendar Strangle"] = make_real_pack("CAL-STR", "📅 6. Calendar Strangle (Main Peak ±100 | Guard ±190)", spot, vix, [
        ("CE Buy 1L (Next Wk)", exp_nxt, "CE", lvl100+100, "BUY", 1), ("PE Buy 1L (Next Wk)", exp_nxt, "PE", lvl100-100, "BUY", 1),
        ("CE Sell 1L (Curr Wk)", exp_cur, "CE", lvl100+100, "SELL", 1), ("PE Sell 1L (Curr Wk)", exp_cur, "PE", lvl100-100, "SELL", 1),
    ], 100.0, 190.0, False, oc_full)

    systems["7. Diagonal Backspread"] = make_real_pack("DIAG-BS", "⚡ 7. Diagonal Backspread (Main Peak ±150 | Guard ±225)", spot, vix, [
        ("CE Buy 1L (Next ATM)", exp_nxt, "CE", lvl100, "BUY", 1), ("PE Buy 1L (Next ATM)", exp_nxt, "PE", lvl100, "BUY", 1),
        ("CE Sell 1L (Curr 150)", exp_cur, "CE", lvl100+150, "SELL", 1), ("PE Sell 1L (Curr 150)", exp_cur, "PE", lvl100-150, "SELL", 1),
    ], 150.0, 225.0, False, oc_full)

    systems["8. 6-Lot Condor Trap"] = make_real_pack("6LOT-COND", "🦅 8. 6-Lot Condor Trap (Main Peak ±150 | Guard ±230)", spot, vix, [
        ("CE Buy 1L (ITM)", exp_cur, "CE", lvl100-100, "BUY", 1), ("PE Buy 1L (ITM)", exp_cur, "PE", lvl100+100, "BUY", 1),
        ("CE Sell 2L (OTM)", exp_cur, "CE", lvl100+150, "SELL", 2), ("PE Sell 2L (OTM)", exp_cur, "PE", lvl100-150, "SELL", 2),
    ], 150.0, 230.0, False, oc_full)
    return systems, oc_full


def deploy_system(pkg, tag=""):
    if len(st.session_state.trades) >= max_open_tot:
        return
    eff_m = min(int(pkg["req_m"]), int(avail_ratio_cap))
    if eff_m < 1:
        return
    df_c = pkg["df"].copy()
    df_c["Lots"] = df_c["Base_Lots"] * eff_m
    df_c["Entry_LTP"] = df_c["Order_Price"]
    st.session_state.ord_seq += 1
    oid = f"#{st.session_state.ord_seq} | {pkg['sys']}{tag} [{eff_m}x]"
    st.session_state.trades[oid] = {
        "sys": pkg["sys"], "df": df_c, "eff_m": eff_m, "entry_sp": pkg["entry_sp"],
        "peak_sp": pkg.get("peak_sp", 0), "guard_sp": pkg.get("guard_sp", 0),
        "up_pk": pkg.get("up_pk", pkg["entry_sp"]+100), "dn_pk": pkg.get("dn_pk", pkg["entry_sp"]-100),
        "up_guard": pkg.get("up_guard", pkg["entry_sp"]+205), "dn_guard": pkg.get("dn_guard", pkg["entry_sp"]-205),
        "is_unlimited": pkg.get("is_unlimited", False), "net_cr_rs": pkg.get("net_cr_rs", 0.0),
        "est_pk_rs": pkg.get("est_pk_rs", 0.0), "est_gd_rs": pkg.get("est_gd_rs", 0.0),
        "open_time": datetime.now().strftime("%H:%M:%S")
    }
    save_all_state()

def close_system(oid, spot_now, final_pnl, reason):
    tr = st.session_state.trades.pop(oid, None)
    if tr is not None:
        st.session_state.history_log.insert(0, {
            "Order_ID": oid, "System": tr["sys"], "Open_Time": tr["open_time"],
            "Close_Time": datetime.now().strftime("%H:%M:%S"), "Entry_Spot": round(tr["entry_sp"], 2),
            "Exit_Spot": round(spot_now, 2), "Move": f"{spot_now - tr['entry_sp']:+.1f}p",
            "Net_Credit (₹)": tr.get("net_cr_rs", 0.0), "Exit_Reason": reason, "Net_P&L (₹)": round(final_pnl, 2)
        })
        save_all_state()

def place_scalp(strike, otype, ltp, lots_n, side_dir="BUY", tag=""):
    st.session_state.ord_seq += 1
    st.session_state.scalp_orders.append({
        "id": f"#{st.session_state.ord_seq} | SCALP {side_dir} {strike} {otype}{tag}", "strike": int(strike), "type": otype,
        "dir": side_dir, "lots": int(lots_n), "entry": float(ltp),
        "sl": round(float(ltp) - sc_sl, 2) if side_dir=="BUY" else round(float(ltp) + sc_sl, 2),
        "target": round(float(ltp) + sc_close, 2) if side_dir=="BUY" else round(float(ltp) - sc_close, 2),
        "lock_stage": 0, "time": datetime.now().strftime("%H:%M:%S")
    })
    save_all_state()

@st.fragment(run_every=(4 if (live_stream and 9 <= datetime.now().hour <= 15) else None))
def render_live_terminal():
    spot, vix, odf_cur, src = fetch_real_oc_snapshot(exp_cur, a_key, a_cid, a_pin, a_totp, cid, tok)
    time.sleep(1.1)
    _, _, odf_nxt, _ = fetch_real_oc_snapshot(exp_nxt, a_key, a_cid, a_pin, a_totp, cid, tok)
    odf_mon = odf_nxt if exp_mon == exp_nxt else fetch_real_oc_snapshot(exp_mon, a_key, a_cid, a_pin, a_totp, cid, tok)[2]

    if spot <= 0 or odf_cur.empty or odf_nxt.empty or odf_mon.empty:
        st.warning(f"⏸️ **Real Exchange Feed Offline ({src})** — এখন মার্কেট বন্ধ (`৯:১৫ AM – ৩:৩০ PM` আসল লাইভ এক্সচেঞ্জ ডেটা চলবে)। কোনো বানানো দাম দেখানো হচ্ছে না।")
        if st.session_state.history_log:
            st.subheader("📜 আপনার সংরক্ষিত Order History")
            st.html(pd.DataFrame(st.session_state.history_log).to_html(index=False))
        return

    atm, lvl100 = round(spot / 50) * 50, round(spot / 100) * 100
    ar = odf_cur[odf_cur["strike"] == atm].iloc[0]
    syn_fut = round(atm + ar["ce_ltp"] - ar["pe_ltp"], 2)
    dist50, dist100 = min(spot % 50, 50 - (spot % 50)), abs(spot - lvl100)
    now_str = datetime.now().strftime("%H:%M:%S")
    st.session_state.hist.append((now_str, spot))
    if st.session_state.sel_chart_strike is None:
        st.session_state.sel_chart_strike = atm

    for idx in range(len(st.session_state.scalp_orders) - 1, -1, -1):
        so = st.session_state.scalp_orders[idx]
        mr = odf_cur[odf_cur["strike"] == so["strike"]]
        lp = (mr.iloc[0]["ce_ltp"] if so["type"] == "CE" else mr.iloc[0]["pe_ltp"]) if len(mr) > 0 else so["entry"]
        gain = (lp - so["entry"]) if so["dir"] == "BUY" else (so["entry"] - lp)
        if so["lock_stage"] < 1 and gain >= sc_c2c:
            so["sl"] = so["entry"]
            so["lock_stage"] = 1
        if so["lock_stage"] < 2 and gain >= sc_lock:
            so["sl"] = round(so["entry"] + (sc_lock if so["dir"]=="BUY" else -sc_lock), 2)
            so["lock_stage"] = 2
        hit_tgt = (lp >= so["target"]) if so["dir"] == "BUY" else (lp <= so["target"])
        hit_sl = (lp <= so["sl"]) if so["dir"] == "BUY" else (lp >= so["sl"])
        if hit_tgt or hit_sl:
            rsn = f"+₹{sc_close} Target Auto-Close 🎯" if hit_tgt else {2: f"+₹{sc_lock} Profit Lock 🔒", 1: "Cost-to-Cost Exit 🛡️", 0: f"SL Hit (-₹{sc_sl}) 🛑"}[so["lock_stage"]]
            qty = so["lots"] * LOT
            net_p = gain * qty - ((so["entry"] + lp) * qty * 0.0011 + 40.0)
            st.session_state.history_log.insert(0, {"Order_ID": so["id"], "System": "SCALPER", "Open_Time": so["time"], "Close_Time": now_str, "Entry_Spot": so["entry"], "Exit_Spot": lp, "Move": f"{gain:+.2f}p", "Net_Credit (₹)": 0.0, "Exit_Reason": rsn, "Net_P&L (₹)": round(net_p, 2)})
            st.session_state.scalp_orders.pop(idx)
            save_all_state()
        m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(f"📈 NIFTY 50 ({src})", f"{spot:,.2f}")
    m2.metric("🔮 Synth Fut", f"{syn_fut:,.2f}", f"{syn_fut-spot:+.2f}")
    m3.metric("📊 India VIX", f"{vix:.2f}")
    m4.metric("🎯 Dist (50/100)", f"{dist50:.1f} / {dist100:.1f}p")
    m5.metric("🔵 ATM / 100-Lvl", f"{atm} / {lvl100}")

    all_sys, oc_full = build_all_systems(spot, vix, odf_cur, odf_nxt, odf_mon)
    tot_open = len(st.session_state.trades) + len(st.session_state.scalp_orders)

    nav_opts = [
        "🧩 Option Chain & Serial Builder",
        "📈 Dhan Pro Chart & Scalper",
        f"📋 Active Orders ({tot_open} Saved Open)",
        f"📜 Order History ({len(st.session_state.history_log)} Saved Closed)"
    ]
    nav_tab = st.radio("Navigation:", nav_opts, horizontal=True, label_visibility="collapsed")

    if nav_tab == nav_opts[0]:
        oc_exp_sel = st.radio("Option Chain Expiry:", [exp_cur, exp_nxt], horizontal=True)
        odf = odf_cur if oc_exp_sel == exp_cur else odf_nxt
        oc_view = pd.DataFrame({
            "C.Gam": odf["ce_g"], "C.Veg": odf["ce_v"], "C.Tht": odf["ce_t"], "C.Del": odf["ce_d"], "C.IV": odf["ce_iv"], "C.Vol": (odf["ce_vol"]//1000).astype(str)+"k", "C.OI": (odf["ce_oi"]//1000).astype(str)+"k", "C.LTP": odf["ce_ltp"],
            "STRIKE": odf["strike"],
            "P.LTP": odf["pe_ltp"], "P.OI": (odf["pe_oi"]//1000).astype(str)+"k", "P.Vol": (odf["pe_vol"]//1000).astype(str)+"k", "P.IV": odf["pe_iv"], "P.Del": odf["pe_d"], "P.Tht": odf["pe_t"], "P.Veg": odf["pe_v"], "P.Gam": odf["pe_g"]
        })
        st.markdown('<div class="white-oc">' + oc_view.style.apply(lambda r: ["background-color:#DBEAFE;color:#1E3A8A;font-weight:bold" if r["STRIKE"]==atm else "" for _ in r], axis=1).hide(axis="index").to_html() + '</div>', unsafe_allow_html=True)

        q1, q2 = st.columns(2)
        st.session_state.sel_chart_strike = q1.selectbox("🎯 চার্ট Strike:", odf["strike"].tolist(), index=odf["strike"].tolist().index(st.session_state.sel_chart_strike) if st.session_state.sel_chart_strike in odf["strike"].tolist() else 0)
        st.session_state.sel_chart_opt = q2.radio("Call / Put:", ["CE", "PE"], horizontal=True)

        st.markdown("#### 🎛️ সিরিয়াল অনুযায়ী সিস্টেম অন/অফ সুইচ")
        sw1, sw2 = st.columns(4), st.columns(4)
        active_sys_list = []
        for idx_s, sk in enumerate(list(all_sys.keys())):
            col_t = sw1[idx_s] if idx_s < 4 else sw2[idx_s - 4]
            if col_t.toggle(sk, value=(idx_s < 2), key=f"sw_{idx_s}"):
                active_sys_list.append(sk)

        for s_key in active_sys_list:
            pkg = all_sys[s_key]
            st.markdown(f"### {pkg['title']}")
            p1, p2, p3 = st.columns(3)
            p1.metric("💰 Net Credit / Debit", f"₹{pkg['net_cr_rs']:,.0f}")
            p2.metric("🎯 Est. Peak Profit", f"₹{pkg['est_pk_rs']:,.0f}")
            p3.metric("🛡️ Est. Guard P&L", f"₹{pkg['est_gd_rs']:,.0f}")

            sc1, sc2, sc3 = st.columns([2, 1, 1])
            with sc1:
                if len(pkg["alerts"]) == 0:
                    st.success(f"✅ READY | Net Delta: `{pkg['net_d']}` | Theta: `{pkg['net_t']:+.1f}`")
                else:
                    st.error(f"❌ BLOCKED: {', '.join(pkg['alerts'])}")
            sys_auto = sc2.toggle(f"🤖 Auto ({pkg['sys']})", False, key=f"auto_{s_key}")
            if sc3.button(f"🚀 ORDER {pkg['sys']}", key=f"man_{s_key}", use_container_width=True):
                deploy_system(pkg, " [MANUAL]")
                st.rerun()
            lvl_key = f"{pkg['sys']}_{lvl100}"
            fills_done = st.session_state.lvl_fills.get(lvl_key, 0)
            dist_chk = dist50 if "BF" in pkg["sys"] else dist100
            if sys_auto and fills_done < int(max_lvl_fills) and dist_chk <= spot_tol and len(pkg["alerts"]) == 0:
                st.session_state.lvl_fills[lvl_key] = fills_done + 1
                deploy_system(pkg, " [AUTO]")
                st.rerun()
            show_cols = ["Leg", "Expiry", "Strike", "Side", "Lots", "Delta", "IV", "LTP", "Order_Price", "Credit/Debit (₹)", "Peak_Leg_P&L (₹)", "Guard_Leg_P&L (₹)"]
            st.html(pkg["df"][show_cols].to_html(index=False))

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(f"📈 NIFTY 50 ({src})", f"{spot:,.2f}")
    m2.metric("🔮 Synth Fut", f"{syn_fut:,.2f}", f"{syn_fut-spot:+.2f}")
    m3.metric("📊 India VIX", f"{vix:.2f}")
    m4.metric("🎯 Dist (50/100)", f"{dist50:.1f} / {dist100:.1f}p")
    m5.metric("🔵 ATM / 100-Lvl", f"{atm} / {lvl100}")

    all_sys, oc_full = build_all_systems(spot, vix, odf_cur, odf_nxt, odf_mon)
    tot_open = len(st.session_state.trades) + len(st.session_state.scalp_orders)

    nav_opts = [
        "🧩 Option Chain & Serial Builder",
        "📈 Dhan Pro Chart & Scalper",
        f"📋 Active Orders ({tot_open} Saved Open)",
        f"📜 Order History ({len(st.session_state.history_log)} Saved Closed)"
    ]
    nav_tab = st.radio("Navigation:", nav_opts, horizontal=True, label_visibility="collapsed")

    if nav_tab == nav_opts[0]:
        oc_exp_sel = st.radio("Option Chain Expiry:", [exp_cur, exp_nxt], horizontal=True)
        odf = odf_cur if oc_exp_sel == exp_cur else odf_nxt
        oc_view = pd.DataFrame({
            "C.Gam": odf["ce_g"], "C.Veg": odf["ce_v"], "C.Tht": odf["ce_t"], "C.Del": odf["ce_d"], "C.IV": odf["ce_iv"], "C.Vol": (odf["ce_vol"]//1000).astype(str)+"k", "C.OI": (odf["ce_oi"]//1000).astype(str)+"k", "C.LTP": odf["ce_ltp"],
            "STRIKE": odf["strike"],
            "P.LTP": odf["pe_ltp"], "P.OI": (odf["pe_oi"]//1000).astype(str)+"k", "P.Vol": (odf["pe_vol"]//1000).astype(str)+"k", "P.IV": odf["pe_iv"], "P.Del": odf["pe_d"], "P.Tht": odf["pe_t"], "P.Veg": odf["pe_v"], "P.Gam": odf["pe_g"]
        })
        st.markdown('<div class="white-oc">' + oc_view.style.apply(lambda r: ["background-color:#DBEAFE;color:#1E3A8A;font-weight:bold" if r["STRIKE"]==atm else "" for _ in r], axis=1).hide(axis="index").to_html() + '</div>', unsafe_allow_html=True)

        q1, q2 = st.columns(2)
        st.session_state.sel_chart_strike = q1.selectbox("🎯 চার্ট Strike:", odf["strike"].tolist(), index=odf["strike"].tolist().index(st.session_state.sel_chart_strike) if st.session_state.sel_chart_strike in odf["strike"].tolist() else 0)
        st.session_state.sel_chart_opt = q2.radio("Call / Put:", ["CE", "PE"], horizontal=True)

        st.markdown("#### 🎛️ সিরিয়াল অনুযায়ী সিস্টেম অন/অফ সুইচ")
        sw1, sw2 = st.columns(4), st.columns(4)
        active_sys_list = []
        for idx_s, sk in enumerate(list(all_sys.keys())):
            col_t = sw1[idx_s] if idx_s < 4 else sw2[idx_s - 4]
            if col_t.toggle(sk, value=(idx_s < 2), key=f"sw_{idx_s}"):
                active_sys_list.append(sk)

        for s_key in active_sys_list:
            pkg = all_sys[s_key]
            st.markdown(f"### {pkg['title']}")
            p1, p2, p3 = st.columns(3)
            p1.metric("💰 Net Credit / Debit", f"₹{pkg['net_cr_rs']:,.0f}")
            p2.metric("🎯 Est. Peak Profit", f"₹{pkg['est_pk_rs']:,.0f}")
            p3.metric("🛡️ Est. Guard P&L", f"₹{pkg['est_gd_rs']:,.0f}")

            sc1, sc2, sc3 = st.columns([2, 1, 1])
            with sc1:
                if len(pkg["alerts"]) == 0:
                    st.success(f"✅ READY | Net Delta: `{pkg['net_d']}` | Theta: `{pkg['net_t']:+.1f}`")
                else:
                    st.error(f"❌ BLOCKED: {', '.join(pkg['alerts'])}")
            sys_auto = sc2.toggle(f"🤖 Auto ({pkg['sys']})", False, key=f"auto_{s_key}")
            if sc3.button(f"🚀 ORDER {pkg['sys']}", key=f"man_{s_key}", use_container_width=True):
                deploy_system(pkg, " [MANUAL]")
                st.rerun()
            lvl_key = f"{pkg['sys']}_{lvl100}"
            fills_done = st.session_state.lvl_fills.get(lvl_key, 0)
            dist_chk = dist50 if "BF" in pkg["sys"] else dist100
            if sys_auto and fills_done < int(max_lvl_fills) and dist_chk <= spot_tol and len(pkg["alerts"]) == 0:
                st.session_state.lvl_fills[lvl_key] = fills_done + 1
                deploy_system(pkg, " [AUTO]")
                st.rerun()
            show_cols = ["Leg", "Expiry", "Strike", "Side", "Lots", "Delta", "IV", "LTP", "Order_Price", "Credit/Debit (₹)", "Peak_Leg_P&L (₹)", "Guard_Leg_P&L (₹)"]
            st.html(pkg["df"][show_cols].to_html(index=False))

        for oid in list(st.session_state.trades.keys()):
            tr = st.session_state.trades[oid]
            pnl, det_rows = 0.0, []
            for _, p in tr["df"].iterrows():
                rec = oc_full.get((p["Expiry"], int(p["Strike"]), p["Type"]))
                cltp = rec["ltp"] if (rec and rec["ltp"] > 0) else p["Entry_LTP"]
                lpnl = (cltp - p["Entry_LTP"]) * p["Lots"] * LOT * (1 if p["Side"]=="BUY" else -1)
                pnl += lpnl
                det_rows.append({"Leg": p["Leg"], "Expiry": p["Expiry"], "Strike": int(p["Strike"]), "Side": p["Side"], "Lots": int(p["Lots"]), "Entry": p["Entry_LTP"], "Live_LTP": cltp, "Credit/Debit (₹)": p.get("Credit/Debit (₹)", 0), "Live_Leg_P&L (₹)": round(lpnl, 2)})
            with st.container(border=True):
                st.subheader(f"📌 {oid} ({tr['open_time']}) | Net Credit: ₹{tr.get('net_cr_rs', 0.0):,.0f} | Live Net P&L: ₹{pnl:,.2f}")
                st.caption(f"🎯 Est. Peak Profit: +₹{tr.get('est_pk_rs', 0.0):,.0f} | 🛡️ Est. Guard P&L: ₹{tr.get('est_gd_rs', 0.0):,.0f} | Move: {spot - tr['entry_sp']:+.1f}p")
                st.html(pd.DataFrame(det_rows).to_html(index=False))
                if exit_peak_on:
                    if "BF" in tr["sys"]:
                        mv_dir = (spot - tr["entry_sp"]) if "BULLISH" in tr["sys"] else (tr["entry_sp"] - spot)
                        if (48.0 <= mv_dir <= 52.0 or abs(spot - tr["peak_sp"]) <= 4.0) or (52.0 < mv_dir <= 60.0):
                            close_system(oid, spot, pnl, "Butterfly 50pt Peak / ±5-10 Exception 🎯")
                            st.rerun()
                        if ("BULLISH" in tr["sys"] and spot >= tr["guard_sp"]) or ("BEARISH" in tr["sys"] and spot <= tr["guard_sp"]):
                            close_system(oid, spot, pnl, "Butterfly Loss Guard 🛡️")
                            st.rerun()
                    elif tr.get("is_unlimited"):
                        if pnl >= unlim_tgt:
                            close_system(oid, spot, pnl, "Unlimited Profit Target Hit 💰")
                            st.rerun()
                        if spot >= tr["up_guard"] or spot <= tr["dn_guard"]:
                            close_system(oid, spot, pnl, "Pre-Loss Guard 🛡️")
                            st.rerun()
                    else:
                        if abs(spot - tr["up_pk"]) <= 10.0 or abs(spot - tr["dn_pk"]) <= 10.0:
                            close_system(oid, spot, pnl, "Main Target Peak Reached 🎯")
                            st.rerun()
                        if spot >= tr["up_guard"] or spot <= tr["dn_guard"]:
                            close_system(oid, spot, pnl, "Pre-Loss Guard 🛡️")
                            st.rerun()
                if sl_on and pnl <= -abs(max_sl):
                    close_system(oid, spot, pnl, "Hard Stop-Loss 🛑")
                    st.rerun()
                if st.button(f"❌ Close {oid} Manually", key=f"cm_{oid}"):
                    close_system(oid, spot, pnl, "Manual Close 👤")
                    st.rerun()

    elif nav_tab == nav_opts[3]:
        if not st.session_state.history_log:
            st.info("📜 এখনো কোনো ক্লোজড অর্ডার নেই।")
        else:
            hdf = pd.DataFrame(st.session_state.history_log)
            h1, h2, h3 = st.columns(3)
            h1.metric("মোট ক্লোজড অর্ডার", f"{len(hdf)} টি")
            h2.metric("সর্বমোট নিট লাভ / লস", f"₹{hdf['Net_P&L (₹)'].sum():,.2f}")
            if h3.button("🗑️ হিস্ট্রি মুছুন"):
                st.session_state.history_log = []
                if os.path.exists(HIST_FILE):
                    os.remove(HIST_FILE)
                st.rerun()
            st.html(hdf.to_html(index=False))

render_live_terminal()
                if sl_on and pnl <= -abs(max_sl):
                    close_system(oid, spot, pnl, "Hard Stop-Loss 🛑")
                    st.rerun()
                if st.button(f"❌ Close {oid} Manually", key=f"cm_{oid}"):
                    close_system(oid, spot, pnl, "Manual Close 👤")
                    st.rerun()

    elif nav_tab == nav_opts[3]:
        if not st.session_state.history_log:
            st.info("📜 এখনো কোনো ক্লোজড অর্ডার নেই।")
        else:
            hdf = pd.DataFrame(st.session_state.history_log)
            h1, h2, h3 = st.columns(3)
            h1.metric("মোট ক্লোজড অর্ডার", f"{len(hdf)} টি")
            h2.metric("সর্বমোট নিট লাভ / লস", f"₹{hdf['Net_P&L (₹)'].sum():,.2f}")
            if h3.button("🗑️ হিস্ট্রি মুছুন"):
                st.session_state.history_log = []
                if os.path.exists(HIST_FILE):
                    os.remove(HIST_FILE)
                st.rerun()
            st.html(hdf.to_html(index=False))

render_live_terminal()
