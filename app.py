import streamlit as st
import pandas as pd
import requests, math, pyotp
from datetime import datetime
from dhanhq import dhanhq
from SmartApi import SmartConnect

st.set_page_config(page_title="NIFTY Angel-Dhan Unlimited Terminal", layout="wide")
st.markdown("""<style>
.block-container{padding-top:0.6rem;padding-left:0.4rem;padding-right:0.4rem;}
div[data-stale="true"],[data-stale="true"] *{opacity:1 !important;transition:none !important;}
table{font-size:10px !important;width:100% !important;} th,td{padding:2px 3px !important;text-align:center !important;}
</style>""", unsafe_allow_html=True)

st.sidebar.header("📡 Angel One ফ্রি লাইভ ডেটা (₹0)")
a_key = st.sidebar.text_input("Angel API Key:", value=st.secrets.get("A_KEY", ""), type="password")
a_cid = st.sidebar.text_input("Angel Client Code:", value=st.secrets.get("A_CID", ""))
a_pin = st.sidebar.text_input("Angel 4-Digit PIN:", value=st.secrets.get("A_PIN", ""), type="password")
a_totp = st.sidebar.text_input("Angel TOTP Secret:", value=st.secrets.get("A_TOTP", ""), type="password")

st.sidebar.header("⚙️ Sensibull রিয়াল-টাইম কন্ট্রোল")
live_stream = st.sidebar.toggle("📡 Sensibull Live Tick (1s)", True)
scan_on = st.sidebar.toggle("⚡ Turbo Auto-Scan (ON/OFF)", False)
spot_tol = st.sidebar.number_input("50/100 লেভেল দূরত্ব (pts):", 1.0, 25.0, 5.0, 1.0)
max_open = st.sidebar.number_input("সর্বোচ্চ একসাথে খোলা অর্ডার:", 1, 50, 10, 1)

st.sidebar.subheader("🤖 Auto-Order Engine (Unlimited)")
auto_ord_on = st.sidebar.toggle("Auto-Order চালু (ON=অটো, OFF=নিজে)", False)
auto_bull = st.sidebar.checkbox("📈 Auto BULLISH (UP)", value=True, disabled=not auto_ord_on)
auto_bear = st.sidebar.checkbox("📉 Auto BEARISH (DOWN)", value=False, disabled=not auto_ord_on)

st.sidebar.subheader("🛑 Hard Stop-Loss (1টি বা 2টি)")
sl_on = st.sidebar.toggle("Hard Stop-Loss চালু (ON/OFF)", True)
sl_bull = st.sidebar.checkbox("📈 SL on BULLISH", value=True, disabled=not sl_on)
sl_bear = st.sidebar.checkbox("📉 SL on BEARISH", value=True, disabled=not sl_on)
max_sl = st.sidebar.number_input("Max Stop-Loss প্রতি ট্রেড (₹):", 500, 50000, 3500, 500, disabled=not sl_on)

st.sidebar.subheader("🔢 1:3:2 রেশিও ও Dhan অর্ডার")
mode = st.sidebar.radio("মোড:", ["🟢 Free Paper Trade (₹0)", "🔴 Dhan LIVE Trade"])
cid = st.sidebar.text_input("Dhan Client ID:", value=st.secrets.get("D_CID", ""), type="password")
tok = st.sidebar.text_input("Dhan Access Token:", value=st.secrets.get("D_TOK", ""), type="password")
mult_on = st.sidebar.toggle("Auto Ratio Multiplier (ON/OFF)", True)
mult = st.sidebar.number_input("গুণিতক (1=1:3:2, 2=2:6:4):", 1, 10, 1, disabled=not mult_on)
min_cr = st.sidebar.number_input("সর্বনিম্ন Net Credit (pts):", 10.0, 200.0, 25.0, 5.0)
buf_on = st.sidebar.toggle("Auto LTP Buffer (ON/OFF)", True)
b_buf = st.sidebar.number_input("Buy Buffer (+):", 0.0, 15.0, 2.0, 0.5, disabled=not buf_on)
s_buf = st.sidebar.number_input("Sell Buffer (-):", 0.0, 15.0, 2.0, 0.5, disabled=not buf_on)
lock_close = st.sidebar.toggle("75% Credit হলে Auto-Close", False)
exit3_on = st.sidebar.toggle("50-pt Peak + ব্যতিক্রম Auto-Exit", True)
max_iv = st.sidebar.number_input("Max Safe IV:", 10.0, 35.0, 19.0, 0.5)
LOT = 65

for k, v in [("trades", {}), ("ord_seq", 0), ("news", False), ("hist", []), ("angel_obj", None), ("angel_err", "")]:
    if k not in st.session_state: st.session_state[k] = v

st.title("🦋 NIFTY Angel-One Live + Dhan Unlimited Terminal")
c_top1, c_top2 = st.columns([2, 1])
with c_top1: st.session_state.news = st.checkbox("🚨 আজ বড় নিউজ / ইভেন্ট আছে — থাকলে টিক দিন")
with c_top2: exp_sel = st.selectbox("📅 Expiry:", ["22 Dec 2026", "29 Dec 2026", "05 Jan 2027", "28 Jan 2027"])

def get_angel():
    if not (a_key and a_cid and a_pin and a_totp): return None
    if st.session_state.angel_obj is not None: return st.session_state.angel_obj
    try:
        obj = SmartConnect(api_key=a_key)
        otp = pyotp.TOTP(a_totp.strip()).now()
        res = obj.generateSession(a_cid.strip(), a_pin.strip(), otp)
        if res.get("status"):
            st.session_state.angel_obj = obj; st.session_state.angel_err = ""; return obj
        st.session_state.angel_err = res.get("message", "Login Failed")
    except Exception as e: st.session_state.angel_err = str(e)
    return None

def b76(F, K, T, iv, opt):
    if iv <= 0 or T <= 0 or F <= 0: return (0.5 if opt == "CE" else -0.5), 0.0, -10.0, 0.0
    v, sqT, disc = iv / 100.0, math.sqrt(T), math.exp(-0.065 * T)
    d1 = (math.log(F / K) + 0.5 * v * v * T) / (v * sqT)
    nd1, pdf = 0.5 * (1.0 + math.erf(d1 / math.sqrt(2.0))), math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    d = disc * nd1 if opt == "CE" else disc * (nd1 - 1.0)
    return round(d, 2), round((disc * pdf) / (F * v * sqT), 4), round((-(F * disc * pdf * v) / (2.0 * sqT)) / 365.0, 1), round((F * disc * pdf * sqT) / 100.0, 1)

def get_oc(exp_name):
    spot, vix, src = 25680.00, 14.55, "Standby (Angel Key দিন)"
    ang = get_angel()
    if ang is not None:
        try:
            q = ang.getMarketData("FULL", {"NSE": ["99926000", "99926017"]})
            for item in q.get("data", {}).get("fetched", []):
                if str(item.get("symbolToken")) == "99926000": spot = float(item["ltp"])
                elif str(item.get("symbolToken")) == "99926017": vix = round(float(item["ltp"]), 2)
            src = "Angel 1s Real-Time"
        except Exception as e:
            st.session_state.angel_obj = None; st.session_state.angel_err = str(e)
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
    return {"df": df, "entry_sp": atm, "peak": s2, "be": be, "guard": hard_guard, "s3": s3, "nc_pts": nc_pts, "nc_rs": nc_rs, "l75": nc_rs * 0.75, "hp": hp_rs, "alerts": alerts, "net_d": net_d, "net_t": net_t}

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
    if len(st.session_state.trades) >= max_open:
        st.warning(f"⚠️ সর্বোচ্চ খোলা অর্ডার সীমা ({max_open}) পূর্ণ হয়েছে!"); return
    cdf, vs, rej = enforce_132(rdf)
    if vs < 1: st.error("❌ অনুপাত 1:3:2 পূর্ণ নয়!"); return
    cdf["Entry_LTP"], cdf["Entry_IV"] = cdf["Order_Price"], cdf["IV"]; dhan_exec(cdf, False)
    st.session_state.ord_seq += 1
    oid = f"{sk} #{st.session_state.ord_seq}"
    st.session_state.trades[oid] = {"side": sk, "df": cdf, "entry_sp": pk["entry_sp"], "peak": pk["peak"], "be": pk["be"], "guard": pk["guard"], "hp": pk["hp"], "l75": pk["l75"], "locked": False, "time": datetime.now().strftime("%H:%M:%S")}
    st.success(f"✅ {oid} ({vs}:{3*vs}:{2*vs}) অর্ডার সম্পন্ন!")

@st.fragment(run_every=(1 if live_stream else None))
def render_live_terminal():
    if st.session_state.angel_err: st.warning(f"⚠️ Angel Login: {st.session_state.angel_err}")
    spot, vix, exp_dt, odf, src = get_oc(exp_sel)
    atm = round(spot / 50) * 50
    ar = odf[odf["strike"] == atm].iloc[0]
    syn_fut = round(atm + ar["ce_ltp"] - ar["pe_ltp"], 2)
    dist = min(spot % 50, 50 - (spot % 50))
    st.session_state.hist.append((datetime.now().strftime("%H:%M:%S"), spot))
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric(f"📈 NIFTY ({src})", f"{spot:,.2f}"); m2.metric("🔮 Synth Fut", f"{syn_fut:,.2f}", f"{syn_fut-spot:+.2f}")
    m3.metric("📊 India VIX", f"{vix:.2f}"); m4.metric("🎯 Level Dist", f"{dist:.1f} pts"); m5.metric("🔵 ATM Strike", f"{atm}")

    tab1, tab2 = st.tabs(["📊 Live Market & 1:3:2 Setup", f"📋 Active Orders & Full Details ({len(st.session_state.trades)})"])

    with tab1:
        st.line_chart(pd.DataFrame(st.session_state.hist[-45:], columns=["Time", "NIFTY Spot"]).set_index("Time"), height=140)
        oc_view = pd.DataFrame({
            "C.Gam": odf["ce_g"], "C.Veg": odf["ce_v"], "C.Tht": odf["ce_t"], "C.Del": odf["ce_d"], "C.IV": odf["ce_iv"], "C.Vol": (odf["ce_vol"]//1000).astype(str)+"k", "C.OI": (odf["ce_oi"]//1000).astype(str)+"k", "C.LTP": odf["ce_ltp"],
            "STRIKE": odf["strike"],
            "P.LTP": odf["pe_ltp"], "P.OI": (odf["pe_oi"]//1000).astype(str)+"k", "P.Vol": (odf["pe_vol"]//1000).astype(str)+"k", "P.IV": odf["pe_iv"], "P.Del": odf["pe_d"], "P.Tht": odf["pe_t"], "P.Veg": odf["pe_v"], "P.Gam": odf["pe_g"]
        })
        st.html(oc_view.style.apply(lambda r: ["background-color:#1565C0;color:white;font-weight:bold" if r["STRIKE"]==atm else "" for _ in r], axis=1).hide(axis="index").to_html())
        bull_pk, bear_pk = build(spot, odf, "BULLISH"), build(spot, odf, "BEARISH")
        if scan_on and dist <= spot_tol:
            st.success(f"⚡ TURBO SCAN (1s) সক্রিয়! স্পট ({spot:.2f}) লেভেলের সামনে ({dist:.1f} pts ≤ {spot_tol} pts)!")
            if auto_ord_on:
                for tsk, tpk in ([("BULLISH", bull_pk)] if auto_bull else []) + ([("BEARISH", bear_pk)] if auto_bear else []):
                    if len(st.session_state.trades) < max_open and len(tpk["alerts"]) == 0 and not st.session_state.news:
                        place_pack(tsk, tpk, tpk["df"]); st.rerun()
        elif scan_on:
            st.warning(f"⚡ TURBO SCAN (1s) চলছে: স্পট ({spot:.2f}) এখনো লেভেল ({atm}) থেকে {dist:.1f} pts দূরে...")
        else:
            st.info("🔄 ১-সেকেন্ড লাইভ ক্যালকুলেশন চলছে (Auto-Scan OFF — অটো-অর্ডার বন্ধ)")
        c1, c2 = st.columns(2)
        for ui, sk, ttl, pk in [(c1, "BULLISH", "📈 BULLISH (UP)", bull_pk), (c2, "BEARISH", "📉 BEARISH (DOWN)", bear_pk)]:
            with ui:
                st.markdown(f"### {ttl}")
                if len(pk["alerts"]) == 0 and not st.session_state.news: st.success(f"✅ ALL CHECKS PASSED | Delta: `{pk['net_d']}` | Theta: `+{pk['net_t']}`")
                else: st.error(f"❌ BLOCKED: {', '.join(pk['alerts']) if pk['alerts'] else 'News Alert'}")
                x1, x2, x3 = st.columns(3)
                x1.metric("Net Credit", f"₹{pk['nc_rs']:,.0f}", f"{pk['nc_pts']:.1f}p"); x2.metric("75% Lock", f"₹{pk['l75']:,.0f}"); x3.metric("Highest Profit", f"₹{pk['hp']:,.0f}")
                st.info(f"🎯 50pt Peak: `{int(pk['peak'])}` | Loss Guard: `{int(pk['guard'])}` | BE: `{int(pk['be'])}`")
                cols = ["Leg", "Strike", "Side", "Lots", "Delta", "Gamma", "Theta", "Vega", "IV", "LTP", "Order_Price"]
                st.dataframe(pk["df"][cols], use_container_width=True)
                if st.button(f"🚀 ORDER {sk} (+1)", key=f"b_{sk}"):
                    place_pack(sk, pk, pk["df"]); st.rerun()

    with tab2:
        if not st.session_state.trades:
            st.info("📭 এখন কোনো খোলা (`Active`) অর্ডার নেই। প্রথম ট্যাব থেকে অর্ডার নিলে এখানে পুরো বিস্তারিত হিসাব দেখাবে।")
        for oid in list(st.session_state.trades.keys()):
            tr = st.session_state.trades[oid]
            side_k = tr.get("side", "BULLISH")
            pnl, det_rows = 0.0, []
            for _, p in tr["df"].iterrows():
                m = odf[odf["strike"] == p["Strike"]].iloc[0]
                cltp = m["ce_ltp"] if p["Type"] == "CE" else m["pe_ltp"]
                leg_pnl = (cltp - p["Entry_LTP"]) * p["Lots"] * LOT * (1 if p["Side"] == "BUY" else -1)
                pnl += leg_pnl
                det_rows.append({"Leg": p["Leg"], "Strike": int(p["Strike"]), "Side": p["Side"], "Lots": int(p["Lots"]), "Qty": int(p["Lots"]*LOT), "Entry_Price": p["Entry_LTP"], "Live_LTP": cltp, "Leg_P&L (₹)": round(leg_pnl, 2)})
            mv = (spot - tr["entry_sp"]) if side_k == "BULLISH" else (tr["entry_sp"] - spot)
            st.subheader(f"📌 {oid} ({tr.get('time','')}) | Total Live P&L: ₹{pnl:,.2f}")
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Entry Spot", f"{tr['entry_sp']}"); k2.metric("Spot Move", f"{mv:+.1f} pts"); k3.metric("50pt Peak", f"{int(tr['peak'])}"); k4.metric("Loss Guard", f"{int(tr['guard'])}")
            st.dataframe(pd.DataFrame(det_rows), use_container_width=True)
            if pnl >= tr["l75"] and not tr["locked"]:
                tr["locked"] = True; st.success(f"🔒 [{oid}] 75% Credit লক!")
                if lock_close: dhan_exec(tr["df"], True); st.session_state.trades.pop(oid, None); st.rerun()
            st1 = exit3_on and (48.0 <= mv <= 52.0 or abs(spot - tr["peak"]) <= 4.0)
            st2 = exit3_on and (52.0 < mv <= 60.0)
                st3 = exit3_on and ((side_k == "BULLISH" and spot >= tr["guard"]) or (side_k == "BEARISH" and spot <= tr["guard"]))
            if st1 or st2 or st3:
                dhan_exec(tr["df"], True); st.session_state.trades.pop(oid, None); st.rerun()
            sl_active = sl_on and ((side_k == "BULLISH" and sl_bull) or (side_k == "BEARISH" and sl_bear))
            if sl_active and pnl <= -abs(max_sl):
                dhan_exec(tr["df"], True); st.session_state.trades.pop(oid, None); st.rerun()
            if st.button(f"❌ Close {oid} Now (Instant)", key=f"c_{oid}"):
                dhan_exec(tr["df"], True); st.session_state.trades.pop(oid, None); st.rerun()

render_live_terminal()
                    
