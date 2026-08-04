"""中村牧場「社長の右腕」AIエージェント — デモ（Streamlit）。

数値はコードで計算し、LLMは日本語の説明・要約・示唆のみ担当。
すべて擬似データ。相場に関わる回答は試算である旨を明示する。
"""
from __future__ import annotations

import os

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

import analytics as A
import assistant
from engine import describe_engine, get_engine

load_dotenv()

st.set_page_config(page_title="中村牧場 社長の右腕AI（デモ）", page_icon="🐷", layout="wide")


@st.cache_resource
def _ensure_data() -> bool:
    """擬似データが無ければ自動生成する（ホスティング環境の初回起動用）。

    ローカルでは `python data/generate_data.py` を事前実行する運用だが、
    Streamlit Community Cloud 等ではCSVがコミットされていないため、
    初回に一度だけプログラムから生成する（シード固定で再現可能）。
    """
    if A.data_ready():
        return True
    from data import generate_data as _gen

    _gen.main()
    return A.data_ready()


with st.spinner("擬似データを準備中…（初回のみ・数秒）"):
    _ensure_data()

# ---------------------------------------------------------------------------
# グラフ生成（数値は analytics 由来）
# ---------------------------------------------------------------------------
PALETTE = {
    "actual": "#2563eb",
    "forecast": "#f59e0b",
    "up": "#16a34a",
    "down": "#dc2626",
    "bench": "#94a3b8",
}


def chart_forecast(fc: dict) -> go.Figure:
    ser = A.monthly_actuals_series().sort_values("年月")
    hist = ser[ser["年月"] < fc["年月"]]
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=hist["年月"], y=hist["売上"], name="売上実績",
            mode="lines+markers", line=dict(color=PALETTE["actual"]),
        )
    )
    # 当月見込みレンジ
    last_x = hist["年月"].iloc[-1] if not hist.empty else fc["年月"]
    s = fc["見込_売上"]
    fig.add_trace(
        go.Scatter(
            x=[last_x, fc["年月"]],
            y=[hist["売上"].iloc[-1] if not hist.empty else s["中央"], s["中央"]],
            name="売上見込み(中央)", mode="lines+markers",
            line=dict(color=PALETTE["forecast"], dash="dash"),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[fc["年月"], fc["年月"]], y=[s["弱気"], s["強気"]],
            name="見込みレンジ(弱気〜強気)", mode="markers",
            marker=dict(color=PALETTE["forecast"], size=10, symbol="line-ns-open"),
        )
    )
    fig.update_layout(
        title=f"月次売上 実績＋{fc['年月ラベル']}見込み",
        yaxis_title="売上（円）", xaxis_title="年月", height=380,
        margin=dict(t=50, b=40), legend=dict(orientation="h", y=-0.25),
    )
    return fig


def chart_bridge(b: dict) -> go.Figure:
    f = b["要因"]
    fig = go.Figure(
        go.Waterfall(
            orientation="v",
            measure=["absolute", "relative", "relative", "relative", "total"],
            x=[
                f"{b['比較月ラベル']}粗利",
                "数量要因",
                "相場(単価)要因",
                "歩留要因",
                f"{b['対象月ラベル']}粗利",
            ],
            y=[
                b["粗利_比較"],
                f["数量要因"],
                f["相場(単価)要因"],
                f["歩留要因"],
                None,
            ],
            connector=dict(line=dict(color=PALETTE["bench"])),
            increasing=dict(marker=dict(color=PALETTE["up"])),
            decreasing=dict(marker=dict(color=PALETTE["down"])),
            totals=dict(marker=dict(color=PALETTE["actual"])),
        )
    )
    fig.update_layout(
        title=f"{b['対象月ラベル']} 粗利の前月比 要因分解",
        yaxis_title="粗利（円）", height=380, margin=dict(t=50, b=40),
    )
    return fig


def chart_sensitivity(s: dict) -> go.Figure:
    rows = s["rows"]
    x = [f"{r['相場変動']*100:+.0f}%" for r in rows]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=x, y=[r["売上"] for r in rows], name="売上", marker_color=PALETTE["actual"]))
    fig.add_trace(go.Bar(x=x, y=[r["粗利"] for r in rows], name="粗利", marker_color=PALETTE["forecast"]))
    fig.update_layout(
        title="相場変動に対する売上・粗利（感度）",
        barmode="group", yaxis_title="円", xaxis_title="相場変動",
        height=380, margin=dict(t=50, b=40), legend=dict(orientation="h", y=-0.25),
    )
    return fig


def chart_customer(customer: str) -> go.Figure:
    tr = A.customer_trend(customer).sort_values("年月")
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(x=tr["年月"], y=tr["粗利率"] * 100, name="粗利率(%)",
                   mode="lines+markers", line=dict(color=PALETTE["actual"]), yaxis="y2")
    )
    fig.add_trace(
        go.Bar(x=tr["年月"], y=tr["粗利"], name="粗利(円)", marker_color=PALETTE["forecast"], opacity=0.5)
    )
    fig.update_layout(
        title=f"{customer} の粗利・粗利率 推移",
        yaxis=dict(title="粗利（円）"),
        yaxis2=dict(title="粗利率(%)", overlaying="y", side="right"),
        height=380, margin=dict(t=50, b=40), legend=dict(orientation="h", y=-0.25),
    )
    return fig


def chart_yield() -> go.Figure:
    my = A.monthly_yield().sort_values("年月")
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(x=my["年月"], y=my["歩留"] * 100, name="月次歩留(%)",
                   mode="lines+markers", line=dict(color=PALETTE["actual"]))
    )
    fig.add_hline(y=75, line=dict(color=PALETTE["down"], dash="dash"),
                  annotation_text="基準75%", annotation_position="bottom right")
    fig.update_layout(
        title="月次歩留の推移", yaxis_title="歩留(%)", xaxis_title="年月",
        height=380, margin=dict(t=50, b=40),
    )
    return fig


def render_chart(routed: dict) -> None:
    intent = routed["intent"]
    p = routed["payload"]
    if intent == "forecast":
        st.plotly_chart(chart_forecast(p), use_container_width=True)
    elif intent == "profit_bridge":
        st.plotly_chart(chart_bridge(p), use_container_width=True)
    elif intent == "sensitivity":
        st.plotly_chart(chart_sensitivity(p["s"]), use_container_width=True)
    elif intent == "customer":
        st.plotly_chart(chart_customer(p["customer"]), use_container_width=True)
    elif intent == "yield":
        st.plotly_chart(chart_yield(), use_container_width=True)


# ---------------------------------------------------------------------------
# サイドバー
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ 設定・情報")
    st.caption("推論エンジン（環境変数 LLM_PROVIDER で切替）")
    st.code(describe_engine(), language=None)
    st.divider()
    st.markdown(
        "**このデモについて**\n\n"
        "- すべて**擬似データ**（実データ・機密なし）\n"
        "- **数値はコードで計算**、LLMは日本語の説明・示唆のみ\n"
        "- 相場に関わる回答は**試算**（断定ではありません）"
    )
    st.divider()
    if not A.data_ready():
        st.error("擬似データ未生成です。")
        st.code("python data/generate_data.py", language="bash")
    else:
        rank = A.customer_ranking()
        st.caption("得意先構成（擬似）")
        st.dataframe(
            rank.assign(
                売上構成比=(rank["売上構成比"] * 100).round(1),
                粗利率=(rank["粗利率"] * 100).round(1),
            )[["得意先", "売上構成比", "粗利率"]],
            hide_index=True, use_container_width=True,
        )

# ---------------------------------------------------------------------------
# 本体
# ---------------------------------------------------------------------------
st.title("🐷 中村牧場 社長の右腕AI（デモ）")
st.caption(
    "経営の問いに日本語で即答するエージェント。"
    "『入荷頭数 × 枝肉相場』のビジネスを、擬似データで試算します。"
)

if not A.data_ready():
    st.warning("先に擬似データを生成してください：`python data/generate_data.py`")
    st.stop()

engine = get_engine()

# セッション：チャット履歴
if "history" not in st.session_state:
    st.session_state.history = []
# ボタン押下からの投入質問
if "pending" not in st.session_state:
    st.session_state.pending = None

# 例示ボタン
st.markdown("**まずはワンクリックで（主役2問＋サブ問）**")
c1, c2 = st.columns(2)
with c1:
    if st.button("🅰 今月の着地見込みは？", use_container_width=True):
        st.session_state.pending = "今月の着地見込みは？"
with c2:
    if st.button("🅱 先月、利益が動いた主因は？", use_container_width=True):
        st.session_state.pending = "先月、利益が動いた主因は？"

c3, c4, c5 = st.columns(3)
with c3:
    if st.button("相場が +10% なら利益は？", use_container_width=True):
        st.session_state.pending = "相場が+10%なら利益は？"
with c4:
    if st.button("信州ミートワークスの粗利推移は？", use_container_width=True):
        st.session_state.pending = "信州ミートワークスの粗利推移は？"
with c5:
    if st.button("歩留が落ちてる部位・ロットは？", use_container_width=True):
        st.session_state.pending = "歩留が落ちてるロットは？"

st.divider()

# 既存履歴の表示
for turn in st.session_state.history:
    with st.chat_message("user"):
        st.markdown(turn["q"])
    with st.chat_message("assistant"):
        st.markdown(turn["llm_text"])
        if turn.get("disclaimer"):
            st.caption(assistant.MARKET_DISCLAIMER)
        with st.expander("根拠（コード計算の生値）"):
            st.text(turn["calc_text"])
        if turn.get("routed"):
            render_chart(turn["routed"])

# 入力
typed = st.chat_input("質問を入力（例：◯◯得意先の粗利は？ / 歩留は？ / 自由な質問もOK）")
question = st.session_state.pending or typed
st.session_state.pending = None

if question:
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        with st.spinner("計算中…（数値はコード、要約はLLM）"):
            routed = assistant.answer(question, engine)
        st.markdown(routed["llm_text"])
        if routed.get("disclaimer"):
            st.caption(assistant.MARKET_DISCLAIMER)
        with st.expander("根拠（コード計算の生値）", expanded=True):
            st.text(routed["calc_text"])
        render_chart(routed)
    st.session_state.history.append(
        {
            "q": question,
            "llm_text": routed["llm_text"],
            "calc_text": routed["calc_text"],
            "disclaimer": routed.get("disclaimer"),
            "routed": routed,
        }
    )
