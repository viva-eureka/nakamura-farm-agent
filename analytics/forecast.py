"""主役1：今月／今期の着地見込み（レンジ試算）。

- 当月の実績（月初〜基準日）から、営業日進捗で全月を外挿。
- 相場シナリオ（弱気/中央/強気）でレンジ化。
- 前年同月比を併記。前提（想定頭数・想定相場）を明示。

数値はすべてここで計算する。LLMは説明のみ。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .loader import TODAY, load_market, load_purchases, load_sales, month_label


def _business_days(start: pd.Timestamp, end: pd.Timestamp) -> int:
    """start〜end（両端含む）の平日数。"""
    if end < start:
        return 0
    return int(np.busday_count(start.date(), (end + pd.Timedelta(days=1)).date()))


def current_month_forecast(as_of: pd.Timestamp = TODAY) -> dict:
    """当月の着地見込みをレンジ試算して返す。"""
    sales = load_sales()
    market = load_market()

    ym = as_of.strftime("%Y-%m")
    month_start = as_of.replace(day=1)
    next_month = (month_start + pd.offsets.MonthBegin(1))
    month_end = next_month - pd.Timedelta(days=1)

    # 当月実績（基準日まで）
    mtd = sales[(sales["日付"] >= month_start) & (sales["日付"] <= as_of)]
    mtd_sales = float(mtd["金額_円"].sum())
    mtd_profit = float(mtd["粗利_円"].sum())

    # 営業日進捗
    bd_elapsed = _business_days(month_start, as_of)
    bd_total = _business_days(month_start, month_end)
    progress = bd_elapsed / bd_total if bd_total else 0.0
    progress = min(max(progress, 0.05), 1.0)

    # 実績ベースの全月外挿（中央シナリオ）
    central_sales = mtd_sales / progress
    central_profit = mtd_profit / progress

    # 相場シナリオ：当月相場を中心に ±6% を弱気/強気に。
    # 売上は相場にほぼ線形、粗利は原価も動くため感応度を 0.55 に減衰。
    market_row = market[market["年月"] == ym]
    cur_price = float(market_row["枝肉相場_円per_kg"].iloc[0]) if not market_row.empty else np.nan
    swing = 0.06
    profit_beta = 0.55  # 粗利の相場感応（売上より小さい）

    scenarios = {
        "弱気": (1 - swing, 1 - swing * profit_beta),
        "中央": (1.0, 1.0),
        "強気": (1 + swing, 1 + swing * profit_beta),
    }
    result_sales = {k: central_sales * s for k, (s, _) in scenarios.items()}
    result_profit = {k: central_profit * p for k, (_, p) in scenarios.items()}

    # 前年同月
    py_ym = (month_start - pd.offsets.DateOffset(years=1)).strftime("%Y-%m")
    py = sales[sales["年月"] == py_ym]
    py_sales = float(py["金額_円"].sum())
    py_profit = float(py["粗利_円"].sum())

    # 前提（想定頭数）：当月の仕入頭数を同様に外挿
    purch = load_purchases()
    mtd_heads = int(
        purch[(purch["日付"] >= month_start) & (purch["日付"] <= as_of)]["頭数"].sum()
    )
    est_heads = int(mtd_heads / progress) if progress else mtd_heads

    return {
        "年月": ym,
        "年月ラベル": month_label(ym),
        "基準日": as_of.strftime("%Y-%m-%d"),
        "進捗率": progress,
        "営業日": (bd_elapsed, bd_total),
        "当月実績_売上": mtd_sales,
        "当月実績_粗利": mtd_profit,
        "見込_売上": result_sales,
        "見込_粗利": result_profit,
        "想定相場_円per_kg": cur_price,
        "想定頭数": est_heads,
        "前年同月_売上": py_sales,
        "前年同月_粗利": py_profit,
        "前年比_売上": (result_sales["中央"] / py_sales - 1) if py_sales else np.nan,
        "前年比_粗利": (result_profit["中央"] / py_profit - 1) if py_profit else np.nan,
    }


def monthly_actuals_series() -> pd.DataFrame:
    """月次実績（売上・粗利）の時系列。グラフ用。"""
    sales = load_sales()
    g = sales.groupby("年月").agg(売上=("金額_円", "sum"), 粗利=("粗利_円", "sum"))
    return g.reset_index()


def format_forecast(fc: dict) -> str:
    """LLMに渡す＆UI表示用の計算結果テキスト。"""
    from .loader import yen

    s = fc["見込_売上"]
    p = fc["見込_粗利"]
    yoy_s = fc["前年比_売上"]
    yoy_p = fc["前年比_粗利"]
    lines = [
        f"■ {fc['年月ラベル']} 着地見込み（基準日 {fc['基準日']} / 営業日進捗 {fc['営業日'][0]}/{fc['営業日'][1]}日＝{fc['進捗率']*100:.0f}%）",
        f"・当月実績（基準日まで）：売上 {yen(fc['当月実績_売上'])} / 粗利 {yen(fc['当月実績_粗利'])}",
        "・全月着地見込み（相場シナリオ ±6%）：",
        f"    売上  弱気 {yen(s['弱気'])} ／ 中央 {yen(s['中央'])} ／ 強気 {yen(s['強気'])}",
        f"    粗利  弱気 {yen(p['弱気'])} ／ 中央 {yen(p['中央'])} ／ 強気 {yen(p['強気'])}",
        f"・前提：想定入荷 約{fc['想定頭数']:,}頭 / 想定枝肉相場 約{fc['想定相場_円per_kg']:.0f}円/kg",
        f"・前年同月：売上 {yen(fc['前年同月_売上'])} / 粗利 {yen(fc['前年同月_粗利'])}",
        f"・前年同月比（中央）：売上 {yoy_s*100:+.1f}% / 粗利 {yoy_p*100:+.1f}%",
    ]
    return "\n".join(lines)
