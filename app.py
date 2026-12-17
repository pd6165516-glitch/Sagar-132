import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import math, pyotp
from datetime import datetime
from dhanhq import dhanhq
from SmartApi import SmartConnect

st.set_page_config(page_title="NIFTY Dhan-Chart & 8-Strategy Master Terminal", layout="wide")
st.markdown("""<style>
.block-container{padding-top:0.5rem;padding-left:0.4rem;padding-right:0.4rem;}
div[data-stale="true"],[data-stale="true"] *{opacity:1 !important;transition:none !important;}
.white-oc table{background-color:#FFFFFF !important;color:#111111 !important;font-size:10px !important;width:100% !important;border-collapse:collapse !important;}
.white-oc th{background-color:#F1F5F9 !important;color:#0F172A !important;padding:3px 2px !important;border:1px solid #CBD5E1 !important;text-align:center !important;}
.white-oc td{padding:2px 2px !important;border:1px solid #E2E8F0 !important;text-align:center !important;font-weight:600 !important;}
</style>""", unsafe_allow_html=True)

st.sidebar.header("📡 Angel One ফ্রি লাইভ ডেটা (₹0)")
a_key = st.sidebar.text_input("Angel API Key:", value=st.secrets.get("A_KEY", ""), type="password")
a_cid = st.sidebar.text_input("Angel Client Code:", value=st.secrets.get("A_CID", ""))
a_pin = st.sidebar.text_input("Angel 4-Digit PIN:", value=st.secrets.get("A_PIN", ""), type="password")
a_totp = st.sidebar.text_input("Angel TOTP Secret:", value=st.secrets.get("A_TOTP", ""), type="password")

st.sidebar.header("⚙️ Sensibull ও অটো-লেভেল কন্ট্রোল")
live_stream = st.sidebar.toggle("📡 Sensibull Live Tick (1s)", True)
spot_tol = st.sidebar.number_input("50/100 লেভেল দূরত্ব (pts):", 1.0, 45.0, 10.0, 1.0)
max_lvl_fills = st.sidebar.number_input("ওই স্পট লেভেলে কয়বার অর্ডার হবে:", 1, 10, 1, 1)
max_open_tot = st.sidebar.number_input("সর্বোচ্চ একসাথে খোলা অর্ডার:", 1, 50, 10, 1)

st.sidebar.subheader("🛑 Hard Stop-Loss ও এক্সিট রুল")
sl_on = st.sidebar.toggle("Hard Stop-Loss চালু (ON/OFF)", True)
max_sl = st.sidebar.number_input("Max Stop-Loss প্রতি ট্রেড (₹):", 500, 50000, 3500, 500, disabled=not sl_on)
exit_peak_on = st.sidebar.toggle("Peak + ব্যতিক্রম + Loss Guard Auto-Exit", True)

st.sidebar.subheader("🔢 রেশিও, Greeks ও LTP Buffer")
mode = st.sidebar.radio("মোড:", ["🟢 Free Paper Trade (₹0)", "🔴 Dhan LIVE Trade"])
cid = st.sidebar.text_input("Dhan Client ID:", value=st.secrets.get("D_CID", ""), type="password")
tok = st.sidebar.text_input("Dhan Access Token:", value=st.secrets.get("D_TOK", ""), type="password")
mult = st.sidebar.number_input("গুণিতক (1=Base, 10=10x Ratio):", 1, 25, 1, 1)
avail_ratio_cap = st.sidebar.number_input("লিকুইডিটি রেশিও ফিল ক্যাপ (যেমন 7/10):", 1, 25, 10, 1)
min_cr = st.sidebar.number_input("সর্বনিম্ন Net Credit (Butterfly):", 10.0, 200.0, 25.0, 5.0)
buy_d_min = st.sidebar.number_input("Buy Delta Min (0.58):", 0.50, 0.70, 0.58, 0.01)
buy_d_max = st.sidebar.number_input("Buy Delta Max (0.65):", 0.58, 0.75, 0.65, 0.01)
max_zero_d = st.sidebar.number_input("Zero-Delta সীমা (±):", 0.01, 0.25, 0.05, 0.01)
max_iv = st.sidebar.number_input("Max Safe IV:", 10.0, 35.0, 19.0, 0.5)
buf_on = st.sidebar.toggle("Auto LTP Buffer (ON/OFF)", True)
b_buf = st.sidebar.number_input("Buy Buffer (+):", 0.0, 15.0, 0.50, 0.05, disabled=not buf_on)
s_buf = st.sidebar.number_input("Sell Buffer (-):", 0.0, 15.0, 0.50, 0.05, disabled=not buf_on)

st.sidebar.subheader("⚡ Scalper (₹1 SL -> ₹3 Lock -> ₹5 Close)")
sc_sl = st.sidebar.number_input("Scalp SL (₹1.00):", 0.5, 25.0, 1.0, 0.5)
sc_c2c = st.sidebar.number_input("Cost-to-Cost (+₹):", 0.25, 10.0, 0.5, 0.25)
sc_lock = st.sidebar.number_input("Profit Lock (+₹3.00):", 1.0, 50.0, 3.0, 0.5)
sc_close = st.sidebar.number_input("Auto-Close (+₹5.00):", 2.0, 100.0, 5.0, 0.5)
LOT = 65
for k, v in [
    ("trades", {}), ("scalp_orders", []), ("candle_lim", None), ("history_log", []),
    ("ord_seq", 0), ("lvl_fills", {}), ("news", False), ("hist", []),
    ("opt_ticks", {}), ("sel_chart_strike", None), ("sel_chart_opt", "CE"),
    ("angel_obj", None), ("angel_err", "")
]:
    if k not in st.session_state:
        st.session_state[k] = v

st.title("🏛️ NIFTY Dhan-Style Live Chart & 8-Strategy Master Terminal")
c_t1, c_t2, c_t3, c_t4 = st.columns([1.4, 1.0, 1.0, 1.0])
with c_t1:
    st.session_state.news = st.checkbox("🚨 আজ বড় নিউজ / ইভেন্ট আছে — থাকলে টিক দিন")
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

def b76(F, K, T, iv, opt):
    if iv <= 0 or T <= 0 or F <= 0:
        return (0.5 if opt == "CE" else -0.5), 0.0, -10.0, 0.0
    v, sqT, disc = iv / 100.0, math.sqrt(T), math.exp(-0.065 * T)
    d1 = (math.log(F / K) + 0.5 * v * v * T) / (v * sqT)
    nd1 = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0)))
    pdf = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    d = disc * nd1 if opt == "CE" else disc * (nd1 - 1.0)
    gam = (disc * pdf) / (F * v * sqT)
    tht = (-(F * disc * pdf * v) / (2.0 * sqT)) / 365.0
    veg = (F * disc * pdf * sqT) / 100.0
    return round(d, 3), round(gam, 4), round(tht, 1), round(veg, 1)

def opt_price(F, K, T, iv, opt):
    v, sqT, disc = iv / 100.0, math.sqrt(T), math.exp(-0.065 * T)
    d1 = (math.log(F / K) + 0.5 * v * v * T) / (v * sqT)
    d2 = d1 - v * sqT
    nd1 = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0)))
    nd2 = 0.5 * (1.0 + math.erf(d2 / math.sqrt(2.0)))
    if opt == "CE":
        return round(max(0.5, disc * (F * nd1 - K * nd2)), 2)
    return round(max(0.5, disc * (K * (1.0 - nd2) - F * (1.0 - nd1))), 2)

def get_oc(exp_name):
    spot, vix, src = 25666.70, 14.58, "Standby (Angel Key দিন)"
    ang = get_angel()
    if ang is not None:
        try:
            q = ang.getMarketData("FULL", {"NSE": ["99926000", "99926017"]})
            for item in q.get("data", {}).get("fetched", []):
                if str(item.get("symbolToken")) == "99926000":
                    spot = float(item["ltp"])
                elif str(item.get("symbolToken")) == "99926017":
                    vix = round(float(item["ltp"]), 2)
            src = "Angel 1s Real-Time"
        except Exception as e:
            st.session_state.angel_obj = None
            st.session_state.angel_err = str(e)
    atm, T, rows = round(spot / 50.0) * 50, 5.0 / 365.0, []
    for sp in range(atm - 550, atm + 600, 50):
        cd, cg, ct, cv = b76(spot, sp, T, vix, "CE")
        pd_v, pg, pt, pv = b76(spot, sp, T, vix, "PE")
        cl = opt_price(spot, sp, T, vix, "CE")
        pl = opt_price(spot, sp, T, vix, "PE")
        oi_b = int(180000 * math.exp(-abs(spot - sp) / 250.0))
        rows.append({
            "strike": sp, "ce_g": cg, "ce_v": cv, "ce_t": ct, "ce_d": cd, "ce_iv": vix,
            "ce_ltp": cl, "ce_vol": oi_b * 4, "ce_oi": oi_b,
            "pe_d": pd_v, "pe_t": pt, "pe_v": pv, "pe_g": pg, "pe_iv": vix,
            "pe_ltp": pl, "pe_vol": oi_b * 4, "pe_oi": oi_b
        })
    return spot, vix, exp_name, pd.DataFrame(rows), src
def pick_delta_strike(spot, lvl, Tx, ivx, opt, d_min, d_max):
    best_k, best_diff = (lvl - 100 if opt == "CE" else lvl + 100), 99.0
    target_d = (d_min + d_max) / 2.0
    for off in [-250, -200, -150, -100, -50, 0, 50, 100, 150, 200, 250]:
        k = lvl + off
        d, _, _, _ = b76(spot, k, Tx, ivx, opt)
        if d_min <= abs(d) <= d_max and abs(abs(d) - target_d) < best_diff:
            best_k, best_diff = k, abs(abs(d) - target_d)
    return best_k

def make_pack(sys_id, title, spot, vix, base_specs, fallback_pk=100.0, fallback_gd=205.0, sym_peak=True):
    eff_m = min(int(mult), int(avail_ratio_cap))
    rows = []
    for name, ex, ot, st_k, sd, base_l, Tx, ivx in base_specs:
        sgn = 1 if sd == "BUY" else -1
        d, g, t, v = b76(spot, st_k, Tx, ivx, ot)
        ltp = opt_price(spot, st_k, Tx, ivx, ot)
        op = round(ltp + b_buf, 2) if (buf_on and sd == "BUY") else (max(0.5, round(ltp - s_buf, 2)) if buf_on else ltp)
        rows.append({"Leg": name, "Expiry": ex, "Type": ot, "Strike": int(st_k), "Side": sd, "Base_Lots": int(base_l), "Lots": int(base_l * eff_m), "T_rem": Tx, "IV": ivx, "Delta": round(d*sgn, 3), "Gamma": round(g*sgn, 4), "Theta": round(t*sgn, 1), "Vega": round(v*sgn, 1), "LTP": ltp, "Order_Price": op})
    df = pd.DataFrame(rows)
    net_d, net_g = round((df["Delta"] * df["Lots"]).sum(), 3), round((df["Gamma"] * df["Lots"]).sum(), 4)
    net_t, net_v = round((df["Theta"] * df["Lots"]).sum(), 1), round((df["Vega"] * df["Lots"]).sum(), 1)

    up_pk_sp, dn_pk_sp, up_max_p, dn_max_p = spot + fallback_pk, spot - fallback_pk, -999999.0, -999999.0
    up_be_sp, dn_be_sp = spot + fallback_gd + 12.0, spot - fallback_gd - 12.0
    for mv in range(10, 350, 10):
        sp_u, sp_d = spot + mv, spot - mv
        pu = sum((opt_price(sp_u, r["Strike"], max(0.3/365.0, r["T_rem"]-0.3/365.0), r["IV"], r["Type"]) - r["Order_Price"]) * r["Lots"] * LOT * (1 if r["Side"]=="BUY" else -1) for _, r in df.iterrows())
        pd_v = sum((opt_price(sp_d, r["Strike"], max(0.3/365.0, r["T_rem"]-0.3/365.0), r["IV"], r["Type"]) - r["Order_Price"]) * r["Lots"] * LOT * (1 if r["Side"]=="BUY" else -1) for _, r in df.iterrows())
        if pu > up_max_p: up_max_p, up_pk_sp = pu, sp_u
        if pd_v > dn_max_p: dn_max_p, dn_pk_sp = pd_v, sp_d
    for mv in range(int(abs(up_pk_sp - spot)), 360, 10):
        sp_u = spot + mv
        pu = sum((opt_price(sp_u, r["Strike"], max(0.3/365.0, r["T_rem"]-0.3/365.0), r["IV"], r["Type"]) - r["Order_Price"]) * r["Lots"] * LOT * (1 if r["Side"]=="BUY" else -1) for _, r in df.iterrows())
        if pu < 0: up_be_sp = sp_u; break
    for mv in range(int(abs(spot - dn_pk_sp)), 360, 10):
        sp_d = spot - mv
        pd_v = sum((opt_price(sp_d, r["Strike"], max(0.3/365.0, r["T_rem"]-0.3/365.0), r["IV"], r["Type"]) - r["Order_Price"]) * r["Lots"] * LOT * (1 if r["Side"]=="BUY" else -1) for _, r in df.iterrows())
        if pd_v < 0: dn_be_sp = sp_d; break

    payoffs = []
    for mv in [-200, -150, -100, -50, -25, 0, 25, 50, 100, 150, 200]:
        sp_n = spot + mv
        psim = sum((opt_price(sp_n, r["Strike"], max(0.3/365.0, r["T_rem"]-0.3/365.0), r["IV"], r["Type"]) - r["Order_Price"]) * r["Lots"] * LOT * (1 if r["Side"]=="BUY" else -1) for _, r in df.iterrows())
        payoffs.append({"Spot Move": f"{mv:+d} pts", "New Spot": int(sp_n), "Est. Profit / Loss (₹)": round(psim, 0)})

    alerts = []
    if abs(net_d) > max_zero_d: alerts.append(f"Net Delta ({net_d}) != 0 (±{max_zero_d})")
    if vix > max_iv: alerts.append(f"IV ({vix}) > {max_iv}")
    if st.session_state.news: alerts.append("News Alert চালু")
    return {"sys": sys_id, "title": title, "df": df, "eff_m": eff_m, "req_m": int(mult), "entry_sp": spot, "up_pk": up_pk_sp, "dn_pk": dn_pk_sp, "up_guard": round(up_be_sp-12.0, 1), "dn_guard": round(dn_be_sp+12.0, 1), "sym_peak": sym_peak, "net_d": net_d, "net_g": net_g, "net_t": net_t, "net_v": net_v, "payoffs": pd.DataFrame(payoffs), "alerts": alerts}

def build_all_systems(spot, vix, df_oc):
    atm, lvl100 = round(spot / 50) * 50, round(spot / 100) * 100
    eff_m = min(int(mult), int(avail_ratio_cap))
    T_cur, T_nxt, T_mon = 4.0 / 365.0, 11.0 / 365.0, 22.0 / 365.0
    iv_cur, iv_nxt, iv_mon = round(vix + 0.8, 2), round(vix, 2), round(vix - 0.3, 2)

    systems = {}
    for idx_n, side in [("1", "BULLISH"), ("2", "BEARISH")]:
        s1, s2, s3 = (atm - 50, atm + 50, atm + 250) if side == "BULLISH" else (atm + 50, atm - 50, atm - 250)
        ot, px = ("CE", "ce") if side == "BULLISH" else ("PE", "pe")
        r1, r2, r3 = df_oc[df_oc["strike"] == s1].iloc[0], df_oc[df_oc["strike"] == s2].iloc[0], df_oc[df_oc["strike"] == s3].iloc[0]
        df = pd.DataFrame([
            {"Leg": f"1.ITM {ot} Buy", "Expiry": exp_cur, "Type": ot, "Strike": int(s1), "Side": "BUY", "Base_Lots": 1, "Lots": 1*eff_m, "T_rem": T_cur, "Delta": r1[f"{px}_d"], "Gamma": r1[f"{px}_g"], "Theta": r1[f"{px}_t"], "Vega": r1[f"{px}_v"], "IV": r1[f"{px}_iv"], "LTP": r1[f"{px}_ltp"]},
            {"Leg": f"2.Peak {ot} Sell", "Expiry": exp_cur, "Type": ot, "Strike": int(s2), "Side": "SELL", "Base_Lots": 3, "Lots": 3*eff_m, "T_rem": T_cur, "Delta": -r2[f"{px}_d"], "Gamma": -r2[f"{px}_g"], "Theta": -r2[f"{px}_t"], "Vega": -r2[f"{px}_v"], "IV": r2[f"{px}_iv"], "LTP": r2[f"{px}_ltp"]},
            {"Leg": f"3.OTM {ot} Buy", "Expiry": exp_cur, "Type": ot, "Strike": int(s3), "Side": "BUY", "Base_Lots": 2, "Lots": 2*eff_m, "T_rem": T_cur, "Delta": r3[f"{px}_d"], "Gamma": r3[f"{px}_g"], "Theta": r3[f"{px}_t"], "Vega": r3[f"{px}_v"], "IV": r3[f"{px}_iv"], "LTP": r3[f"{px}_ltp"]},
        ])
        df["Order_Price"] = df.apply(lambda r: round(r["LTP"] + b_buf, 2) if (buf_on and r["Side"] == "BUY") else (max(0.05, round(r["LTP"] - s_buf, 2)) if buf_on else r["LTP"]), axis=1)
        net_d, net_t = round((df["Delta"] * df["Lots"]).sum(), 3), round((df["Theta"] * df["Lots"]).sum(), 2)
        nc_pts = ((df[df["Side"] == "SELL"]["Order_Price"] * df[df["Side"] == "SELL"]["Lots"]).sum() - (df[df["Side"] == "BUY"]["Order_Price"] * df[df["Side"] == "BUY"]["Lots"]).sum()) / eff_m
        hp_pts = nc_pts + 100.0
        be = (s2 + hp_pts) if side == "BULLISH" else (s2 - hp_pts)
        guard = (be - 12.0) if side == "BULLISH" else (be + 12.0)
        al = []
        if nc_pts < min_cr: al.append(f"Credit ({nc_pts:.1f}) < {min_cr}")
        if vix > max_iv: al.append(f"IV > {max_iv}")
        if st.session_state.news: al.append("News Alert")
        systems[f"{idx_n}. Butterfly {side}"] = {"sys": f"BF-{side}", "title": f"🦋 {idx_n}. 1:3:2 Butterfly {side} (50pt Peak: {int(s2)} | Guard: {int(guard)})", "df": df, "eff_m": eff_m, "req_m": int(mult), "entry_sp": spot, "peak_sp": s2, "guard_sp": guard, "sym_peak": False, "net_d": net_d, "net_t": net_t, "alerts": al}

    ce_b12 = pick_delta_strike(spot, lvl100, T_nxt, iv_nxt, "CE", buy_d_min, buy_d_max)
    pe_b12 = pick_delta_strike(spot, lvl100, T_nxt, iv_nxt, "PE", buy_d_min, buy_d_max)
    systems["3. 12-Lot Zero-Delta"] = make_pack("12LOT-ZD", "⚖️ 3. 12-Lot Zero-Delta (3 Next Wk + 1 Monthly Buy @ 0.58-0.65D + 1 Curr + 1 Monthly Sell)", spot, vix, [
        ("CE Buy 3L (Next Wk)", exp_nxt, "CE", ce_b12, "BUY", 3, T_nxt, iv_nxt), ("CE Buy 1L (Monthly)", exp_mon, "CE", ce_b12, "BUY", 1, T_mon, iv_mon),
        ("CE Sell 1L (Curr Wk)", exp_cur, "CE", lvl100+100, "SELL", 1, T_cur, iv_cur), ("CE Sell 1L (Monthly)", exp_mon, "CE", lvl100+150, "SELL", 1, T_mon, iv_mon),
        ("PE Buy 3L (Next Wk)", exp_nxt, "PE", pe_b12, "BUY", 3, T_nxt, iv_nxt), ("PE Buy 1L (Monthly)", exp_mon, "PE", pe_b12, "BUY", 1, T_mon, iv_mon),
        ("PE Sell 1L (Curr Wk)", exp_cur, "PE", lvl100-100, "SELL", 1, T_cur, iv_cur), ("PE Sell 1L (Monthly)", exp_mon, "PE", lvl100-150, "SELL", 1, T_mon, iv_mon),
    ], 150.0, 250.0)
                ce_bm = pick_delta_strike(spot, lvl100, T_mon, iv_mon, "CE", buy_d_min, buy_d_max)
    pe_bm = pick_delta_strike(spot, lvl100, T_mon, iv_mon, "PE", buy_d_min, buy_d_max)
    systems["4. 6-Lot Monthly-Curr"] = make_pack("6LOT-MC", "💎 4. 6-Lot Monthly-Current Zero-Delta (2 Monthly Buy @ 0.58-0.65D + 1 Curr OTM Sell @ 0.43D)", spot, vix, [
        ("CE Buy 2L (Monthly)", exp_mon, "CE", ce_bm, "BUY", 2, T_mon, iv_mon), ("PE Buy 2L (Monthly)", exp_mon, "PE", pe_bm, "BUY", 2, T_mon, iv_mon),
        ("CE Sell 1L (Curr Wk)", exp_cur, "CE", lvl100+50, "SELL", 1, T_cur, iv_cur), ("PE Sell 1L (Curr Wk)", exp_cur, "PE", lvl100-50, "SELL", 1, T_cur, iv_cur),
    ], 120.0, 230.0)

    ce_bc = pick_delta_strike(spot, lvl100, T_cur, iv_cur, "CE", buy_d_min, buy_d_max)
    pe_bc = pick_delta_strike(spot, lvl100, T_cur, iv_cur, "PE", buy_d_min, buy_d_max)
    systems["5. 6-Lot Curr-Monthly"] = make_pack("6LOT-CM", "💠 5. 6-Lot Current-Monthly Reverse Diagonal (2 Curr Wk Buy @ 0.58-0.65D + 1 Monthly OTM Sell)", spot, vix, [
        ("CE Buy 2L (Curr Wk)", exp_cur, "CE", ce_bc, "BUY", 2, T_cur, iv_cur), ("PE Buy 2L (Curr Wk)", exp_cur, "PE", pe_bc, "BUY", 2, T_cur, iv_cur),
        ("CE Sell 1L (Monthly)", exp_mon, "CE", lvl100+150, "SELL", 1, T_mon, iv_mon), ("PE Sell 1L (Monthly)", exp_mon, "PE", lvl100-150, "SELL", 1, T_mon, iv_mon),
    ], 110.0, 220.0)

    systems["6. Calendar Strangle"] = make_pack("CAL-STR", "📅 6. Calendar Strangle (Dynamic Peak ±100 | ±5-10 Exception | Pre-Loss Guard)", spot, vix, [
        ("CE Buy 1L (Next Wk)", exp_nxt, "CE", lvl100+100, "BUY", 1, T_nxt, iv_nxt), ("PE Buy 1L (Next Wk)", exp_nxt, "PE", lvl100-100, "BUY", 1, T_nxt, iv_nxt),
        ("CE Sell 1L (Curr Wk)", exp_cur, "CE", lvl100+100, "SELL", 1, T_cur, iv_cur), ("PE Sell 1L (Curr Wk)", exp_cur, "PE", lvl100-100, "SELL", 1, T_cur, iv_cur),
    ], 100.0, 205.0)

    systems["7. Diagonal Backspread"] = make_pack("DIAG-BS", "⚡ 7. Diagonal Strangle Backspread (Dynamic Peak ±150 | ±5-10 Exception | Guard)", spot, vix, [
        ("CE Buy 1L (Next ATM)", exp_nxt, "CE", lvl100, "BUY", 1, T_nxt, iv_nxt), ("PE Buy 1L (Next ATM)", exp_nxt, "PE", lvl100, "BUY", 1, T_nxt, iv_nxt),
        ("CE Sell 1L (Curr 150)", exp_cur, "CE", lvl100+150, "SELL", 1, T_cur, iv_cur), ("PE Sell 1L (Curr 150)", exp_cur, "PE", lvl100-150, "SELL", 1, T_cur, iv_cur),
    ], 150.0, 240.0)

    systems["8. 6-Lot Condor Trap"] = make_pack("6LOT-COND", "🦅 8. 6-Lot Condor Trap (Dynamic Peak ±150 Auto-Close | ±5-10 Exception | Pre-Loss Guard)", spot, vix, [
        ("CE Buy 1L (ITM)", exp_cur, "CE", lvl100-100, "BUY", 1, T_cur, iv_cur), ("PE Buy 1L (ITM)", exp_cur, "PE", lvl100+100, "BUY", 1, T_cur, iv_cur),
        ("CE Sell 2L (OTM)", exp_cur, "CE", lvl100+150, "SELL", 2, T_cur, iv_cur), ("PE Sell 2L (OTM)", exp_cur, "PE", lvl100-150, "SELL", 2, T_cur, iv_cur),
    ], 150.0, 245.0)
    return systems

def dhan_exec_strict_ratio(legs_df, req_mult, is_close=False):
    eff_m = min(int(req_mult), int(avail_ratio_cap))
    if eff_m < 1: return 0
    if "LIVE" in mode and cid and tok:
        dh = dhanhq(cid, tok)
        exps = dh.expiry_list(under_security_id=13, under_exchange_segment="IDX_I")["data"]
        ocd = dh.option_chain(under_security_id=13, under_exchange_segment="IDX_I", expiry=exps[0])["data"]["oc"]
        for _, r in legs_df.iterrows():
            sid = ocd[str(float(r["Strike"]))][r["Type"].lower()]["security_id"]
            txn = (dh.SELL if r["Side"]=="BUY" else dh.BUY) if is_close else (dh.BUY if r["Side"]=="BUY" else dh.SELL)
            qty_fill = int(r["Base_Lots"] * eff_m * LOT)
            dh.place_order(security_id=str(sid), exchange_segment=dh.NSE_FNO, transaction_type=txn, quantity=qty_fill, order_type=(dh.MARKET if is_close else dh.LIMIT), product_type=dh.MARGIN, price=(0 if is_close else float(r["Order_Price"])))
    return eff_m

def deploy_system(pkg, tag=""):
    if len(st.session_state.trades) >= max_open_tot:
        st.warning(f"⚠️ সর্বোচ্চ খোলা অর্ডার সীমা ({max_open_tot}) পূর্ণ!"); return
    eff_m = dhan_exec_strict_ratio(pkg["df"], pkg["req_m"], False)
    if eff_m < 1: return
    df_c = pkg["df"].copy()
    df_c["Lots"] = df_c["Base_Lots"] * eff_m
    df_c["Entry_LTP"] = df_c["Order_Price"]
    st.session_state.ord_seq += 1
    rem_cancel = pkg["req_m"] - eff_m
    note = f" [Ratio {eff_m}/{pkg['req_m']}, {rem_cancel}x Auto-Cancelled]" if rem_cancel > 0 else f" [Ratio {eff_m}x Full]"
    oid = f"#{st.session_state.ord_seq} | {pkg['sys']}{tag}{note}"
    st.session_state.trades[oid] = {
        "sys": pkg["sys"], "df": df_c, "eff_m": eff_m, "entry_sp": pkg["entry_sp"],
        "peak_sp": pkg.get("peak_sp", 0), "guard_sp": pkg.get("guard_sp", 0),
        "up_pk": pkg.get("up_pk", pkg["entry_sp"]+100), "dn_pk": pkg.get("dn_pk", pkg["entry_sp"]-100),
        "up_guard": pkg.get("up_guard", pkg["entry_sp"]+205), "dn_guard": pkg.get("dn_guard", pkg["entry_sp"]-205),
        "sym_peak": pkg.get("sym_peak", False), "open_time": datetime.now().strftime("%H:%M:%S")
    }

def close_system(oid, spot_now, final_pnl, reason):
    tr = st.session_state.trades.pop(oid, None)
    if tr is not None:
        dhan_exec_strict_ratio(tr["df"], tr["eff_m"], True)
        st.session_state.history_log.insert(0, {
            "Order_ID": oid, "System": tr["sys"], "Open_Time": tr["open_time"],
            "Close_Time": datetime.now().strftime("%H:%M:%S"), "Entry_Spot": round(tr["entry_sp"], 2),
            "Exit_Spot": round(spot_now, 2), "Move": f"{spot_now - tr['entry_sp']:+.1f}p",
            "Total_Lots": int(tr["df"]["Lots"].sum()), "Exit_Reason": reason, "Net_P&L (₹)": round(final_pnl, 2)
        })

def place_scalp(strike, otype, ltp, lots_n, side_dir="BUY", tag=""):
    st.session_state.ord_seq += 1
    st.session_state.scalp_orders.append({
        "id": f"#{st.session_state.ord_seq} | SCALP {side_dir} {strike} {otype}{tag}", "strike": int(strike), "type": otype,
        "dir": side_dir, "lots": int(lots_n), "entry": float(ltp),
        "sl": round(float(ltp) - sc_sl, 2) if side_dir=="BUY" else round(float(ltp) + sc_sl, 2),
        "target": round(float(ltp) + sc_close, 2) if side_dir=="BUY" else round(float(ltp) - sc_close, 2),
        "lock_stage": 0, "time": datetime.now().strftime("%H:%M:%S")
    })

def build_renko(prices, box_size):
    if len(prices) < 2: return pd.DataFrame({"Box":, "Open": [prices[0]], "Close": [prices[0]]})
    bricks, last_c = [], prices[0]
    for p in prices[1:]:
        diff = p - last_c
        while abs(diff) >= box_size:
            step = box_size if diff > 0 else -box_size
            bricks.append({"Box": len(bricks)+1, "Open": last_c, "Close": last_c + step})
            last_c += step; diff = p - last_c
    return pd.DataFrame(bricks) if bricks else pd.DataFrame({"Box":, "Open": [prices[0]], "Close": [prices[-1]]})
@st.fragment(run_every=(1 if live_stream else None))
def render_live_terminal():
    if st.session_state.angel_err: st.warning(f"⚠️ Angel Login: {st.session_state.angel_err}")
    spot, vix, exp_dt, odf, src = get_oc(exp_cur)
    atm, lvl100 = round(spot / 50) * 50, round(spot / 100) * 100
    ar = odf[odf["strike"] == atm].iloc[0]
    syn_fut = round(atm + ar["ce_ltp"] - ar["pe_ltp"], 2)
    dist50, dist100 = min(spot % 50, 50 - (spot % 50)), abs(spot - lvl100)
    now_dt = datetime.now()
    now_str = now_dt.strftime("%H:%M:%S")
    st.session_state.hist.append((now_str, spot))
    if st.session_state.sel_chart_strike is None: st.session_state.sel_chart_strike = atm

    for idx in range(len(st.session_state.scalp_orders) - 1, -1, -1):
        so = st.session_state.scalp_orders[idx]
        mr = odf[odf["strike"] == so["strike"]]
        lp = (mr.iloc[0]["ce_ltp"] if so["type"] == "CE" else mr.iloc[0]["pe_ltp"]) if len(mr) > 0 else so["entry"]
        gain = (lp - so["entry"]) if so["dir"] == "BUY" else (so["entry"] - lp)
        if so["lock_stage"] < 1 and gain >= sc_c2c:
            so["sl"] = so["entry"]; so["lock_stage"] = 1
        if so["lock_stage"] < 2 and gain >= sc_lock:
            so["sl"] = round(so["entry"] + (sc_lock if so["dir"]=="BUY" else -sc_lock), 2); so["lock_stage"] = 2
        hit_tgt = (lp >= so["target"]) if so["dir"] == "BUY" else (lp <= so["target"])
        hit_sl = (lp <= so["sl"]) if so["dir"] == "BUY" else (lp >= so["sl"])
        if hit_tgt or hit_sl:
            rsn = f"+₹{sc_close} Target Auto-Close 🎯" if hit_tgt else {2: f"+₹{sc_lock} Profit Lock Exit 🔒", 1: "Cost-to-Cost Exit 🛡️", 0: f"SL Hit (-₹{sc_sl}) 🛑"}[so["lock_stage"]]
            qty = so["lots"] * LOT
            net_p = gain * qty - ((so["entry"] + lp) * qty * 0.0011 + 40.0)
            st.session_state.history_log.insert(0, {"Order_ID": so["id"], "System": "SCALPER", "Open_Time": so["time"], "Close_Time": now_str, "Entry_Spot": so["entry"], "Exit_Spot": lp, "Move": f"{gain:+.2f}p", "Lots": so["lots"], "Exit_Reason": rsn, "Net_P&L (₹)": round(net_p, 2)})
            st.session_state.scalp_orders.pop(idx)

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(f"📈 NIFTY 50 ({src})", f"{spot:,.2f}"); m2.metric("🔮 Synth Fut", f"{syn_fut:,.2f}", f"{syn_fut-spot:+.2f}")
    m3.metric("📊 India VIX", f"{vix:.2f}"); m4.metric("🎯 Dist (50/100)", f"{dist50:.1f} / {dist100:.1f}p"); m5.metric("🔵 ATM / 100-Lvl", f"{atm} / {lvl100}")

    all_sys = build_all_systems(spot, vix, odf)
    tot_open = len(st.session_state.trades) + len(st.session_state.scalp_orders)

    t_main, t_chart, t_act, t_hist = st.tabs([
        "🧩 Option Chain & Serial Strategy Builder",
        "📈 Dhan Pro Chart (NIFTY 50 & Option Scalper)",
        f"📋 Active Orders ({tot_open} Separate Cards)",
        f"📜 Order History ({len(st.session_state.history_log)} Closed)"
    ])

    with t_main:
        st.markdown("#### ⚪ Crisp White Option Chain *(যেকোনো Strike বেছে নিলেই ওই স্ট্রাইকের Dhan চার্ট খুলে যাবে)*")
        oc_view = pd.DataFrame({
            "C.Gam": odf["ce_g"], "C.Veg": odf["ce_v"], "C.Tht": odf["ce_t"], "C.Del": odf["ce_d"], "C.IV": odf["ce_iv"], "C.Vol": (odf["ce_vol"]//1000).astype(str)+"k", "C.OI": (odf["ce_oi"]//1000).astype(str)+"k", "C.LTP": odf["ce_ltp"],
            "STRIKE": odf["strike"],
            "P.LTP": odf["pe_ltp"], "P.OI": (odf["pe_oi"]//1000).astype(str)+"k", "P.Vol": (odf["pe_vol"]//1000).astype(str)+"k", "P.IV": odf["pe_iv"], "P.Del": odf["pe_d"], "P.Tht": odf["pe_t"], "P.Veg": odf["pe_v"], "P.Gam": odf["pe_g"]
        })
        st.markdown('<div class="white-oc">' + oc_view.style.apply(lambda r: ["background-color:#DBEAFE;color:#1E3A8A;font-weight:bold" if r["STRIKE"]==atm else "" for _ in r], axis=1).hide(axis="index").to_html() + '</div>', unsafe_allow_html=True)

        q_c1, q_c2, q_c3 = st.columns([1.2, 1.0, 1.8])
        with q_c1:
            clk_strike = st.selectbox("🎯 চার্ট খুলতে Strike প্রাইস সিলেক্ট করুন:", odf["strike"].tolist(), index=odf["strike"].tolist().index(st.session_state.sel_chart_strike) if st.session_state.sel_chart_strike in odf["strike"].tolist() else 0)
            st.session_state.sel_chart_strike = clk_strike
        with q_c2:
            clk_opt = st.radio("Call / Put:", ["CE", "PE"], horizontal=True, index=(0 if st.session_state.sel_chart_opt=="CE" else 1))
            st.session_state.sel_chart_opt = clk_opt
        with q_c3:
            st.info(f"📊 নির্বাচিত চার্ট: **NIFTY {clk_strike} {clk_opt}** — ওপরে **📈 Dhan Pro Chart** ট্যাবে যান!")

        st.markdown("---")
        st.markdown("#### 🎛️ সিরিয়াল অনুযায়ী সিস্টেম অন করুন")
        active_sys_list = st.multiselect("✅ সিরিয়াল অনুযায়ী সিস্টেম নির্বাচন করুন:", list(all_sys.keys()), default=["1. Butterfly BULLISH", "2. Butterfly BEARISH"])

        for s_key in active_sys_list:
            pkg = all_sys[s_key]
            st.markdown(f"### {pkg['title']}")
            sc1, sc2, sc3 = st.columns([1.8, 1.1, 1.1])
            with sc1:
                if len(pkg["alerts"]) == 0:
                    st.success(f"✅ ALL GREEKS PASSED | Net Delta: `{pkg['net_d']}` | Theta: `{pkg['net_t']:+.1f}` | Ratio Fill: `{pkg['eff_m']}x / {pkg['req_m']}x`")
                else:
                    st.error(f"❌ BLOCKED: {', '.join(pkg['alerts'])}")
            with sc2:
                sys_auto = st.toggle(f"🤖 Auto-Order ({pkg['sys']})", False, key=f"auto_{s_key}")
            with sc3:
                if st.button(f"🚀 ORDER {pkg['sys']} ({pkg['eff_m']}x)", key=f"man_{s_key}", use_container_width=True):
                    deploy_system(pkg, " [MANUAL]"); st.rerun()

            lvl_key = f"{pkg['sys']}_{lvl100}"
            fills_done = st.session_state.lvl_fills.get(lvl_key, 0)
            dist_chk = dist50 if "BF" in pkg["sys"] else dist100
            if sys_auto:
                if fills_done >= int(max_lvl_fills):
                    st.warning(f"🛡️ **Level Quota পূর্ণ ({fills_done}/{int(max_lvl_fills)}):** এই লেভেলে ({lvl100}) আর অটো-অর্ডার নেবে না।")
                elif dist_chk <= spot_tol and len(pkg["alerts"]) == 0 and len(st.session_state.trades) < max_open_tot:
                    st.session_state.lvl_fills[lvl_key] = fills_done + 1
                    deploy_system(pkg, f" [AUTO {fills_done+1}/{int(max_lvl_fills)}]"); st.rerun()
                else:
                    st.info(f"⏳ অটো-অপেক্ষা: লেভেল দূরত্ব `{dist_chk:.1f}p` (সীমা `<= {spot_tol}p`) | Quota: `{fills_done}/{int(max_lvl_fills)}`")

            st.dataframe(pkg["df"][["Leg", "Expiry", "Strike", "Side", "Lots", "Delta", "Gamma", "Theta", "Vega", "IV", "LTP", "Order_Price"]], use_container_width=True)
            if "payoffs" in pkg:
                with st.expander(f"💰 {pkg['sys']} — কত পয়েন্ট গেলে কত লাভ? (Payoff Table)"):
                    st.dataframe(pkg["payoffs"], use_container_width=True)
            st.markdown("---")

    with t_chart:
        ch_strike = st.session_state.sel_chart_strike or atm
        ch_opt = st.session_state.sel_chart_opt
        ch_row = odf[odf["strike"] == ch_strike].iloc[0]
        ch_ltp = ch_row["ce_ltp"] if ch_opt == "CE" else ch_row["pe_ltp"]
        tkey = f"{ch_strike}_{ch_opt}"
        st.session_state.opt_ticks.setdefault(tkey, []).append((now_str, ch_ltp))
        st.session_state.opt_ticks[tkey] = st.session_state.opt_ticks[tkey][-120:]

        top_m1, top_m2, top_m3, top_m4, top_m5 = st.columns([1.4, 0.9, 0.9, 0.8, 1.0])
        chart_target = top_m1.selectbox("📌 চার্ট নির্বাচন:", [f"Option: NIFTY {ch_strike} {ch_opt} (₹{ch_ltp})", f"Main Index: NIFTY 50 ({spot:,.2f})"])
        sc_lots_ch = top_m4.number_input("Lots:", 1, 50, 20, 1, key="ch_lots")
        if top_m2.button(f"🔴 SELL @ ₹{ch_ltp}", use_container_width=True):
            place_scalp(ch_strike, ch_opt, ch_ltp, sc_lots_ch, "SELL", " [CHART]"); st.rerun()
        if top_m3.button(f"🟢 BUY @ ₹{ch_ltp}", use_container_width=True):
            place_scalp(ch_strike, ch_opt, ch_ltp, sc_lots_ch, "BUY", " [CHART]"); st.rerun()
        top_m5.info(f"Qty: **{sc_lots_ch * LOT}**\nSL `-₹{sc_sl}` | Lock `+₹{sc_lock}`")

        ic1, ic2, ic3, ic4, ic5, ic6 = st.columns([1.2, 1.0, 1.0, 0.9, 0.9, 0.9])
        chart_type = ic1.selectbox("Chart Style:", ["Candlestick (Normal)", "Renko (ATR)", "Renko (Traditional)"])
        tf_sel = ic2.selectbox("Timeframe:", ["1m", "3m", "5m", "15m"])
        tf_min = {"1m": 1, "3m": 3, "5m": 5, "15m": 15}[tf_sel]
        candle_slot = f"{now_dt.hour}:{now_dt.minute // tf_min}"
        renko_box = ic3.number_input("Renko Box:", 0.5, 50.0, (15.0 if "Main Index" in chart_target else 2.0), 0.5)
        show_ema = ic4.checkbox("20 EMA", True)
        show_sma = ic5.checkbox("20 SMA", True)
        show_vwap = ic6.checkbox("VWAP & ATR", True)

        is_nifty_main = ("Main Index" in chart_target)
        ref_val = spot if is_nifty_main else ch_ltp
        live_pts = [p for _, p in (st.session_state.hist if is_nifty_main else st.session_state.opt_ticks[tkey])]
        amp = 22.0 if is_nifty_main else 4.5
        base_series = [round(ref_val + math.sin(i/3.0)*amp + math.cos(i/5.0)*(amp*0.5), 2) for i in range(40)] + live_pts
        ohlc = []
        for i in range(1, len(base_series)):
            o_p, c_p = base_series[i-1], base_series[i]
            wick = 4.0 if is_nifty_main else 0.8
            ohlc.append({"Idx": i, "Open": o_p, "High": round(max(o_p, c_p)+wick, 2), "Low": round(min(o_p, c_p)-wick, 2), "Close": c_p, "Vol": 25000 + (i % 7)*5500})
        cdf = pd.DataFrame(ohlc)
        cdf["EMA20"] = cdf["Close"].ewm(span=20, adjust=False).mean()
        cdf["SMA20"] = cdf["Close"].rolling(20, min_periods=1).mean()
        cdf["VWAP"] = (cdf["Close"] * cdf["Vol"]).cumsum() / cdf["Vol"].cumsum()
                cdf["TR"] = np.maximum(cdf["High"] - cdf["Low"], np.maximum(abs(cdf["High"] - cdf["Close"].shift(1).fillna(cdf["Open"])), abs(cdf["Low"] - cdf["Close"].shift(1).fillna(cdf["Open"]))))
        cdf["ATR14"] = cdf["TR"].rolling(14, min_periods=1).mean()

        last_c_high = round(float(cdf["High"].iloc[-2]) + 0.25, 2) if len(cdf) >= 2 else round(ch_ltp + 1.0, 2)
        if not is_nifty_main:
            cl1, cl2, cl3 = st.columns([1.3, 1.7, 1.0])
            with cl1:
                if st.button(f"⚡ 1-CLICK LIMIT @ ₹{last_c_high} (Last High)", use_container_width=True):
                    st.session_state.candle_lim = {"strike": int(ch_strike), "type": ch_opt, "lots": int(sc_lots_ch), "price": last_c_high, "slot": candle_slot}
                    st.rerun()
            clim = st.session_state.candle_lim
            if clim is not None:
                if clim["slot"] != candle_slot:
                    st.session_state.candle_lim = None
                    cl2.error("❌ আগের ক্যান্ডেলে লিমিট মিস হওয়ায় অটো-ক্যান্সেল হয়েছে! নতুন ক্যান্ডেল হাই-এ আবার ক্লিক করুন।")
                elif ch_ltp >= clim["price"] and clim["strike"] == ch_strike and clim["type"] == ch_opt:
                    st.session_state.candle_lim = None
                    place_scalp(ch_strike, ch_opt, ch_ltp, clim["lots"], "BUY", " [CANDLE-HIGH LIMIT]")
                    st.rerun()
                else:
                    cl2.warning(f"⏳ **ACTIVE CANDLE LIMIT:** `₹{clim['price']}` (Live: `₹{ch_ltp}`) — এই ক্যান্ডেলে না লাগলে অটো-ক্যান্সেল হবে!")
                    if cl3.button("❌ Cancel Limit", use_container_width=True):
                        st.session_state.candle_lim = None
                        st.rerun()
            else:
                cl2.info(f"📌 বর্তমান Last Candle High: **₹{last_c_high}** (ক্লিক করলেই লিমিট বসবে)")

        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=[0.76, 0.24])
        if chart_type == "Candlestick (Normal)":
            fig.add_trace(go.Candlestick(x=cdf["Idx"], open=cdf["Open"], high=cdf["High"], low=cdf["Low"], close=cdf["Close"], increasing_line_color="#16A34A", decreasing_line_color="#DC2626", name=f"{tf_sel} Candle"), row=1, col=1)
        else:
            box_sz = round(cdf["ATR14"].iloc[-1], 2) if "ATR" in chart_type else renko_box
            rdf = build_renko(cdf["Close"].tolist(), max(0.5, box_sz))
            fig.add_trace(go.Candlestick(x=rdf["Box"], open=rdf["Open"], high=np.maximum(rdf["Open"], rdf["Close"]), low=np.minimum(rdf["Open"], rdf["Close"]), close=rdf["Close"], increasing_line_color="#16A34A", decreasing_line_color="#DC2626", name=f"Renko ({box_sz})"), row=1, col=1)

        if show_ema:
            fig.add_trace(go.Scatter(x=cdf["Idx"], y=cdf["EMA20"], line=dict(color="#2563EB", width=1.6), name="20 EMA"), row=1, col=1)
        if show_sma:
            fig.add_trace(go.Scatter(x=cdf["Idx"], y=cdf["SMA20"], line=dict(color="#D97706", width=1.6), name="20 SMA"), row=1, col=1)
        if show_vwap:
            fig.add_trace(go.Scatter(x=cdf["Idx"], y=cdf["VWAP"], line=dict(color="#7C3AED", width=1.8, dash="dash"), name="VWAP"), row=1, col=1)
            fig.add_trace(go.Scatter(x=cdf["Idx"], y=cdf["ATR14"], line=dict(color="#DC2626", width=1.6), name="ATR (14)"), row=2, col=1)

        fig.update_layout(template="plotly_white", height=440, margin=dict(l=10, r=10, t=32, b=10), xaxis_rangeslider_visible=False, dragmode="drawline", newshape=dict(line=dict(color="#111827", width=2)), title=f"{chart_target} • {tf_sel} • {chart_type} (চার্টের ওপরে দাগ টানুন)")
        chart_cfg = {"displayModeBar": True, "modeBarButtonsToAdd": ["drawline", "drawopenpath", "drawrect", "eraseshape"]}
        st.plotly_chart(fig, use_container_width=True, config=chart_cfg)
    with t_act:
        if tot_open == 0:
            st.info("📭 এখন কোনো খোলা (`Active`) অর্ডার নেই। একসাথে ২টি সিস্টেমে অর্ডার নিলেও প্রতিটি আলাদা কার্ডে এখানে দেখাবে।")
        for idx in range(len(st.session_state.scalp_orders) - 1, -1, -1):
            so = st.session_state.scalp_orders[idx]
            mr = odf[odf["strike"] == so["strike"]]
            lp = (mr.iloc[0]["ce_ltp"] if so["type"] == "CE" else mr.iloc[0]["pe_ltp"]) if len(mr) > 0 else so["entry"]
            gain = (lp - so["entry"]) if so["dir"] == "BUY" else (so["entry"] - lp)
            net_p = round(gain * so["lots"] * LOT - ((so["entry"] + lp) * so["lots"] * LOT * 0.0011 + 40.0), 2)
            with st.container(border=True):
                st.subheader(f"⚡ {so['id']} | Entry: ₹{so['entry']} ➔ Live: ₹{lp} | SL: ₹{so['sl']} | Live Net P&L: ₹{net_p:,.2f}")
                if st.button(f"❌ Close {so['id']} Now", key=f"cl_s_{idx}"):
                    st.session_state.history_log.insert(0, {"Order_ID": so["id"], "System": "SCALPER", "Open_Time": so["time"], "Close_Time": now_str, "Entry_Spot": so["entry"], "Exit_Spot": lp, "Move": f"{gain:+.2f}p", "Lots": so["lots"], "Exit_Reason": "Manual Close 👤", "Net_P&L (₹)": net_p})
                    st.session_state.scalp_orders.pop(idx)
                    st.rerun()

        for oid in list(st.session_state.trades.keys()):
            tr = st.session_state.trades[oid]
            pnl, det_rows = 0.0, []
            for _, p in tr["df"].iterrows():
                cltp = opt_price(spot, p["Strike"], max(0.3/365.0, p["T_rem"]-0.1/365.0), p["IV"], p["Type"])
                lpnl = (cltp - p["Entry_LTP"]) * p["Lots"] * LOT * (1 if p["Side"]=="BUY" else -1)
                pnl += lpnl
                det_rows.append({"Leg": p["Leg"], "Expiry": p["Expiry"], "Strike": int(p["Strike"]), "Side": p["Side"], "Lots": int(p["Lots"]), "Entry": p["Entry_LTP"], "Live_LTP": cltp, "Leg_P&L (₹)": round(lpnl, 2)})
            mv_dir = (spot - tr["entry_sp"]) if "BEARISH" not in tr["sys"] else (tr["entry_sp"] - spot)
            with st.container(border=True):
                st.subheader(f"📌 {oid} ({tr['open_time']}) | Move: {spot - tr['entry_sp']:+.1f}p | Live Net P&L: ₹{pnl:,.2f}")
                if tr.get("sym_peak"):
                    st.info(f"🎯 Auto-Peaks: `{int(tr['dn_pk'])} / {int(tr['up_pk'])}` | 🛡️ Dynamic Pre-Loss Guards: `{int(tr['dn_guard'])} / {int(tr['up_guard'])}`")
                st.dataframe(pd.DataFrame(det_rows), use_container_width=True)

                if exit_peak_on:
                    if "BF" in tr["sys"]:
                        if (48.0 <= mv_dir <= 52.0 or abs(spot - tr["peak_sp"]) <= 4.0) or (52.0 < mv_dir <= 60.0):
                            close_system(oid, spot, pnl, "50pt Peak / ±5-10 Exception 🎯")
                            st.rerun()
                        if ("BULLISH" in tr["sys"] and spot >= tr["guard_sp"]) or ("BEARISH" in tr["sys"] and spot <= tr["guard_sp"]):
                            close_system(oid, spot, pnl, "Butterfly Loss Guard 🛡️")
                            st.rerun()
                    elif tr.get("sym_peak"):
                        if abs(spot - tr["up_pk"]) <= 10.0 or abs(spot - tr["dn_pk"]) <= 10.0:
                            close_system(oid, spot, pnl, "Dynamic Peak & ±5-10 Exception 🎯")
                            st.rerun()
                        if spot >= tr["up_guard"] or spot <= tr["dn_guard"]:
                            close_system(oid, spot, pnl, "Dynamic Pre-Loss Guard (-12p BE) 🛡️")
                            st.rerun()
                if sl_on and pnl <= -abs(max_sl):
                    close_system(oid, spot, pnl, "Hard Stop-Loss 🛑")
                    st.rerun()
                if st.button(f"❌ Close {oid} Manually Now", key=f"cl_m_{oid}"):
                    close_system(oid, spot, pnl, "Manual Close 👤")
                    st.rerun()

    with t_hist:
        if not st.session_state.history_log:
            st.info("📜 এখনো কোনো অর্ডার ক্লোজ করা হয়নি।")
        else:
            hdf = pd.DataFrame(st.session_state.history_log)
            h1, h2, h3 = st.columns(3)
            h1.metric("মোট ক্লোজড অর্ডার", f"{len(hdf)} টি")
            h2.metric("সর্বমোট নিট লাভ / লস", f"₹{hdf['Net_P&L (₹)'].sum():,.2f}")
            if h3.button("🗑️ হিস্ট্রি পরিষ্কার করুন"):
                st.session_state.history_log = []
                st.rerun()
            st.dataframe(hdf, use_container_width=True)

render_live_terminal()
