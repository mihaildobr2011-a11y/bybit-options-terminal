"""Опционный терминал Bybit: конструктор позиции, греки, тепловая карта, цепочка опционов,
волатильность и сигнал «стрэддл на затишье». Запуск: streamlit run app/main.py"""
from __future__ import annotations

import math
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bybit  # noqa: E402
import strategy as stg  # noqa: E402
from pricing import greeks  # noqa: E402

MSK = timezone(timedelta(hours=3))
GREEN, RED, GOLD, BLUE, GREY = "#26c281", "#ef4f5c", "#f2b33d", "#5b8def", "#8a93a3"

st.set_page_config(page_title="Опционный терминал Bybit", page_icon="🎯", layout="wide")


# ---------------------------------------------------------------- данные (с кешем)
@st.cache_data(ttl=15, show_spinner=False)
def load_chain(coin):
    return bybit.option_tickers(coin)


@st.cache_data(ttl=600, show_spinner=False)
def load_insts(coin):
    return bybit.instruments(coin)


@st.cache_data(ttl=3600, show_spinner=False)
def load_candles(coin):
    return bybit.daily_candles(coin)


def fmt(v, money=True):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    a = abs(v)
    s = f"{v:,.0f}" if a >= 1000 else f"{v:,.2f}" if a >= 1 else f"{v:,.4f}" if a >= 0.01 else f"{v:,.6f}"
    s = s.replace(",", " ")
    if money:
        return f"−${s[1:]}" if s.startswith("-") else f"${s}"
    return s


def when(ms):
    return datetime.fromtimestamp(ms / 1000, MSK).strftime("%d.%m.%Y %H:%M МСК")


def explain(text):
    with st.expander("ℹ️ Что это и как читать", expanded=False):
        st.markdown(text)


# ---------------------------------------------------------------- боковая панель
st.sidebar.title("🎯 Опционный терминал")
coin = st.sidebar.selectbox("Монета", bybit.COINS, help="Опционы на Bybit есть для этих монет (расчёт в USDT).")
try:
    with st.spinner("Загружаю данные Bybit…"):
        chain_all = load_chain(coin)
        insts = load_insts(coin)
        candles = load_candles(coin)
except bybit.BybitError as e:
    st.error(f"Не получилось получить данные с Bybit: {e}. Проверьте интернет (может понадобиться VPN) и обновите страницу.")
    st.stop()

now_ms = int(time.time() * 1000)
exps = [(c, d, q) for c, d, q in bybit.expiries(insts) if d > now_ms]
if not exps or not chain_all:
    st.error("Bybit не вернул опционы для этой монеты. Попробуйте другую монету или обновите страницу.")
    st.stop()
labels = [f"{c} · {(d - now_ms) / bybit.DAY_MS:.1f} дн." for c, d, q in exps]
default = min(range(len(exps)), key=lambda i: abs((exps[i][1] - now_ms) / bybit.DAY_MS - 14))
ei = st.sidebar.selectbox("Дата экспирации", range(len(exps)), index=default, format_func=lambda i: labels[i],
                          help="Когда опцион «сгорает» и рассчитывается по цене монеты. «дн.» — сколько дней осталось.")
code, expiry_ms, min_qty = exps[ei]
chain = [r for r in chain_all if r["code"] == code]
spot = next((r["index"] for r in chain if r["index"]), None) or candles[-1][4]
under = next((r["under"] for r in chain if r["under"]), spot)
if st.sidebar.button("🔄 Обновить цены", width="stretch"):
    load_chain.clear()
    st.rerun()
st.sidebar.caption(f"Цены обновляются раз в 15 секунд при любом действии. Экспирация: {when(expiry_ms)}.")
st.sidebar.markdown("---")
st.sidebar.markdown(
    "**Словарик**\n\n"
    "- **Колл (C)** — право купить монету по цене страйка. Растёт, когда монета дорожает.\n"
    "- **Пут (P)** — право продать по страйку. Растёт, когда монета дешевеет.\n"
    "- **Страйк** — цена, от которой считается выплата.\n"
    "- **Премия** — сколько стоит опцион. Купил — это твой максимальный убыток.\n"
    "- **IV** — какую волатильность «закладывает» рынок в цену. Выше IV — дороже опционы.\n"
    "- **Стрэддл** — колл + пут на одном страйке: заработок на сильном движении в любую сторону.\n"
    "- **Стрэнгл** — то же, но страйки дальше от цены: дешевле, но нужно движение сильнее.")

# ---------------------------------------------------------------- шапка
rv_c, z_c = stg.vol_state(candles)
z_now = float(z_c[-1]) if len(z_c) else float("nan")
atm = min((r for r in chain if r["type"] == "C"), key=lambda r: abs(r["strike"] - under), default=None)
c1, c2, c3, c4 = st.columns(4)
c1.metric(f"{coin} сейчас", fmt(spot), help="Индексная цена монеты на Bybit")
c2.metric("IV у цены", f"{atm['iv'] * 100:.1f}%" if atm else "—",
          help="Волатильность, заложенная в опционы ближе всего к текущей цене, для выбранной даты")
c3.metric("Реальная волат. 7 дн.", f"{rv_c[-1] * 100:.0f}%" if not math.isnan(rv_c[-1]) else "—",
          help="Насколько сильно монета реально ходила за неделю, в годовых процентах — сравнимо с IV")
c4.metric("Z-score волатильности", f"{z_now:+.2f}" if not math.isnan(z_now) else "—",
          help="Ниже −1 — рынок необычно тихий (затишье), выше +1 — необычно бурный")
st.markdown(f"**Состояние рынка {coin}:** {stg.z_word(z_now)} · экспирация **{code}** — {when(expiry_ms)}")

if "legs" not in st.session_state:
    st.session_state.legs = []
legs = st.session_state.legs

tabs = st.tabs(["🧮 Конструктор позиции", "📐 Греки", "🌡 Тепловая карта", "📋 Цепочка опционов",
                "🌊 Волатильность и сигнал", "📖 Как пользоваться"])

# ---------------------------------------------------------------- 1. конструктор
with tabs[0]:
    left, right = st.columns([1, 2.4])
    with left:
        st.subheader("Создать позицию")
        st.caption("Это симулятор: ничего не покупает, только считает. Купить можно потом вручную на Bybit.")
        qty = st.number_input("Объём, монет", min_value=float(min_qty), value=float(min_qty), step=float(min_qty),
                              help=f"Минимум на Bybit для {coin}: {min_qty:g}")
        st.markdown("**Готовые стратегии** (на выбранную дату):")
        b1, b2 = st.columns(2)
        presets = {"long_straddle": b1.button("Купить стрэддл", width="stretch"),
                   "long_strangle": b2.button("Купить стрэнгл", width="stretch"),
                   "short_straddle": b1.button("Продать стрэддл", width="stretch"),
                   "short_strangle": b2.button("Продать стрэнгл", width="stretch")}
        for name, pressed in presets.items():
            if pressed:
                new = stg.preset(name, chain, under, expiry_ms, qty)
                if new:
                    st.session_state.legs = legs = new
                else:
                    st.warning("Для этой даты не нашлось подходящих опционов с ценами.")
        st.markdown("**Или добавить опцион вручную:**")
        strikes = sorted({r["strike"] for r in chain})
        si = min(range(len(strikes)), key=lambda i: abs(strikes[i] - under))
        k = st.selectbox("Страйк", strikes, index=si, format_func=lambda v: fmt(v, False))
        m1, m2 = st.columns(2)
        kind = m1.radio("Тип", ["C", "P"], format_func=lambda v: "Колл" if v == "C" else "Пут", horizontal=True)
        side = m2.radio("Действие", [1, -1], format_func=lambda v: "Купить" if v > 0 else "Продать",
                        horizontal=True)
        row = next((r for r in chain if r["strike"] == k and r["type"] == kind), None)
        if row:
            st.caption(f"`{row['symbol']}` · купить {fmt(row['ask'])} · продать {fmt(row['bid'])} · "
                       f"IV {row['iv'] * 100:.1f}% · дельта {row['delta']:+.2f}".replace("$", "\\$"))
        a1, a2 = st.columns(2)
        if a1.button("➕ Добавить", type="primary", width="stretch", disabled=row is None):
            legs.append(stg.make_leg(row, side, qty, expiry_ms, under))
        if a2.button("🗑 Очистить всё", width="stretch"):
            st.session_state.legs = legs = []
        if legs:
            st.markdown("**Убрать ногу:**")
            for i, lg in enumerate(list(legs)):
                if st.button(f"✖ {'Купить' if lg['side'] > 0 else 'Продать'} {lg['qty']:g} {lg['symbol']}",
                             key=f"del{i}", width="stretch"):
                    legs.pop(i)
                    st.rerun()

    with right:
        if not legs:
            st.info("👈 Нажмите «Купить стрэддл» или добавьте опционы вручную — здесь появится график прибыли.")
        else:
            days_left = max(0.0, (stg.first_expiry(legs) - now_ms) / bybit.DAY_MS)
            r1, r2, r3 = st.columns(3)
            days_ahead = r1.slider("Сдвиг времени, дней вперёд", 0.0, float(round(days_left, 1)), 0.0, 0.5,
                                   help="Зелёная линия покажет, сколько будет стоить позиция через столько дней")
            iv_shift = r2.slider("Изменение IV, пунктов", -50, 100, 0, 1,
                                 help="Что будет, если опционы подешевеют (минус) или подорожают (плюс)") / 100
            width = r3.slider("Диапазон цены, ±%", 5, 60, 20, 1)
            grid = np.linspace(under * (1 - width / 100), under * (1 + width / 100), 301)
            sim, exp = stg.curves(legs, grid, now_ms, days_ahead, iv_shift)
            bes = stg.breakevens(grid, exp)
            fig = go.Figure()
            fig.add_hrect(y0=0, y1=max(1, float(max(sim.max(), exp.max()))) * 1.1, fillcolor=GREEN, opacity=0.05,
                          line_width=0)
            fig.add_hrect(y0=min(-1, float(min(sim.min(), exp.min()))) * 1.1, y1=0, fillcolor=RED, opacity=0.05,
                          line_width=0)
            fig.add_scatter(x=grid, y=sim, name=f"Симуляция (через {days_ahead:g} дн.)", line=dict(color=GREEN, width=3),
                            hovertemplate="цена %{x:,.2f}<br>прибыль $%{y:,.2f}<extra></extra>")
            fig.add_scatter(x=grid, y=exp, name="На экспирации", line=dict(color=RED, width=3),
                            hovertemplate="цена %{x:,.2f}<br>прибыль $%{y:,.2f}<extra></extra>")
            fig.add_vline(x=under, line=dict(color=GREY, dash="dash"), annotation_text=f"сейчас {fmt(under)}")
            for be in bes:
                fig.add_vline(x=be, line=dict(color=GOLD, dash="dot"), annotation_text=f"безубыток {fmt(be)}",
                              annotation_position="bottom")
            fig.add_hline(y=0, line=dict(color=GREY, width=1))
            fig.update_layout(height=470, margin=dict(l=10, r=10, t=30, b=10), hovermode="x unified",
                              legend=dict(orientation="h", y=1.08), xaxis_title=f"Цена {coin}",
                              yaxis_title="Прибыль / убыток, $")
            st.plotly_chart(fig, width="stretch")

            paid = stg.cost(legs)
            lo_, hi_ = stg.max_loss_profit(legs, np.linspace(under * 0.2, under * 3, 800))
            g = stg.total_greeks(legs, under, now_ms + days_ahead * bybit.DAY_MS, iv_shift)
            q1, q2, q3 = st.columns(3)
            q1.metric("Вложено" if paid >= 0 else "Получено премии", fmt(abs(paid)))
            q2.metric("Макс. убыток", fmt(lo_) if lo_ > -abs(paid) * 50 else "∞",
                      help="На экспирации. ∞ — убыток не ограничен (у проданных опционов)")
            q3.metric("Макс. прибыль", fmt(hi_) if hi_ is not None else "∞",
                      help="∞ — без ограничения: чем дальше уйдёт цена, тем больше прибыль")
            if bes:
                st.markdown("**Безубыток на экспирации:** " + " и ".join(f"**{fmt(b, False)}**" for b in bes)
                            + f" (сейчас {fmt(under, False)}) — за этими ценами позиция в плюсе.")
            g1, g2, g3, g4 = st.columns(4)
            g1.metric("Дельта", f"{g['delta']:+.4f}", help="≈0 — позиции всё равно, куда пойдёт цена, важно лишь движение")
            g2.metric("Гамма", f"{g['gamma']:+.6f}", help="Плюс — с каждым движением позиция «подстраивается» в твою пользу")
            g3.metric("Вега", f"{fmt(g['vega'])}", help="Сколько $ даст рост IV на 1 пункт")
            g4.metric("Тета, в день", f"{fmt(g['theta'])}", help="Сколько $ в день съедает время (минус для покупателя)")

            st.markdown("**Позиции**")
            rows = []
            for lg in legs:
                t = max(0.0, (lg["expiry"] - now_ms) / bybit.DAY_MS / 365)
                live = next((r for r in chain_all if r["symbol"] == lg["symbol"]), None)
                mark = live["mark"] if live else stg.leg_value(lg, under, now_ms)
                one = greeks(under, lg["strike"], t, lg["iv"], lg["type"])
                n = lg["side"] * lg["qty"]
                rows.append({"Инструмент": lg["symbol"], "Действие": "Купить" if lg["side"] > 0 else "Продать",
                             "Объём": lg["qty"], "Цена входа": lg["entry"], "Цена сейчас (mark)": mark,
                             "IV, %": round(lg["iv"] * 100, 1),
                             "Прибыль сейчас, $": round(n * (mark - lg["entry"]) - lg["qty"] * lg["fee"], 2),
                             "Дельта": round(n * one["delta"], 4), "Гамма": round(n * one["gamma"], 6),
                             "Вега": round(n * one["vega"], 3), "Тета": round(n * one["theta"], 3)})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            st.caption("Покупка считается по цене продавца (ask), продажа — по цене покупателя (bid), плюс комиссия "
                       "Bybit 0,03% от цены монеты (не больше 7% цены опциона). Так ближе всего к реальной сделке.")
    explain("""
**Зелёная линия — «Симуляция»**: сколько будет стоить позиция через выбранное число дней (ползунок «Сдвиг времени»),
если волатильность изменится на выбранное число пунктов (ползунок «Изменение IV»). Сейчас (0 дней) — это прибыль,
если закрыть позицию прямо сейчас при другой цене монеты.

**Красная линия — «На экспирации»**: итог в день, когда опционы рассчитываются. Именно она показывает максимальный убыток.

**Безубыток** (жёлтые пунктиры) — цены, за которыми позиция в плюсе на экспирации.

**Стрэддл / стрэнгл** (из видео): покупаем и колл, и пут. График похож на букву V: заработок, если цена сильно уйдёт
вверх ИЛИ вниз; худший случай — цена стоит на месте, тогда теряется заплаченная премия. Лучше всего покупать, когда рынок
затих (вкладка «Волатильность и сигнал»): опционы дешевле, а после затишья обычно следует сильное движение.

**Продать стрэддл** — наоборот: заработок, если цена стоит. Убыток при сильном движении **не ограничен** — новичкам не советуем.
""")

# ---------------------------------------------------------------- 2. греки
with tabs[1]:
    if not legs:
        st.info("Сначала соберите позицию во вкладке «Конструктор позиции».")
    else:
        grid = np.linspace(under * 0.8, under * 1.2, 161)
        when_ms = now_ms
        cols = st.columns(2)
        for i, (key, title, hint) in enumerate([
                ("delta", "Дельта", "как позиция реагирует на $1 движения монеты"),
                ("gamma", "Гамма", "как быстро меняется дельта"),
                ("vega", "Вега, $ за 1 пункт IV", "сколько даёт рост волатильности"),
                ("theta", "Тета, $ в день", "сколько съедает время")]):
            ys = [stg.total_greeks(legs, s, when_ms)[key] for s in grid]
            f = go.Figure(go.Scatter(x=grid, y=ys, line=dict(color=[GREEN, BLUE, GOLD, RED][i], width=2.5),
                                     hovertemplate="цена %{x:,.2f}<br>%{y:,.5f}<extra></extra>"))
            f.add_vline(x=under, line=dict(color=GREY, dash="dash"))
            f.add_hline(y=0, line=dict(color=GREY, width=1))
            f.update_layout(title=f"{title} — {hint}", height=300, margin=dict(l=10, r=10, t=40, b=10),
                            xaxis_title=f"Цена {coin}")
            cols[i % 2].plotly_chart(f, width="stretch")
    explain("""
«Греки» показывают, от чего зависит прибыль позиции:
- **Дельта** — зависимость от направления. У стрэддла около нуля: позиции не важно, вверх или вниз.
- **Гамма** — у купленного стрэддла положительная: чем сильнее уходит цена, тем быстрее растёт прибыль.
- **Вега** — у купленных опционов положительная: позиция зарабатывает, если рынок «оживает» и IV растёт.
- **Тета** — у купленных опционов отрицательная: каждый день без движения стоит денег. Это плата за ожидание.
""")

# ---------------------------------------------------------------- 3. тепловая карта
with tabs[2]:
    if not legs:
        st.info("Сначала соберите позицию во вкладке «Конструктор позиции».")
    else:
        grid = np.linspace(under * 0.8, under * 1.2, 41)
        days, z = stg.heatmap(legs, grid, now_ms, steps=9)
        lim = float(np.abs(z).max()) or 1
        f = go.Figure(go.Heatmap(z=z, x=grid, y=[f"через {d:.1f} дн." for d in days], zmid=0, zmin=-lim, zmax=lim,
                                 colorscale=[[0, RED], [0.5, "#20242c"], [1, GREEN]],
                                 hovertemplate="цена %{x:,.2f}<br>%{y}<br>прибыль $%{z:,.2f}<extra></extra>",
                                 colorbar=dict(title="$")))
        f.add_vline(x=under, line=dict(color="white", dash="dash"))
        f.update_layout(height=520, margin=dict(l=10, r=10, t=30, b=10), xaxis_title=f"Цена {coin}")
        st.plotly_chart(f, width="stretch")
    explain("Каждая клетка — прибыль позиции, если через столько-то дней (строка) цена будет такой-то (столбец). "
            "Зелёное — плюс, красное — минус. Видно, как время «съедает» стрэддл, если цена стоит на месте.")

# ---------------------------------------------------------------- 4. цепочка
with tabs[3]:
    st.subheader(f"Опционы {coin}, экспирация {code} ({when(expiry_ms)})")
    calls = {r["strike"]: r for r in chain if r["type"] == "C"}
    puts = {r["strike"]: r for r in chain if r["type"] == "P"}
    rows = []
    for k in sorted(set(calls) | set(puts)):
        c, p = calls.get(k, {}), puts.get(k, {})
        rows.append({"Колл: дельта": c.get("delta"), "Колл: IV %": (c.get("iv") or 0) * 100 or None,
                     "Колл: продать (bid)": c.get("bid") or None, "Колл: купить (ask)": c.get("ask") or None,
                     "Колл: ОИ": c.get("oi"), "СТРАЙК": k,
                     "Пут: купить (ask)": p.get("ask") or None, "Пут: продать (bid)": p.get("bid") or None,
                     "Пут: ОИ": p.get("oi"), "Пут: IV %": (p.get("iv") or 0) * 100 or None,
                     "Пут: дельта": p.get("delta")})
    df = pd.DataFrame(rows)
    atm_k = min(df["СТРАЙК"], key=lambda v: abs(v - under)) if len(df) else None

    def hl(r):
        return ["background-color: rgba(242,179,61,0.25)" if r["СТРАЙК"] == atm_k else "" for _ in r]

    num = lambda v: fmt(v, False)  # noqa: E731
    fmts = {c: num for c in df.columns if "bid" in c or "ask" in c or c == "СТРАЙК"}
    fmts |= {c: "{:+.2f}" for c in df.columns if "дельта" in c}
    fmts |= {c: "{:.1f}" for c in df.columns if "IV" in c or "ОИ" in c}
    st.dataframe(df.style.apply(hl, axis=1).format(fmts, na_rep="—"), hide_index=True, width="stretch",
                 height=600)
    explain(f"""
Слева — коллы, справа — путы, в центре — страйк. Жёлтая строка — ближайший к текущей цене страйк ({fmt(atm_k)}):
там и собирается стрэддл.
- **купить (ask)** — по такой цене купишь сейчас; **продать (bid)** — по такой продашь.
- **ОИ** — открытый интерес, сколько контрактов сейчас держат. Больше — живее опцион.
- **дельта** у колла от 0 до 1, у пута от −1 до 0. Примерно равна шансу, что опцион закончится «в деньгах».
- **IV** — заложенная волатильность. Обычно у далёких страйков она выше (это «улыбка», её видно во вкладке «Волатильность»).
""")

# ---------------------------------------------------------------- 5. волатильность и сигнал
with tabs[4]:
    st.subheader("Сигнал: стрэддл на затишье (как в видео)")
    exp_sig = min(((c, d, q) for c, d, q in exps if (d - now_ms) / bybit.DAY_MS >= 5),
                  key=lambda e: abs((e[1] - now_ms) / bybit.DAY_MS - 14), default=exps[-1])
    ch_sig = [r for r in chain_all if r["code"] == exp_sig[0]]
    und_sig = next((r["under"] for r in ch_sig if r["under"]), under)
    st_legs = stg.preset("long_straddle", ch_sig, und_sig, exp_sig[1], 1.0)
    if st_legs:
        test = stg.history_test(candles, st_legs, und_sig, now_ms, z_c, z_now)
        ref = (test or {}).get("sim") or (test or {}).get("all")
        paid = stg.cost(st_legs)
        bes = [st_legs[0]["strike"] - paid, st_legs[0]["strike"] + paid]
        need = paid / und_sig
        quiet = not math.isnan(z_now) and z_now <= -1
        good_hist = ref is not None and ref["ev"] > 0
        spread_ok = all(r["bid"] > 0 and (r["ask"] - r["bid"]) / r["ask"] <= 0.25
                        for r in ch_sig if r["symbol"] in {lg["symbol"] for lg in st_legs})
        if quiet and good_hist and spread_ok:
            st.success(f"🟢 **Сигнал есть.** Рынок {coin} затих (Z-score {z_now:+.2f}), и в похожие периоды стрэддл "
                       f"в среднем окупался. Смотрите позицию ниже.")
        else:
            why = []
            if not quiet:
                why.append(f"рынок не в затишье (Z-score {z_now:+.2f}, нужно ниже −1)")
            if not good_hist:
                why.append("в похожие периоды такой стрэддл в среднем не окупался")
            if not spread_ok:
                why.append("слишком большая разница между ценой покупки и продажи")
            st.warning("⏸ **Сигнала нет — лучше подождать:** " + "; ".join(why) + ".")
        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Дней до экспирации", f"{(exp_sig[1] - now_ms) / bybit.DAY_MS:.0f}", help=f"Дата {exp_sig[0]}")
        s2.metric("Стрэддл на 1 монету", fmt(paid), help=f"{st_legs[0]['symbol']} + {st_legs[1]['symbol']}")
        s3.metric("Нужно движение", f"±{need * 100:.1f}%", help=f"Безубыток: {fmt(bes[0])} / {fmt(bes[1])}")
        if ref:
            s4.metric("История: средний итог", f"{ref['ev_pct'] * 100:+.0f}%",
                      help=f"{ref['n']} случаев {'с похожим Z-score' if test.get('sim') else 'за всю историю'}")
            st.markdown(
                f"По истории ({ref['n']} случаев {'с похожим Z-score' if test.get('sim') else 'за ~2,7 года'}): "
                f"к экспирации стрэддл был в плюсе в **{ref['win'] * 100:.0f}%** случаев; хотя бы раз по пути цена "
                f"уходила за безубыток в **{ref['touch'] * 100:.0f}%** (если вовремя закрыть — была прибыль).")
        if st.button("Перенести этот стрэддл в конструктор", type="primary"):
            st.session_state.legs = stg.preset("long_straddle", ch_sig, und_sig, exp_sig[1], float(exp_sig[2]))
            st.success("Готово — откройте вкладку «Конструктор позиции».")

    st.markdown("---")
    v1, v2 = st.columns(2)
    dates = [datetime.fromtimestamp(c[0] / 1000, MSK) for c in candles]
    f = go.Figure()
    f.add_scatter(x=dates, y=rv_c * 100, name="Реальная волатильность 7 дн., %", line=dict(color=BLUE))
    if atm:
        f.add_hline(y=atm["iv"] * 100, line=dict(color=GOLD, dash="dash"), annotation_text="IV сейчас")
    f.update_layout(title="Волатильность: реальная (линия) и заложенная в опционы (пунктир)", height=330,
                    margin=dict(l=10, r=10, t=40, b=10), yaxis_title="% годовых")
    v1.plotly_chart(f, width="stretch")
    f = go.Figure()
    f.add_scatter(x=dates, y=z_c, name="Z-score", line=dict(color=GREEN))
    f.add_hrect(y0=-5, y1=-1, fillcolor=BLUE, opacity=0.08, line_width=0, annotation_text="затишье",
                annotation_position="bottom left")
    f.add_hline(y=0, line=dict(color=GREY, width=1))
    f.update_layout(title="Z-score волатильности (ниже −1 — затишье, момент для стрэддла)", height=330,
                    margin=dict(l=10, r=10, t=40, b=10), yaxis_range=[-3.5, 5])
    v2.plotly_chart(f, width="stretch")

    v3, v4 = st.columns(2)
    sm = sorted((r for r in chain if r["iv"] > 0 and abs(r["strike"] / under - 1) < 0.35), key=lambda r: r["strike"])
    f = go.Figure()
    for kind, col, name in (("C", GREEN, "Коллы"), ("P", RED, "Путы")):
        pts = [r for r in sm if r["type"] == kind]
        f.add_scatter(x=[r["strike"] for r in pts], y=[r["iv"] * 100 for r in pts], name=name, mode="lines+markers",
                      line=dict(color=col))
    f.add_vline(x=under, line=dict(color=GREY, dash="dash"))
    f.update_layout(title=f"«Улыбка» IV на {code}", height=330, margin=dict(l=10, r=10, t=40, b=10),
                    xaxis_title="Страйк", yaxis_title="IV, %")
    v3.plotly_chart(f, width="stretch")
    term = []
    for c, d, q in exps:
        rows_ = [r for r in chain_all if r["code"] == c and r["type"] == "C" and r["iv"] > 0]
        if rows_:
            a = min(rows_, key=lambda r: abs(r["strike"] - (r["under"] or under)))
            term.append(((d - now_ms) / bybit.DAY_MS, a["iv"] * 100, c))
    f = go.Figure(go.Scatter(x=[t[0] for t in term], y=[t[1] for t in term], text=[t[2] for t in term],
                             mode="lines+markers", line=dict(color=GOLD),
                             hovertemplate="%{text}<br>%{x:.1f} дн.<br>IV %{y:.1f}%<extra></extra>"))
    f.update_layout(title="IV по срокам (у текущей цены)", height=330, margin=dict(l=10, r=10, t=40, b=10),
                    xaxis_title="дней до экспирации", yaxis_title="IV, %")
    v4.plotly_chart(f, width="stretch")
    explain("""
**Идея из видео.** Рынок чередует периоды тишины и бурных движений. Когда монета долго стоит на месте, её
волатильность сжимается, а потом почти всегда «выстреливает», но заранее неизвестно, куда. Стрэддл зарабатывает
на выстреле в любую сторону.

**Z-score** показывает, насколько нынешняя волатильность (за 7 дней) необычна по сравнению с последними 180 днями.
0 — как обычно, −1 и ниже — заметно тише обычного (сигнал присматриваться), +1 и выше — рынок уже бурный, опционы
дорогие, входить поздно.

**Проверка по истории**: та же позиция (с тем же расстоянием до безубытка в %) переносится на каждый прошлый день
за ~2,7 года; смотрим, чем бы всё закончилось к экспирации. «С похожим Z-score» — только дни, когда рынок был так же
тих, как сейчас. Это ориентир, а не гарантия: история не повторяется в точности, а цены опционов в прошлом были другими.

**«Улыбка» IV** — у далёких страйков волатильность обычно выше. **IV по срокам** — сколько рынок закладывает на
разные даты.
""")

# ---------------------------------------------------------------- 6. инструкция
with tabs[5]:
    st.markdown(f"""
### Как пользоваться терминалом
1. **Слева выберите монету и дату экспирации.** Для стратегии из видео обычно берут 1–3 недели.
2. Откройте **«Волатильность и сигнал»**: если там 🟢 — рынок затих, и в похожие моменты стрэддл окупался.
   Нажмите «Перенести этот стрэддл в конструктор».
3. Во вкладке **«Конструктор позиции»** посмотрите график:
   - красная линия — итог на экспирации; ниже нуля — убыток (максимум — заплаченная премия);
   - зелёная — если закрыть раньше; двигайте ползунок «Сдвиг времени», чтобы увидеть, как время съедает премию;
   - ползунок «Изменение IV» — что будет, если рынок «оживёт» (IV вырастет) или ещё сильнее затихнет.
4. Если всё устраивает — купите те же опционы на Bybit: раздел **Деривативы → Опционы**, выберите ту же дату,
   найдите страйк и купите **колл** и **пут** (символы указаны в таблице «Позиции»).

### Когда закрывать
- Цена ушла за безубыток и одна из сторон выросла на 50–100% — фиксируйте прибыль (продайте обе ноги).
- За 2–3 дня до экспирации, если движения так и не было, лучше продать остатки, чтобы что-то вернуть.

### Важно
- Это **не финансовый совет**. Опционы — рискованный инструмент: купленный опцион может сгореть полностью.
- Вкладывайте только то, что готовы потерять. Продавать опционы (короткие стратегии) новичкам не советуем:
  убыток может быть больше вложенного.
- Данные — публичные с Bybit, ключи и вход в аккаунт не нужны. Программа ничего не покупает сама.
""")
st.caption(f"Данные Bybit · обновлено {datetime.now(MSK).strftime('%H:%M:%S')} МСК · не является инвестиционной рекомендацией")
