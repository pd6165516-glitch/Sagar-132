
import streamlit as st
import pandas as pd
import requests, math
from datetime import datetime
from dhanhq import dhanhq

st.set_page_config(page_title="NIFTY Strict 1:3:2 Ratio Pro", layout="wide")
st.sidebar.header("⚙️ মোড ও 1:3:2 রেশিও কন্ট্রোল")
mode = st.sidebar.radio("মোড:", ["🟢 Free Paper Trade (₹0)", "🔴 Dhan LIVE Trade"])
cid = st.sidebar.text_input("Dhan Client ID:", type="password", disabled=("Free" in mode))
tok = st.sidebar.text_input("Dhan Access Token:", type="password", disabled=("Free" in mode))

st.sidebar.subheader("🔢 1:3:2 লট মাল্টিপ্লায়ার (ON/OFF)")
mult_on = st.sidebar.toggle("Auto Ratio Multiplier (ON=অটো গুণ, OFF=নিজে)", True)
mult = st.sidebar.number_input("গুণিতক (1=1:3:2, 2=2:6:4, 3=3:9:6):", 1, 10, 1, disabled=not mult_on)

st.sidebar.subheader("⚡ LTP Buffer ও রিস্ক গার্ড")
min_cr = st.sidebar.number_input("সর্বনিম্ন Net Credit (pts):", 10.0, 200.0, 25.0, 5.0)
buf_on = st.sidebar.toggle("Auto LTP Buffer (ON/OFF)", True)
b_buf = st.sidebar.number_input("Buy Buffer (+):", 0.0, 15.0, 2.0, 0.5, disabled=not buf_on)
s_buf = st.sidebar.number_input("Sell Buffer (-):", 0.0, 15.0, 2.0, 0.5, disabled=not buf_on)
sl_on = st.sidebar.toggle("Hard Stop-Loss (ON/OFF)", True)
max_sl = st.sidebar.number_input("Max Stop-Loss (₹):", 500, 50000, 3500, 500, disabled=not sl_on)
lock_close = st.sidebar.toggle("75% Credit হলে Auto-Close", False)
exit3_on = st.sidebar.toggle("3-Stage Highest Profit Exit", True)
max_iv = st.sidebar.number_input("Max Safe IV:", 10.0, 35.0, 16.0, 0.5)
LOT = 65

for k, v in [("bull", None), ("bear", None), ("trades", {}), ("news", False)]:
    if k not in st.session_state: st.session_state[k] = v

st.title("🦋 NIFTY Strict 1:3:2 Ratio Guard + Free Paper & Dhan System")
st.session_state.news = st.checkbox("🚨 আজ বড় নিউজ / ইভেন্ট আছে — থাকলে টিক দিন")
if datetime.now().hour == 9: st.error("⏰ ১০:০০ AM-এর আগে হাই ভলাটিলিটি চলছে!")

def b76(F, K, T, iv, opt):
    if iv <= 0 or T <= 0 or F <= 0: return (0.5 if opt == "CE" else -0.5), 0.0, -10.0, 0.0
    v, sqT, disc = iv / 100.0, math.sqrt(T), math.exp(-0.065 * T)
    d1 = (math.log(F / K) + 0.5 * v * v * T) / (v * sqT)
    nd1, pdf = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0))), math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    d = disc * nd1 if opt == "CE" else disc * (nd1 - 1.0)
    return round(d, 3), round((disc * pdf) / (F * v * sqT), 5), round((-(F * disc * pdf * v) / (2.0 * sqT)) / 365.0, 2), round((F * disc * pdf * sqT) / 100.0, 2)

def get_oc():
    hdr = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"}
    s = requests.Session(); s.get("https://nseindia.com", headers=hdr, timeout=10)
    data = s.get("https://nseindia.com", headers=hdr, timeout=10).json()
    spot, exp = float(data["records"]["underlyingValue"]), data["records"]["expiryDates"][0]
    T = max((datetime.strptime(exp + " 15:30:00", "%d-%b-%Y %H:%M:%S") - datetime.now()).total_seconds() / 60.0, 5.0) / 525600.0
    items = [x for x in data["records"]["data"] if x.get("expiryDate") == exp]
    ai = min(items, key=lambda x: abs(float(x["strikePrice"]) - spot))
    F = float(ai["strikePrice"]) + float(ai.get("CE", {}).get("lastPrice", 0)) - float(ai.get("PE", {}).get("lastPrice", 0))
    rows = []
    for it in items:
        sp, c, p = float(it["strikePrice"]), it.get("CE", {}), it.get("PE", {})
        ci, pi = float(c.get("impliedVolatility", 13.5)), float(p.get("impliedVolatility", 13.5))
        cd, cg, ct, cv = b76(F, sp, T, ci, "CE"); pd_v, pg, pt, pv = b76(F, sp, T, pi, "PE")
        rows.append({"strike": sp, "ce_d": cd, "ce_g": cg, "ce_t": ct, "ce_v": cv, "ce_iv": ci, "ce_ltp": float(c.get("lastPrice", 0)), "pe_d": pd_v, "pe_g": pg, "pe_t": pt, "pe_v": pv, "pe_iv": pi, "pe_ltp": float(p.get("lastPrice", 0))})
    return spot, F, exp, pd.DataFrame(rows)

def enforce_132_ratio(df_in):
    l1, l2, l3 = int(df_in.iloc[0]["Lots"]), int(df_in.iloc[1]["Lots"]), int(df_in.iloc[2]["Lots"])
    valid_sets = min(l1 // 1, l2 // 3, l3 // 2)
    df_clean = df_in.copy()
    if valid_sets >= 1:
        df_clean.at[0, "Lots"], df_clean.at[1, "Lots"], df_clean.at[2, "Lots"] = 1 * valid_sets, 3 * valid_sets, 2 * valid_sets
    rejected = (l1 - 1 * valid_sets) + (l2 - 3 * valid_sets) + (l3 - 2 * valid_sets)
    return df_clean, valid_sets, rejected

def build(spot, df_oc, side):
    df100, atm, m = df_oc[df_oc["strike"] % 100 == 0].copy(), round(spot / 100.0) * 100.0, (int(mult) if mult_on else 1)
    s1, s2, s3 = (atm - 100, atm, atm + 200) if side == "BULLISH" else (atm + 100, atm, atm - 200)
    ot, px = ("CE", "ce") if side == "BULLISH" else ("PE", "pe")
    r1, r2, r3 = df100[df100["strike"] == s1].iloc[0], df100[df100["strike"] == s2].iloc[0], df100[df100["strike"] == s3].iloc[0]
    df = pd.DataFrame([
        {"Leg": f"[{side}] 1. ITM {ot} Buy", "Type": ot, "Strike": int(s1), "Side": "BUY", "Lots": 1*m, "Delta": r1[f"{px}_d"], "Gamma": r1[f"{px}_g"], "Theta": r1[f"{px}_t"], "Vega": r1[f"{px}_v"], "IV": r1[f"{px}_iv"], "LTP": r1[f"{px}_ltp"]},
        {"Leg": f"[{side}] 2. ATM {ot} Sell", "Type": ot, "Strike": int(s2), "Side": "SELL", "Lots": 3*m, "Delta": -r2[f"{px}_d"], "Gamma": -r2[f"{px}_g"], "Theta": -r2[f"{px}_t"], "Vega": -r2[f"{px}_v"], "IV": r2[f"{px}_iv"], "LTP": r2[f"{px}_ltp"]},
        {"Leg": f"[{side}] 3. OTM {ot} Buy", "Type": ot, "Strike": int(s3), "Side": "BUY", "Lots": 2*m, "Delta": r3[f"{px}_d"], "Gamma": r3[f"{px}_g"], "Theta": r3[f"{px}_t"], "Vega": r3[f"{px}_v"], "IV": r3[f"{px}_iv"], "LTP": r3[f"{px}_ltp"]},
    ])
    df["Order_Price"] = df.apply(lambda r: round(r["LTP"] + b_buf, 2) if (buf_on and r["Side"] == "BUY") else (max(0.05, round(r["LTP"] - s_buf, 2)) if buf_on else r["LTP"]), axis=1)
    nc_pts = ((df[df["Side"] == "SELL"]["Order_Price"] * df[df["Side"] == "SELL"]["Lots"]).sum() - (df[df["Side"] == "BUY"]["Order_Price"] * df[df["Side"] == "BUY"]["Lots"]).sum()) / m
    nc_rs, hp_pts = nc_pts * m * LOT, nc_pts + 100.0; hp_rs = hp_pts * m * LOT
    be = (s2 + hp_pts) if side == "BULLISH" else (s2 - hp_pts)
    alerts = [a for a in [f"Net Credit ({nc_pts:.1f}) < {min_cr}!" if nc_pts < min_cr else "", f"IV ({df['IV'].max():.1f}) > {max_iv}!" if df["IV"].max() > max_iv else ""] if a]
    return {"df": df, "peak": s2, "be": be, "s3": s3, "nc_pts": nc_pts, "nc_rs": nc_rs, "l75": nc_rs * 0.75, "hp": hp_rs, "loss": abs((200.0 - hp_pts) * m * LOT), "alerts": alerts}

def dhan_exec(legs_df, is_close=False):
    if "LIVE" in mode and cid and tok:
        dh = dhanhq(cid, tok)
        exps = dh.expiry_list(under_security_id=13, under_exchange_segment="IDX_I")["data"]
        ocd = dh.option_chain(under_security_id=13, under_exchange_segment="IDX_I", expiry=exps[0])["data"]["oc"]
        for _, r in legs_df.iterrows():
            sid = ocd[str(float(r["Strike"]))][r["Type"].lower()]["security_id"]
            txn = (dh.SELL if r["Side"]=="BUY" else dh.BUY) if is_close else (dh.BUY if r["Side"]=="BUY" else dh.SELL)
            dh.place_order(security_id=str(sid), exchange_segment=dh.NSE_FNO, transaction_type=txn, quantity=int(r["Lots"]*LOT), order_type=(dh.MARKET if is_close else dh.LIMIT), product_type=dh.MARGIN, price=(0 if is_close else float(r["Order_Price"])))

if st.button("🔄 Scan Live Option Chain"):
    try:
        spot, fut_p, exp_dt, odf = get_oc()
        st.subheader(f"📈 Spot: {spot:.2f} | Future: {fut_p:.2f} | Expiry: {exp_dt}")
        if st.session_state.news: st.error("🚨 ALERT: বড় নিউজ/ইভেন্ট টিক দেওয়া আছে!")
        st.session_state.bull, st.session_state.bear = build(spot, odf, "BULLISH"), build(spot, odf, "BEARISH")
    except Exception as e: st.error(f"আবার Scan চাপুন ({e})")

if st.session_state.bull and st.session_state.bear:
    c1, c2 = st.columns(2)
    for ui, sk, ttl in [(c1, "BULLISH", "📈 BULLISH (UP)"), (c2, "BEARISH", "📉 BEARISH (DOWN)")]:
        pk = st.session_state.bull if sk == "BULLISH" else st.session_state.bear
        with ui:
            st.markdown(f"### {ttl}")
            m1, m2, m3 = st.columns(3)
            m1.metric("Net Credit", f"₹{pk['nc_rs']:,.0f}", f"{pk['nc_pts']:.1f} pts"); m2.metric("75% Lock", f"₹{pk['l75']:,.0f}"); m3.metric("Highest Profit", f"₹{pk['hp']:,.0f}")
            st.info(f"🎯 Peak: `{int(pk['peak']-20)}-{int(pk['peak']+20)}` | Break-Even: `{int(pk['be'])}` | Max Loss (`{int(pk['s3'])}`): `-₹{pk['loss']:,.0f}`")
            cols = ["Leg", "Strike", "Side", "Lots", "Delta", "Gamma", "Theta", "Vega", "IV", "LTP", "Order_Price"]
            dis_cols = [c for c in cols if not ((c == "Lots" and not mult_on) or (c == "Order_Price" and not buf_on))]
            if len(dis_cols) == len(cols): st.dataframe(pk["df"][cols], use_container_width=True); rdf = pk["df"]
            else: rdf = st.data_editor(pk["df"][cols], disabled=dis_cols, key=f"e_{sk}", use_container_width=True)
            for a in pk["alerts"]: st.error(f"⚠️ {a}")
            if st.button(f"🚀 ORDER {sk} (Strict 1:3:2)", key=f"b_{sk}"):
                clean_df, v_sets, rej = enforce_132_ratio(rdf)
                if v_sets < 1: st.error("❌ লট সংখ্যা 1:3:2 অনুপাত পূর্ণ করেনি—অর্ডার বাতিল!"); continue
                if rej > 0: st.warning(f"⚠️ অনুপাত ঠিক রাখতে অতিরিক্ত {rej} লট অটো-রিজেক্ট করে নিখুঁত {v_sets}:{3*v_sets}:{2*v_sets} অর্ডার নেওয়া হয়েছে!")
                clean_df["Entry_LTP"], clean_df["Entry_IV"] = clean_df["Order_Price"], clean_df["IV"]; dhan_exec(clean_df, False)
                st.session_state.trades[sk] = {"df": clean_df, "peak": pk["peak"], "be": pk["be"], "hp": pk["hp"], "l75": pk["l75"], "locked": False, "max_p": 0.0}
                st.success(f"✅ {sk} ({v_sets}:{3*v_sets}:{2*v_sets}) অর্ডার সম্পন্ন!")

if st.session_state.trades:
    st.markdown("---")
    if st.button("🔄 Refresh Live P&L & Auto-Exit"):
        lsp, _, _, odf = get_oc()
        for sk in list(st.session_state.trades.keys()):
            tr, pnl = st.session_state.trades[sk], 0.0
            for _, p in tr["df"].iterrows():

                m = odf[odf["strike"] == p["Strike"]].iloc[0]
                cltp, civ = (m["ce_ltp"], m["ce_iv"]) if p["Type"] == "CE" else (m["pe_ltp"], m["pe_iv"])
                pnl += (cltp - p["Entry_LTP"]) * p["Lots"] * LOT * (1 if p["Side"] == "BUY" else -1)
                if abs(civ - p["Entry_IV"]) >= 2.5: st.warning(f"⚠️ [{sk}] {p['Leg']} IV স্পাইক!")
            tr["max_p"] = max(tr["max_p"], pnl)
            st.subheader(f"📌 {sk} | P&L: ₹{pnl:,.2f} | Spot: {lsp:.2f}")
            if pnl >= tr["l75"] and not tr["locked"]:
                tr["locked"] = True; st.success(f"🔒 [{sk}] 75% Credit (₹{tr['l75']:,.0f}) লক!")
                if lock_close: dhan_exec(tr["df"], True); st.session_state.trades.pop(sk, None); continue
            st1 = exit3_on and ((abs(lsp - tr["peak"]) <= 8.0) or (pnl >= tr["hp"] * 0.85))
            st2 = exit3_on and ((8.0 < abs(lsp - tr["peak"]) <= 18.0) and (tr["max_p"] >= tr["hp"] * 0.70))
            st3 = exit3_on and ((sk == "BULLISH" and lsp >= tr["be"] - 15.0) or (sk == "BEARISH" and lsp <= tr["be"] + 15.0))
            if st1 or st2 or st3: st.success(f"🎯 [{sk}] Auto-Exit!"); dhan_exec(tr["df"], True); st.session_state.trades.pop(sk, None); continue
            if sl_on and pnl <= -abs(max_sl): st.error(f"🛑 [{sk}] Stop-Loss Hit!"); dhan_exec(tr["df"], True); st.session_state.trades.pop(sk, None); continue
            if st.button(f"❌ Close {sk}", key=f"c_{sk}"): dhan_exec(tr["df"], True); st.session_state.trades.pop(sk, None)

