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
from engine import get_engine
from engine.base import EchoProvider

load_dotenv()

# Streamlit Secrets（ダッシュボードで設定）を環境変数へ橋渡し。
# engine は環境変数経由でキーを読むため、これでSecretsのキーも拾える。
try:
    for _k in list(st.secrets.keys()):
        _v = st.secrets[_k]
        if isinstance(_v, str):
            os.environ.setdefault(_k, _v)
except Exception:
    pass

# UI表示用：プロバイダ選択肢（ラベル → 内部キー）
PROVIDER_OPTIONS = {
    "Claude（Anthropic）": "anthropic",
    "GPT（OpenAI）": "openai",
    "Gemini（Google）": "gemini",
}

st.set_page_config(page_title="中村牧場 社長の右腕AI（デモ）", page_icon="🐷", layout="wide")

# --- 見た目（経営ダッシュボードとしての質感を出す最小限のCSS）---
st.markdown(
    """
    <style>
      .block-container { padding-top: 2.0rem; max-width: 1150px; }
      /* KPIタイルをカード化 */
      [data-testid="stMetric"] {
        background: #FFFFFF;
        border: 1px solid #ECE4D8;
        border-radius: 14px;
        padding: 16px 18px;
        box-shadow: 0 1px 3px rgba(31,41,55,0.05);
      }
      [data-testid="stMetricLabel"] p { font-size: 0.82rem; opacity: .8; }
      /* ヘッダーバンド */
      .nf-hero {
        background: linear-gradient(120deg,#7C2D12 0%,#B45309 100%);
        color: #fff; border-radius: 16px; padding: 18px 24px; margin-bottom: 6px;
      }
      .nf-hero h1 { color:#fff; font-size: 1.7rem; margin: 0; }
      .nf-hero p  { color:#FCE9D6; margin: 6px 0 0; font-size: .92rem; }
      /* ボタンを少し上質に */
      .stButton > button {
        border-radius: 10px; border: 1px solid #E3D8C7; font-weight: 600;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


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


def chart_fiscal(f: dict) -> go.Figure:
    """今期の月次売上（実績＋当月見込＋残り見込）を色分け積み上げ棒で表示。"""
    ser = f["月次系列"]
    color_map = {"実績": PALETTE["actual"], "当月見込": PALETTE["forecast"], "残り見込": "#D6BCFA"}
    fig = go.Figure()
    for kind in ["実績", "当月見込", "残り見込"]:
        xs = [r["年月"][5:] + "月" for r in ser if r["区分"] == kind]
        ys = [r["売上"] for r in ser if r["区分"] == kind]
        if xs:
            fig.add_trace(go.Bar(x=xs, y=ys, name=kind, marker_color=color_map[kind]))
    fig.update_layout(
        title=f"今期 月次売上（{f['会計期ラベル']}）　実績＋見込み",
        yaxis_title="売上（円）", xaxis_title="月", height=380, barmode="stack",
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


def render_chart(routed: dict, key: str = "") -> None:
    """回答に対応するグラフを描画。key で要素IDを一意化（同一グラフの二重描画対策）。"""
    intent = routed["intent"]
    p = routed["payload"]
    kw = {"width": "stretch", "key": f"chart_{key}_{intent}"}
    if intent == "fiscal":
        st.plotly_chart(chart_fiscal(p), **kw)
    elif intent == "forecast":
        st.plotly_chart(chart_forecast(p), **kw)
    elif intent == "profit_bridge":
        st.plotly_chart(chart_bridge(p), **kw)
    elif intent == "sensitivity":
        st.plotly_chart(chart_sensitivity(p["s"]), **kw)
    elif intent == "customer":
        st.plotly_chart(chart_customer(p["customer"]), **kw)
    elif intent == "yield":
        st.plotly_chart(chart_yield(), **kw)


def status_pill(label: str, ok: bool) -> str:
    """接続状態の色付きバッジ（HTML）。ok=True で緑、False でアンバー。"""
    color = "#15803D" if ok else "#B45309"
    bg = "#DCFCE7" if ok else "#FEF3C7"
    dot = "🟢" if ok else "🟡"
    return (
        f'<div style="display:inline-block;background:{bg};color:{color};'
        f'border:1px solid {color}44;border-radius:999px;padding:5px 14px;'
        f'font-weight:700;font-size:.9rem;">{dot} {label}</div>'
    )


def render_engine_panel() -> "object":
    """サイドバーの推論エンジン設定（選択＋状態表示）。選択された engine を返す。"""
    st.markdown("##### 🧠 推論エンジン（LLM）")
    labels = list(PROVIDER_OPTIONS.keys())
    default_prov = os.getenv("LLM_PROVIDER", "anthropic").strip().lower()
    default_idx = next(
        (i for i, v in enumerate(PROVIDER_OPTIONS.values()) if v == default_prov), 0
    )
    choice = st.selectbox("エンジンを選択", labels, index=default_idx)
    eng = get_engine(PROVIDER_OPTIONS[choice])
    connected = not isinstance(eng, EchoProvider)
    st.markdown(
        status_pill(f"接続中：{eng.name}" if connected else "Echo（フォールバック）", connected),
        unsafe_allow_html=True,
    )
    if connected:
        st.caption("APIキー検出済み。回答に日本語の要約・示唆が付きます。")
    else:
        st.caption("キー未設定のため簡易応答中。**計算と根拠は表示されます**。")
        with st.expander("🔑 LLMを有効にする（APIキー設定）"):
            st.markdown(
                "Streamlit の **Secrets** にキーを設定 → **Reboot** で有効化します。\n\n"
                "1. 右上 **⋮ → Settings → Secrets**\n2. 下記を貼って **Save**\n3. **Reboot app**"
            )
            st.code(
                'LLM_PROVIDER = "anthropic"\n'
                'ANTHROPIC_API_KEY = "sk-ant-..."\n'
                '# OpenAI なら： OPENAI_API_KEY = "sk-..."\n'
                '# Gemini なら： GEMINI_API_KEY = "..."',
                language="toml",
            )
    return eng


def render_kpi_dashboard() -> None:
    """画面上部の常時KPI（当月着地見込み・前年比・粗利率・歩留）。"""
    fc = A.current_month_forecast()
    sales_c = fc["見込_売上"]["中央"]
    profit_c = fc["見込_粗利"]["中央"]
    yoy_s = fc["前年比_売上"]
    yoy_p = fc["前年比_粗利"]
    margin = (profit_c / sales_c) if sales_c else 0.0
    # 前年同月の粗利率（実データ）との差＝粗利率の前年比(pt)
    py_sales = fc["前年同月_売上"]
    py_profit = fc["前年同月_粗利"]
    margin_py = (py_profit / py_sales) if py_sales else margin
    margin_delta_pt = (margin - margin_py) * 100
    my = A.monthly_yield().sort_values("年月")
    y_now = float(my.iloc[-1]["歩留"]) * 100
    y_prev = float(my.iloc[-2]["歩留"]) * 100 if len(my) >= 2 else y_now

    st.markdown(f"#### 📊 {fc['年月ラベル']} 着地見込みダッシュボード（中央シナリオ）")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("売上 着地見込み", A.yen(sales_c), f"{yoy_s*100:+.1f}% 前年比")
    k2.metric("粗利 着地見込み", A.yen(profit_c), f"{yoy_p*100:+.1f}% 前年比")
    k3.metric("粗利率（見込）", f"{margin*100:.1f}%", f"{margin_delta_pt:+.1f}pt 前年比")
    k4.metric("直近の歩留", f"{y_now:.1f}%", f"{y_now-y_prev:+.1f}pt 前月比")
    st.caption(
        f"前提：想定入荷 約{fc['想定頭数']:,}頭 / 想定枝肉相場 約{fc['想定相場_円per_kg']:.0f}円/kg"
        "　・　相場に関わる数値は試算です（断定ではありません）"
    )


# ---------------------------------------------------------------------------
# サイドバー
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ 設定・情報")
    engine = render_engine_panel()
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
            hide_index=True, width="stretch",
        )

# ---------------------------------------------------------------------------
# 本体
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="nf-hero">
      <h1>🐷 中村牧場 社長の右腕AI</h1>
      <p>経営の問いに日本語で即答するエージェント。『入荷頭数 × 枝肉相場』のビジネスを擬似データで試算します。</p>
    </div>
    """,
    unsafe_allow_html=True,
)

if not A.data_ready():
    st.warning("先に擬似データを生成してください：`python data/generate_data.py`")
    st.stop()

# engine はサイドバー（render_engine_panel）で選択済み

# 上部の常時KPIダッシュボード
render_kpi_dashboard()
st.divider()

# セッション：チャット履歴
if "history" not in st.session_state:
    st.session_state.history = []
# ボタン押下からの投入質問
if "pending" not in st.session_state:
    st.session_state.pending = None

# 例示ボタン
st.markdown("##### 💬 クイック質問（ワンクリック）")
c1, c2, c6 = st.columns(3)
with c1:
    if st.button("🅰 今月の着地見込みは？", width="stretch"):
        st.session_state.pending = "今月の着地見込みは？"
with c2:
    if st.button("🅱 先月、利益が動いた主因は？", width="stretch"):
        st.session_state.pending = "先月、利益が動いた主因は？"
with c6:
    if st.button("📅 今期（通期）の着地見込みは？", width="stretch"):
        st.session_state.pending = "今期の着地見込みは？"

c3, c4, c5 = st.columns(3)
with c3:
    if st.button("相場が +10% なら利益は？", width="stretch"):
        st.session_state.pending = "相場が+10%なら利益は？"
with c4:
    if st.button("彩の国ミートワークスの粗利推移は？", width="stretch"):
        st.session_state.pending = "彩の国ミートワークスの粗利推移は？"
with c5:
    if st.button("歩留が落ちてる部位・ロットは？", width="stretch"):
        st.session_state.pending = "歩留が落ちてるロットは？"

st.divider()

# 既存履歴の表示
for _i, turn in enumerate(st.session_state.history):
    with st.chat_message("user"):
        st.markdown(turn["q"])
    with st.chat_message("assistant"):
        st.markdown(turn["llm_text"])
        if turn.get("disclaimer"):
            st.caption(assistant.MARKET_DISCLAIMER)
        with st.expander("根拠（コード計算の生値）"):
            st.text(turn["calc_text"])
        if turn.get("routed"):
            render_chart(turn["routed"], key=f"hist{_i}")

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
        render_chart(routed, key=f"cur{len(st.session_state.history)}")
    st.session_state.history.append(
        {
            "q": question,
            "llm_text": routed["llm_text"],
            "calc_text": routed["calc_text"],
            "disclaimer": routed.get("disclaimer"),
            "routed": routed,
        }
    )
