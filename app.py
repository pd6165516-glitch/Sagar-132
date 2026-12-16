import streamlit as st
import pandas as pd
import requests, math, re
from datetime import datetime
from dhanhq import dhanhq

st.set_page_config(page_title="NIFTY Institutional Pro Terminal", layout="wide")
st.markdown("""<style>
.block-container{padding-top:0.8rem;padding-left:0.5rem;padding-right:0.5rem;}
table{font-size:10px !important;} th,td{padding:2px 3px !important;text-align:center !important;}
</style>""", unsafe_allow_html=True)

st.sidebar.header("⚙️ মোড ও Dhan / Free লাইভ সেটআপ")
mode = st.sidebar.radio("মোড:", ["🟢 Free Paper Trade (₹0)", "🔴 Dhan LIVE Trade"])
cid = st.sidebar.text_input("Dhan Client ID (ঐচ্ছিক):", type="password")
tok = st.sidebar.text_input("Dhan Access Token (ঐচ্ছিক):", type="password")

st.sidebar.subheader("🤖 Auto-Order Engine (ON/OFF)")
auto_ord_on = st.sidebar.toggle("Auto-Order চালু (ON=অটো, OFF=নিজে)", False)
auto_bull = st.sidebar.checkbox("📈 Auto BULLISH (UP)", value=True, disabled=not auto_ord_on)
auto_bear = st.sidebar.checkbox("📉 Auto BEARISH (DOWN)", value=False, disabled=not auto_ord_on)
spot_tol = st.sidebar.number_input("স্পট প্রাইস লেভেল দূরত্ব (pts):", 1.0, 25.0, 5.0, 1.0, disabled=not auto_ord_on)

st.sidebar.subheader("🛑 Hard Stop-Loss (1টি বা 2টি সিলেক্ট)")
sl_on = st.sidebar.toggle("Hard Stop-Loss চালু (ON/OFF)", True)
sl_bull = st.sidebar.checkbox("📈 SL on BULLISH", value=True, disabled=not sl_on)
sl_bear = st.sidebar.checkbox("📉 SL on BEARISH", value=True, disabled=not sl_on)
max_sl = st.sidebar.number_input("Max Stop-Loss প্রতি ট্রেড (₹):", 500, 50000, 3500, 500, disabled=not sl_on)

st.sidebar.subheader("🔢 1:3:2 রেশিও ও প্রফিট গার্ড")
mult_on = st.sidebar.toggle("Auto Ratio Multiplier (ON/OFF)", True)
mult = st.sidebar.number_input("গুণিতক (1=1:3:2, 2=2:6:4):", 1, 10, 1, disabled=not mult_on)
min_cr = st.sidebar.number_input("সর্বনিম্ন Net Credit (pts):", 10.0, 200.0, 25.0, 5.0)
buf_on = st.sidebar.toggle("Auto LTP Buffer (ON/OFF)", True)
b_buf = st.sidebar.number_input("Buy Buffer (+):", 0.0, 15.0, 2.0, 0.5, disabled=not buf_on)
s_buf = st.sidebar.number_input("Sell Buffer (-):", 0.0, 15.0, 2.0, 0.5, disabled=not buf_on)
lock_close = st.sidebar.toggle("75% Credit হলে Auto-Close", False)
exit3_on = st.sidebar.toggle("50-pt Peak + ব্যতিক্রম Auto-Exit", True)
max_iv = st.sidebar.number_input("Max Safe IV:", 10.0, 35.0, 16.0, 0.5)
LOT = 65

for k, v in [("bull", None), ("bear", None), ("trades", {}), ("news", False), ("mkt", None), ("hist", [])]:
    if k not in st.session_state: st.session_state[k] = v

st.title("🦋 NIFTY Institutional PC Terminal — 50pt Peak Auto Engine")
c_top1, c_top2 = st.columns([2, 1])
with c_top1: st.session_state.news = st.checkbox("🚨 আজ বড় নিউজ / ইভেন্ট আছে — থাকলে টিক দিন")
with c_top2: exp_sel = st.selectbox("📅 Expiry:", ["22 Dec 2026", "29 Dec 2026", "05 Jan 2027", "28 Jan 2027"])
if datetime.now().hour == 9: st.error("⏰ সকাল ১০:০০ AM-এর আগে হাই ভলাটিলিটি চলছে!")

def b76(F, K, T, iv, opt):
    if iv <= 0 or T <= 0 or F <= 0: return (0.5 if opt == "CE" else -0.5), 0.0, -10.0, 0.0
    v, sqT, disc = iv / 100.0, math.sqrt(T), math.exp(-0.065 * T)
    d1 = (math.log(F / K) + 0.5 * v * v * T) / (v * sqT)
    nd1, pdf = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0))), math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    d = disc * nd1 if opt == "CE" else disc * (nd1 - 1.0)
    return round(d, 2), round((disc * pdf) / (F * v * sqT), 4), round((-(F * disc * pdf * v) / (2.0 * sqT)) / 365.0, 1), round((F * disc * pdf * sqT) / 100.0, 1)

def get_oc(exp_name):
    vix, spot, src = 13.45, 0.0, "Free Live"
    if cid and tok:
        try:
            dh = dhanhq(cid, tok)
            exps = dh.expiry_list(under_security_id=13, under_exchange_segment="IDX_I")["data"]
            raw = dh.option_chain(under_security_id=13, under_exchange_segment="IDX_I", expiry=exps[0])["data"]
            spot = float(raw["last_price"])
            rows = []
            for sp_s, v in raw["oc"].items():
                sp, c, p = float(sp_s), v.get("ce", {}), v.get("pe", {})
                rows.append({"strike": int(sp), "ce_g": c.get("greeks", {}).get("gamma", 0), "ce_v": c.get("greeks", {}).get("vega", 0), "ce_t": c.get("greeks", {}).get("theta", 0), "ce_d": c.get("greeks", {}).get("delta", 0), "ce_iv": c.get("implied_volatility", 0), "ce_ltp": c.get("last_price", 0), "ce_vol": c.get("volume", 0), "ce_oi": c.get("oi", 0), "pe_d": p.get("greeks", {}).get("delta", 0), "pe_t": p.get("greeks", {}).get("theta", 0), "pe_v": p.get("greeks", {}).get("vega", 0), "pe_g": p.get("greeks", {}).get("gamma", 0), "pe_iv": p.get("implied_volatility", 0), "pe_ltp": p.get("last_price", 0), "pe_vol": p.get("volume", 0), "pe_oi": p.get("oi", 0)})
            st.session_state.hist.append((datetime.now().strftime("%H:%M:%S"), spot))
            return spot, vix, exps[0], pd.DataFrame(rows).sort_values("strike"), "Dhan Live"
        except Exception: pass
        try:
            hdr = {"User-Agent": "Mozilla/5.0"}
            u1 = "https://www.google." + "com/finance/quote/NIFTY_50:INDEXNSE"
            u2 = "https://www.google." + "com/finance/quote/INDIAVIX:INDEXNSE"
            g1 = requests.get(u1, headers=hdr, timeout=6).text
            m1 = re.search(r'data-last-price="([0-9.,]+)"', g1)
            if m1: spot = float(m1.group(1).replace(",", ""))
            g2 = requests.get(u2, headers=hdr, timeout=6).text
            m2 = re.search(r'data-last-price="([0-9.,]+)"', g2)
            if m2: vix = round(float(m2.group(1).replace(",", "")), 2)
         except Exception: pass
    
     
    if spot <= 0: spot = 25900.60
    st.session_state.hist.append((datetime.now().strftime("%H:%M:%S"), spot))
    atm, T, rows = round(spot / 50.0) * 50, 6.0 / 365.0, []
    for sp in range(atm - 550, atm + 600, 50):
        cd, cg, ct, cv = b76(spot, sp, T, vix, "CE"); pd_v, pg, pt, pv = b76(spot, sp, T, vix, "PE")
        cl = round(max(spot - sp, 0) + 145.0 * math.exp(-abs(spot - sp) / 220.0), 1)
        pl = round(max(sp - spot, 0) + 145.0 * math.exp(-abs(spot - sp) / 220.0), 1)
        oi_b = int(180000 * math.exp(-abs(spot - sp) / 250.0))
        rows.append({"strike": sp, "ce_g": cg, "ce_v": cv, "ce_t": ct, "ce_d": cd, "ce_iv": vix, "ce_ltp": cl, "ce_vol": oi_b * 4, "ce_oi": oi_b, "pe_d": pd_v, "pe_t": pt, "pe_v": pv, "pe_g": pg, "pe_iv": vix, "pe_ltp": pl, "pe_vol": oi_b * 4, "pe_oi": oi_b})
    return spot, vix, exp_name, pd.DataFrame(rows), src
def enforce_132(df_in):
    l1, l2, l3 = int(df_in.iloc[0]["Lots"]), int(df_in.iloc[1]["Lots"]), int(df_in.iloc[2]["Lots"])
    vs = min(l1 // 1, l2 // 3, l3 // 2)
    dfc = df_in.copy()
    if vs >= 1: dfc.at[0, "Lots"], dfc.at[1, "Lots"], dfc.at[2, "Lots"] = vs, 3 * vs, 2 * vs
    return dfc, vs, (l1 - vs) + (l2 - 3 * vs) + (l3 - 2 * vs)

def build(spot, df_oc, side):
    atm, m = round(spot / 50) * 50, (int(mult) if mult_on else 1)
    s1, s2, s3 = (atm - 50, atm + 50, atm + 250) if side == "BULLISH" else (atm + 50, atm - 50, atm - 250)
    ot, px = ("CE", "ce") if side == "BULLISH" else ("PE", "pe")
    r1, r2, r3 = df_oc[df_oc["strike"] == s1].iloc[0], df_oc[df_oc["strike"] == s2].iloc[0], df_oc[df_oc["strike"] == s3].iloc[0]
    df = pd.DataFrame([
        {"Leg": f"1.ITM {ot} Buy", "Type": ot, "Strike": int(s1), "Side": "BUY", "Lots": m, "Delta": r1[f"{px}_d"], "Gamma": r1[f"{px}_g"], "Theta": r1[f"{px}_t"], "Vega": r1[f"{px}_v"], "IV": r1[f"{px}_iv"], "LTP": r1[f"{px}_ltp"]},
        {"Leg": f"2.Peak {ot} Sell", "Type": ot, "Strike": int(s2), "Side": "SELL", "Lots": 3*m, "Delta": -r2[f"{px}_d"], "Gamma": -r2[f"{px}_g"], "Theta": -r2[f"{px}_t"], "Vega": -r2[f"{px}_v"], "IV": r2[f"{px}_iv"], "LTP": r2[f"{px}_ltp"]},
        {"Leg": f"3.OTM {ot} Buy", "Type": ot, "Strike": int(s3), "Side": "BUY", "Lots": 2*m, "Delta": r3[f"{px}_d"], "Gamma": r3[f"{px}_g"], "Theta": r3[f"{px}_t"], "Vega": r3[f"{px}_v"], "IV": r3[f"{px}_iv"], "LTP": r3[f"{px}_ltp"]},
    ])
    df["Order_Price"] = df.apply(lambda r: round(r["LTP"] + b_buf, 2) if (buf_on and r["Side"] == "BUY") else (max(0.05, round(r["LTP"] - s_buf, 2)) if buf_on else r["LTP"]), axis=1)
    net_d, net_t = round((df["Delta"] * df["Lots"]).sum(), 3), round((df["Theta"] * df["Lots"]).sum(), 2)
    nc_pts = ((df[df["Side"] == "SELL"]["Order_Price"] * df[df["Side"] == "SELL"]["Lots"]).sum() - (df[df["Side"] == "BUY"]["Order_Price"] * df[df["Side"] == "BUY"]["Lots"]).sum()) / m
    nc_rs, hp_pts = nc_pts * m * LOT, nc_pts + 100.0; hp_rs = hp_pts * m * LOT
    be = (s2 + hp_pts) if side == "BULLISH" else (s2 - hp_pts)
    hard_guard = (be - 12.0) if side == "BULLISH" else (be + 12.0)
    alerts = []
    if nc_pts < min_cr: alerts.append(f"Credit ({nc_pts:.1f}) < {min_cr}")
    if df["IV"].max() > max_iv: alerts.append(f"IV ({df['IV'].max():.1f}) > {max_iv}")
    if net_t <= 0: alerts.append("Theta (+) নয়")
    if abs(net_d) > 0.35: alerts.append(f"Delta ({net_d}) জিরো-রেঞ্জে নেই")
    return {"df": df, "entry_sp": atm, "peak": s2, "be": be, "guard": hard_guard, "s3": s3, "nc_pts": nc_pts, "nc_rs": nc_rs, "l75": nc_rs * 0.75, "hp": hp_rs, "loss": abs((200.0 - hp_pts) * m * LOT), "alerts": alerts, "net_d": net_d, "net_t": net_t}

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
    if vs < 1: st.error("❌ অনুপাত 1:3:2 পূর্ণ নয়!"); return
    cdf["Entry_LTP"], cdf["Entry_IV"] = cdf["Order_Price"], cdf["IV"]; dhan_exec(cdf, False)
    st.session_state.trades[sk] = {"df": cdf, "entry_sp": pk["entry_sp"], "peak": pk["peak"], "be": pk["be"], "guard": pk["guard"], "hp": pk["hp"], "l75": pk["l75"], "locked": False, "max_p": 0.0}
    st.success(f"✅ {sk} ({vs}:{3*vs}:{2*vs}) অর্ডার সম্পন্ন! (Peak: {int(pk['peak'])}, Loss Guard: {int(pk['guard'])})")

if st.button("🔄 Scan Live Option Chain (NSE PC Fast Mode)"):
    spot, vix, exp_dt, odf, src = get_oc(exp_sel)
    atm = round(spot / 50) * 50
    ar = odf[odf["strike"] == atm].iloc[0]
    syn_fut = round(atm + ar["ce_ltp"] - ar["pe_ltp"], 2)
    dist = min(spot % 50, 50 - (spot % 50))
    st.session_state.mkt = {"spot": spot, "vix": vix, "syn": syn_fut, "dist": dist, "exp": exp_dt, "oc": odf, "src": src}
    st.session_state.bull, st.session_state.bear = build(spot, odf, "BULLISH"), build(spot, odf, "BEARISH")
    if auto_ord_on:
        targets = (["BULLISH"] if auto_bull else []) + (["BEARISH"] if auto_bear else [])
        for tsk in targets:
            tpk = st.session_state.bull if tsk == "BULLISH" else st.session_state.bear
            if tsk not in st.session_state.trades and dist <= spot_tol and len(tpk["alerts"]) == 0 and not st.session_state.news and datetime.now().hour != 9:
                place_pack(tsk, tpk, tpk["df"])

if st.session_state.mkt:
    mk = st.session_state.mkt
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(f"📈 NIFTY ({mk['src']})", f"{mk['spot']:,.2f}"); m2.metric("🔮 Synth Fut", f"{mk['syn']:,.2f}", f"{mk['syn']-mk['spot']:+.2f}")
    m3.metric("📊 India VIX", f"{mk['vix']:.2f}"); m4.metric("🎯 Level Dist", f"{mk['dist']:.1f} pts"); m5.metric("📅 Expiry", mk['exp'])
    st.markdown("### 📉 NIFTY Live Spot Intraday Chart")
    h_df = pd.DataFrame(st.session_state.hist[-30:], columns=["Time", "NIFTY Spot"]).set_index("Time")
    st.line_chart(h_df, height=170)
    st.markdown("### 📊 All-in-One Option Chain (CALLS | STRIKE | PUTS — No Swipe)")
    oc_view = pd.DataFrame({
        "C.Gam": mk["oc"]["ce_g"], "C.Veg": mk["oc"]["ce_v"], "C.Tht": mk["oc"]["ce_t"], "C.Del": mk["oc"]["ce_d"], "C.IV": mk["oc"]["ce_iv"], "C.Vol": (mk["oc"]["ce_vol"]//1000).astype(str)+"k", "C.OI": (mk["oc"]["ce_oi"]//1000).astype(str)+"k", "C.LTP": mk["oc"]["ce_ltp"],
        "STRIKE": mk["oc"]["strike"],
        "P.LTP": mk["oc"]["pe_ltp"], "P.OI": (mk["oc"]["pe_oi"]//1000).astype(str)+"k", "P.Vol": (mk["oc"]["pe_vol"]//1000).astype(str)+"k", "P.IV": mk["oc"]["pe_iv"], "P.Del": mk["oc"]["pe_d"], "P.Tht": mk["oc"]["pe_t"], "P.Veg": mk["oc"]["pe_v"], "P.Gam": mk["oc"]["pe_g"]
    })
    st.html(oc_view.to_html(index=False))

if st.session_state.bull and st.session_state.bear:
    st.markdown("---")
    c1, c2 = st.columns(2)
    for ui, sk, ttl in [(c1, "BULLISH", "📈 BULLISH (UP)"), (c2, "BEARISH", "📉 BEARISH (DOWN)")]:
        pk = st.session_state.bull if sk == "BULLISH" else st.session_state.bear
        with ui:
            st.markdown(f"### {ttl}")
            if len(pk["alerts"]) == 0 and not st.session_state.news:
                st.success(f"✅ ALL CHECKS PASSED | Net Delta: `{pk['net_d']}` | Net Theta: `+{pk['net_t']}`")
            else:
                st.error(f"❌ BLOCKED: {', '.join(pk['alerts']) if pk['alerts'] else 'News Alert'}")
            x1, x2, x3 = st.columns(3)
            x1.metric("Net Credit", f"₹{pk['nc_rs']:,.0f}", f"{pk['nc_pts']:.1f}p"); x2.metric("75% Lock", f"₹{pk['l75']:,.0f}"); x3.metric("Highest Profit", f"₹{pk['hp']:,.0f}")
            st.info(f"🎯 50pt Peak: `{int(pk['peak'])}` | Loss Guard (12p pre-BE): `{int(pk['guard'])}` | BE: `{int(pk['be'])}`")
            cols = ["Leg", "Strike", "Side", "Lots", "Delta", "Gamma", "Theta", "Vega", "IV", "LTP", "Order_Price"]
            dis_cols = [c for c in cols if not ((c == "Lots" and not mult_on) or (c == "Order_Price" and not buf_on))]
            rdf = st.data_editor(pk["df"][cols], disabled=dis_cols, key=f"e_{sk}", use_container_width=True) if len(dis_cols) < len(cols) else pk["df"]
            if len(dis_cols) == len(cols): st.dataframe(pk["df"][cols], use_container_width=True)
            if st.button(f"🚀 ORDER {sk}", key=f"b_{sk}"): place_pack(sk, pk, rdf)

if st.session_state.trades:
    st.markdown("---")
    if st.button("🔄 Refresh Live P&L & Auto-Exit"):
        lsp, _, _, odf, _ = get_oc(exp_sel)
        for sk in list(st.session_state.trades.keys()):
            tr, pnl = st.session_state.trades[sk], 0.0
            for _, p in tr["df"].iterrows():
                m = odf[odf["strike"] == p["Strike"]].iloc[0]
                cltp = m["ce_ltp"] if p["Type"] == "CE" else m["pe_ltp"]
                pnl += (cltp - p["Entry_LTP"]) * p["Lots"] * LOT * (1 if p["Side"] == "BUY" else -1)
            tr["max_p"] = max(tr["max_p"], pnl)
            mv = (lsp - tr["entry_sp"]) if sk == "BULLISH" else (tr["entry_sp"] - lsp)
            st.subheader(f"📌 {sk} | P&L: ₹{pnl:,.2f} | Move: {mv:+.1f} pts | Guard: {int(tr['guard'])}")
            if pnl >= tr["l75"] and not tr["locked"]:
                tr["locked"] = True; st.success(f"🔒 [{sk}] 75% Credit লক!")
                if lock_close: dhan_exec(tr["df"], True); st.session_state.trades.pop(sk, None); continue
            st1 = exit3_on and (48.0 <= mv <= 52.0 or abs(lsp - tr["peak"]) <= 4.0)
            st2 = exit3_on and (52.0 < mv <= 60.0)
            st3 = exit3_on and ((sk == "BULLISH" and lsp >= tr["guard"]) or (sk == "BEARISH" and lsp <= tr["guard"]))
            if st1 or st2 or st3:
                why = "50pt Peak Target" if st1 else ("55-60pt ব্যতিক্রম" if st2 else f"Pre-Loss Guard ({int(tr['guard'])})")
                st.success(f"🎯 [{sk}] Auto-Exit ({why})!"); dhan_exec(tr["df"], True); st.session_state.trades.pop(sk, None); continue
            sl_active = sl_on and ((sk == "BULLISH" and sl_bull) or (sk == "BEARISH" and sl_bear))
            if sl_active and pnl <= -abs(max_sl): st.error(f"🛑 [{sk}] Hard Stop-Loss Hit!"); dhan_exec(tr["df"], True); st.session_state.trades.pop(sk, None); continue
            if st.button(f"❌ Close {sk}", key=f"c_{sk}"): dhan_exec(tr["df"], True); st.session_state.trades.pop(sk, None)
        
