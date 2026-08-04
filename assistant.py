"""エージェント本体：質問→意図判定→計算(Python)→LLM(日本語要約)。

重要な設計：
  - 数値は analytics（Python）で計算し、その「計算結果テキスト」を作る。
  - LLM には計算結果テキストを渡し、①数字の言い換え②根拠③示唆 の日本語化だけ依頼。
  - 計算結果が無い自由質問は、データサマリを渡して LLM が回答。

戻り値 dict:
  intent, calc_text（コード計算の生結果）, payload（グラフ描画用オブジェクト）, llm_hint
app.py 側でグラフを描き、LLM応答を calc_text と併記する。
"""
from __future__ import annotations

import re

import pandas as pd

import analytics as A
from brain import build_system_prompt

# 相場に触れる回答に必ず付す注意書き
MARKET_DISCLAIMER = "※ 相場を含む数値は擬似データに基づく試算です（断定ではありません）。"


def _find_customer(text: str) -> str | None:
    names = A.load_customers()["得意先"].tolist()
    for n in names:
        if n in text:
            return n
    # 部分一致（「ミートワークス」等）
    for n in names:
        core = re.sub(r"(株式会社|有限会社|\s)", "", n)
        if core and core[:3] in text:
            return n
    return None


def _find_pct(text: str) -> float | None:
    m = re.search(r"([+\-±]?\s*\d+(?:\.\d+)?)\s*[%％]", text)
    if not m:
        return None
    raw = m.group(1).replace(" ", "").replace("±", "")
    try:
        return float(raw) / 100.0
    except ValueError:
        return None


def route(question: str) -> dict:
    """質問文から意図を判定し、計算を実行して結果を返す。"""
    q = question.strip()

    # --- 主役1a：今期（通期）着地見込み ---
    if any(k in q for k in ["今期", "通期", "年間", "今年度", "今年", "年度"]):
        f = A.fiscal_year_forecast()
        return {
            "intent": "fiscal",
            "calc_text": A.format_fiscal(f),
            "payload": f,
            "disclaimer": True,
        }

    # --- 主役1b：当月の着地見込み ---
    if any(k in q for k in ["着地", "見込み", "見込", "今月", "当月", "着地見込"]):
        fc = A.current_month_forecast()
        return {
            "intent": "forecast",
            "calc_text": A.format_forecast(fc),
            "payload": fc,
            "disclaimer": True,
        }

    # --- 主役2：利益が動いた主因 ---
    if any(k in q for k in ["主因", "動いた", "要因", "なぜ", "分解", "利益が"]):
        # 「先月」＝当月の前月
        target = A.prev_month(pd.Timestamp("2026-08-03").strftime("%Y-%m"))
        b = A.profit_bridge(target)
        return {
            "intent": "profit_bridge",
            "calc_text": A.format_bridge(b),
            "payload": b,
            "disclaimer": True,
        }

    # --- サブ：感度分析 ---
    if any(k in q for k in ["感度", "相場が", "相場は", "上がったら", "下がったら"]) or (
        _find_pct(q) is not None and "相場" in q
    ):
        pct = _find_pct(q) or 0.10
        s = A.market_sensitivity()
        return {
            "intent": "sensitivity",
            "calc_text": A.format_sensitivity(s, focus_delta=pct),
            "payload": {"s": s, "focus": pct},
            "disclaimer": True,
        }

    # --- サブ：得意先粗利 ---
    cust = _find_customer(q)
    if cust and any(k in q for k in ["粗利", "推移", "取引", "売上"]):
        return {
            "intent": "customer",
            "calc_text": A.format_customer(cust),
            "payload": {"customer": cust},
            "disclaimer": False,
        }

    # --- サブ：歩留 ---
    if any(k in q for k in ["歩留", "ぶどまり", "ロス", "ロット"]):
        return {
            "intent": "yield",
            "calc_text": A.format_yield(),
            "payload": {},
            "disclaimer": False,
        }

    # --- 自由入力Q&A：データサマリを渡してLLMに委ねる ---
    return {
        "intent": "freeform",
        "calc_text": _data_summary(),
        "payload": {},
        "disclaimer": True,
    }


def _data_summary() -> str:
    """自由質問用に、事実ベースの要約を Python で作る。"""
    from analytics.loader import yen

    sales = A.load_sales()
    latest = sorted(sales["年月"].unique())[-1]
    fc = A.current_month_forecast()
    rank = A.customer_ranking()
    my = A.monthly_yield().sort_values("年月")
    top = rank.iloc[0]
    lines = [
        "■ データサマリ（擬似データ・事実値）",
        f"・対象期間：{sorted(sales['年月'].unique())[0]}〜{latest}（24ヶ月）",
        f"・直近月 売上見込み（中央）：{yen(fc['見込_売上']['中央'])} / 粗利 {yen(fc['見込_粗利']['中央'])}",
        f"・主力得意先：{top['得意先']}（売上構成比 {top['売上構成比']*100:.0f}% / 粗利率 {top['粗利率']*100:.1f}%）",
        f"・直近歩留：{my.iloc[-1]['歩留']*100:.1f}%",
    ]
    alerts = A.margin_alerts()
    if alerts:
        a = alerts[0]
        lines.append(
            f"・粗利率悪化アラート：{a['得意先']}（{a['低下pt']:.1f}pt低下）"
        )
    return "\n".join(lines)


def build_user_prompt(question: str, calc_text: str, disclaimer: bool) -> str:
    """LLMへ渡す user メッセージ。計算結果を根拠として明示。"""
    parts = [
        f"社長からの質問：「{question}」",
        "",
        "以下は、システムがデータから計算した確定値です。"
        "この数字だけを使い、勝手に別の数字を作らないでください。",
        "----（計算結果）----",
        calc_text,
        "----（ここまで）----",
        "",
        "この計算結果をもとに、経営者向けに日本語で回答してください。",
        "構成：①数字（要点）②根拠・前提 ③ひとことの示唆。簡潔に。",
    ]
    if disclaimer:
        parts.append("相場に関わるため、回答内に『試算です／断定ではありません』の主旨を必ず含めること。")
    return "\n".join(parts)


def answer(question: str, engine) -> dict:
    """1問に対する完全な応答を返す（計算＋LLM要約）。"""
    routed = route(question)
    system = build_system_prompt()
    user = build_user_prompt(question, routed["calc_text"], routed["disclaimer"])
    try:
        llm_text = engine.complete(system, user)
    except Exception as e:  # noqa: BLE001
        llm_text = f"（LLM呼び出しでエラー：{e}）\n\n計算結果は下記のとおりです。"
    routed["llm_text"] = llm_text
    return routed
