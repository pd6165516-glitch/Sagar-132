import streamlit as st
import pandas as pd
import requests, math
from datetime import datetime
from dhanhq import dhanhq

st.set_page_config(page_title="NIFTY Full Auto 1:3:2 Pro", layout="wide")
st.sidebar.header("⚙️ মোড ও 100% অটো-অর্ডার")
mode = st.sidebar.radio("মোড:", ["🟢 Free Paper Trade (₹0)", "🔴 Dhan LIVE Trade"])
cid = st.sidebar.text_input("Dhan Client ID:", type="password")
tok = st.sidebar.text_input("Dhan Access Token:", type="password")

st.sidebar.subheader("🤖 Auto-Order Engine (ON/OFF)")
auto_ord_on = st.sidebar.toggle("Auto-Order চালু (ON=সব মিললে অটো, OFF=নিজে)", False)
auto_dir = st.sidebar.radio("Auto-Order কোন দিকে নেবে?", ["📈 BULLISH (UP)", "📉 BEARISH (DOWN)"], disabled=not auto_ord_on)
spot_tol = st.sidebar.number_input("স্পট প্রাইস লেভেল দূরত্ব (pts):", 1.0, 25.0, 10.0, 1.0, disabled=not auto_ord_on)

st.sidebar.subheader("🔢 1:3:2 রেশিও ও রিস্ক গার্ড")
mult_on = st.sidebar.toggle("Auto Ratio Multiplier (ON/OFF)", True)
mult = st.sidebar.number_input("গুণিতক (1=1:3:2, 2=2:6:4):", 1, 10, 1, disabled=not mult_on)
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

st.title("🦋 NIFTY 100% Auto-Order & 3-Stage Auto-Exit System")
st.session_state.news = st.checkbox("🚨 আজ বড় নিউজ / ইভেন্ট আছে — থাকলে টিক দিন")
if datetime.now().hour == 9: st.error("⏰ সকাল ১০:০০ AM-এর আগে হাই ভলাটিলিটি চলছে!")

def b76(F, K, T, iv, opt):
    if iv <= 0 or T <= 0 or F <= 0: return (0.5 if opt == "CE" else -0.5), 0.0, -10.0, 0.0
    v, sqT, disc = iv / 100.0, math.sqrt(T), math.exp(-0.065 * T)
    d1 = (math.log(F / K) + 0.5 * v * v * T) / (v * sqT)
    nd1, pdf = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0))), math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    d = disc * nd1 if opt == "CE" else disc * (nd1 - 1.0)
    return round(d, 3), round((disc * pdf) / (F * v * sqT), 5), round((-(F * disc * pdf * v) / (2.0 * sqT)) / 365.0, 2), round((F * disc * pdf * sqT) / 100.0, 2)

def get_oc():
    if cid and tok:
        dh = dhanhq(cid, tok)
        exps = dh.expiry_list(under_security_id=13, under_exchange_segment="IDX_I")["data"]
        raw = dh.option_chain(under_security_id=13, under_exchange_segment="IDX_I", expiry=exps[0])["data"]
        spot = float(raw["last_price"])
        rows = []
        for sp_s, v in raw["oc"].items():
            sp, c, p = float(sp_s), v.get("ce", {}), v.get("pe", {})
            rows.append({"strike": sp, "ce_d": c.get("greeks", {}).get("delta", 0), "ce_g": c.get("greeks", {}).get("gamma", 0), "ce_t": c.get("greeks", {}).get("theta", 0), "ce_v": c.get("greeks", {}).get("vega", 0), "ce_iv": c.get("implied_volatility", 0), "ce_ltp": c.get("last_price", 0), "pe_d": p.get("greeks", {}).get("delta", 0), "pe_g": p.get("greeks", {}).get("gamma", 0), "pe_t": p.get("greeks", {}).get("theta", 0), "pe_v": p.get("greeks", {}).get("vega", 0), "pe_iv": p.get("implied_volatility", 0), "pe_ltp": p.get("last_price", 0)})
        return spot, spot, exps[0], pd.DataFrame(rows)
    spot = 0.0
    for u in ["https://yahoo.com", "https://yahoo.com"]:
        try:
            r = requests.get(u, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}, timeout=6)
            if r.status_code == 200 and r.text.strip().startswith("{"):
                spot = float(r.json()["chart"]["result"][0]["meta"]["regularMarketPrice"])
                break
        except Exception: pass
    if spot <= 0: spot = 24750.0
    atm, T, rows = round(spot / 100.0) * 100.0, 5.0 / 365.0, []
    for sp in range(int(atm - 600), int(atm + 700), 100):
        cd, cg, ct, cv = b76(spot, sp, T, 13.5, "CE"); pd_v, pg, pt, pv = b76(spot, sp, T, 13.5, "PE")
        cl = round(max(spot - sp, 0) + 145.0 * math.exp(-abs(spot - sp) / 220.0), 2)
        pl = round(max(sp - spot, 0) + 145.0 * math.exp(-abs(spot - sp) / 220.0), 2)
        rows.append({"strike": float(sp), "ce_d": cd, "ce_g": cg, "ce_t": ct, "ce_v": cv, "ce_iv": 13.5, "ce_ltp": cl, "pe_d": pd_v, "pe_g": pg, "pe_t": pt, "pe_v": pv, "pe_iv": 13.5, "pe_ltp": pl})
    return spot, spot, "Current-Week", pd.DataFrame(rows)
    def enforce_132(df_in):
        l1, l2, l3 = int(df_in.iloc[0]["Lots"]), int(df_in.iloc[1]["Lots"]), int(df_in.iloc[2]["Lots"])
        vs = min(l1 // 1, l2 // 3, l3 // 2)
        dfc = df_in.copy()
        if vs >= 1: dfc.at[0, "Lots"], dfc.at[1, "Lots"], dfc.at[2, "Lots"] = vs, 3 * vs, 2 * vs
        return dfc, vs, (l1 - vs) + (l2 - 3 * vs) + (l3 - 2 * vs)

def build(spot, df_oc, side):
    df100, atm, m = df_oc[df_oc["strike"] % 100 == 0].copy(), round(spot / 100.0) * 100.0, (int(mult) if mult_on else 1)
    s1, s2, s3 = (atm - 100, atm, atm + 200) if side == "BULLISH" else (atm + 100, atm, atm - 200)
    ot, px = ("CE", "ce") if side == "BULLISH" else ("PE", "pe")
    r1, r2, r3 = df100[df100["strike"] == s1].iloc[0], df100[df100["strike"] == s2].iloc[0], df100[df100["strike"] == s3].iloc[0]
    df = pd.DataFrame([
        {"Leg": f"[{side}] 1. ITM {ot} Buy", "Type": ot, "Strike": int(s1), "Side": "BUY", "Lots": m, "Delta": r1[f"{px}_d"], "Gamma": r1[f"{px}_g"], "Theta": r1[f"{px}_t"], "Vega": r1[f"{px}_v"], "IV": r1[f"{px}_iv"], "LTP": r1[f"{px}_ltp"]},
        {"Leg": f"[{side}] 2. ATM {ot} Sell", "Type": ot, "Strike": int(s2), "Side": "SELL", "Lots": 3*m, "Delta": -r2[f"{px}_d"], "Gamma": -r2[f"{px}_g"], "Theta": -r2[f"{px}_t"], "Vega": -r2[f"{px}_v"], "IV": r2[f"{px}_iv"], "LTP": r2[f"{px}_ltp"]},
        {"Leg": f"[{side}] 3. OTM {ot} Buy", "Type": ot, "Strike": int(s3), "Side": "BUY", "Lots": 2*m, "Delta": r3[f"{px}_d"], "Gamma": r3[f"{px}_g"], "Theta": r3[f"{px}_t"], "Vega": r3[f"{px}_v"], "IV": r3[f"{px}_iv"], "LTP": r3[f"{px}_ltp"]},
    ])
    df["Order_Price"] = df.apply(lambda r: round(r["LTP"] + b_buf, 2) if (buf_on and r["Side"] == "BUY") else (max(0.05, round(r["LTP"] - s_buf, 2)) if buf_on else r["LTP"]), axis=1)
    nc_pts = ((df[df["Side"] == "SELL"]["Order_Price"] * df[df["Side"] == "SELL"]["Lots"]).sum() - (df[df["Side"] == "BUY"]["Order_Price"] * df[df["Side"] == "BUY"]["Lots"]).sum()) / m
    nc_rs, hp_pts = nc_pts * m * LOT, nc_pts + 100.0; hp_rs = hp_pts * m * LOT
    be = (s2 + hp_pts) if side == "BULLISH" else (s2 - hp_pts)
    alerts = []
    if nc_pts < min_cr: alerts.append(f"Net Credit ({nc_pts:.1f}) < {min_cr}!")
    if df["IV"].max() > max_iv: alerts.append(f"IV ({df['IV'].max():.1f}) > {max_iv}!")
    if (df["Theta"] * df["Lots"]).sum() <= 0: alerts.append("Net Theta (+) নয়!")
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

def place_pack(sk, pk, rdf):
    cdf, vs, rej = enforce_132(rdf)
    if vs < 1: st.error("❌ অনুপাত 1:3:2 পূর্ণ নয়—অর্ডার বাতিল!"); return
    if rej > 0: st.warning(f"⚠️ অতিরিক্ত {rej} লট রিজেক্ট করে নিখুঁত {vs}:{3*vs}:{2*vs} অর্ডার নেওয়া হয়েছে!")
    cdf["Entry_LTP"], cdf["Entry_IV"] = cdf["Order_Price"], cdf["IV"]; dhan_exec(cdf, False)
    st.session_state.trades[sk] = {"df": cdf, "peak": pk["peak"], "be": pk["be"], "hp": pk["hp"], "l75": pk["l75"], "locked": False, "max_p": 0.0}
    st.success(f"✅ {sk} ({vs}:{3*vs}:{2*vs}) অর্ডার সম্পন্ন!")

if st.button("🔄 Scan Live Option Chain"):
    spot, fut_p, exp_dt, odf = get_oc()
    dist = min(spot % 50, 50 - (spot % 50))
    st.subheader(f"📈 Spot: {spot:.2f} | 50/100 দূরত্ব: {dist:.1f} pts | Expiry: {exp_dt}")
    if st.session_state.news: st.error("🚨 ALERT: বড় নিউজ/ইভেন্ট টিক দেওয়া আছে!")
    st.session_state.bull, st.session_state.bear = build(spot, odf, "BULLISH"), build(spot, odf, "BEARISH")
    if auto_ord_on:
        tsk = "BULLISH" if "BULLISH" in auto_dir else "BEARISH"
        tpk = st.session_state.bull if tsk == "BULLISH" else st.session_state.bear
        if tsk not in st.session_state.trades:
            if dist <= spot_tol and len(tpk["alerts"]) == 0 and not st.session_state.news and datetime.now().hour != 9:
                st.info(f"🤖 Auto-Order শর্ত ১০০% মিলেছে! {tsk} স্বয়ংক্রিয়ভাবে অর্ডার হচ্ছে...")
                place_pack(tsk, tpk, tpk["df"])
            else:
                st.warning(f"🛑 Auto-Order স্থগিত: সব শর্ত মিলেনি (দূরত্ব: {dist:.1f} pts, অ্যালার্ট: {len(tpk['alerts'])})!")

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
            if st.button(f"🚀 ORDER {sk} (Manual Click)", key=f"b_{sk}"): place_pack(sk, pk, rdf)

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
    
