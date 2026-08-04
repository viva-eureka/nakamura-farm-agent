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

    # 月次合計（前年同月・成長率の参照用）
    m_sales = sales.groupby("年月")["金額_円"].sum()
    m_profit = sales.groupby("年月")["粗利_円"].sum()

    # 前年同月
    py_ym = (month_start - pd.offsets.DateOffset(years=1)).strftime("%Y-%m")
    py_sales = float(m_sales.get(py_ym, 0.0))
    py_profit = float(m_profit.get(py_ym, 0.0))

    # 直近3ヶ月（確定月）の対前年成長率（合計比でノイズを緩和）
    prev3 = [(month_start - pd.offsets.MonthBegin(k)).strftime("%Y-%m") for k in range(1, 4)]
    cur3 = sum(float(m_sales.get(m, 0.0)) for m in prev3)
    py3 = sum(
        float(m_sales.get((pd.Timestamp(m + "-01") - pd.offsets.DateOffset(years=1)).strftime("%Y-%m"), 0.0))
        for m in prev3
    )
    growth = (cur3 / py3) if py3 else 1.0

    # 中央値＝「実績ラン率」と「季節ベース(前年同月×成長率)」を進捗で加重ブレンド。
    # 月初(進捗小)は単日外挿が不安定なため季節ベース重視、月末に近づくほど実績重視。
    runrate_sales = mtd_sales / progress
    runrate_profit = mtd_profit / progress
    seasonal_sales = py_sales * growth if py_sales else runrate_sales
    seasonal_profit = py_profit * growth if py_profit else runrate_profit
    w = min(max(progress * 2.5, 0.2), 1.0)
    central_sales = w * runrate_sales + (1 - w) * seasonal_sales
    central_profit = w * runrate_profit + (1 - w) * seasonal_profit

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


# ---------------------------------------------------------------------------
# 今期（通期）着地見込み  ※会計期＝4月始まり（4月〜翌3月）と仮定
# ---------------------------------------------------------------------------
FISCAL_START_MONTH = 4


def _fiscal_months(as_of: pd.Timestamp):
    """as_of を含む会計期の12ヶ月（YYYY-MM の昇順）と期首Timestampを返す。"""
    fy = as_of.year if as_of.month >= FISCAL_START_MONTH else as_of.year - 1
    start = pd.Timestamp(year=fy, month=FISCAL_START_MONTH, day=1)
    months = [(start + pd.offsets.MonthBegin(i)).strftime("%Y-%m") for i in range(12)]
    return months, start


def _prev_year_ym(ym: str) -> str:
    return (pd.Timestamp(ym + "-01") - pd.offsets.DateOffset(years=1)).strftime("%Y-%m")


def fiscal_year_forecast(as_of: pd.Timestamp = TODAY) -> dict:
    """今期（通期）の着地見込み。
    確定月＝実績、当月＝月次見込み(中央)、残り月＝前年同月×成長率で推計。
    """
    sales = load_sales()
    msum = sales.groupby("年月").agg(売上=("金額_円", "sum"), 粗利=("粗利_円", "sum"))

    def g(ym: str, col: str) -> float:
        return float(msum[col].get(ym, 0.0)) if ym in msum.index else 0.0

    months, fy_start = _fiscal_months(as_of)
    cur_ym = as_of.strftime("%Y-%m")

    # 当月見込み（中央）
    mf = current_month_forecast(as_of)
    cur_s = mf["見込_売上"]["中央"]
    cur_p = mf["見込_粗利"]["中央"]

    done = [ym for ym in months if ym < cur_ym]      # 確定月
    future = [ym for ym in months if ym > cur_ym]    # 残り月

    locked_s = sum(g(ym, "売上") for ym in done)
    locked_p = sum(g(ym, "粗利") for ym in done)

    # 成長率＝確定月の対前年（同月合計比）。前年データが無ければ1.0。
    py_done_s = sum(g(_prev_year_ym(ym), "売上") for ym in done)
    growth = (locked_s / py_done_s) if py_done_s else 1.0

    # 残り月＝前年同月×成長率
    fut_s = sum(g(_prev_year_ym(ym), "売上") * growth for ym in future)
    fut_p = sum(g(_prev_year_ym(ym), "粗利") * growth for ym in future)

    variable_s = cur_s + fut_s       # 未確定（当月＋残り）
    variable_p = cur_p + fut_p
    total_s = locked_s + variable_s
    total_p = locked_p + variable_p

    swing, beta = 0.06, 0.55         # 未確定分にのみシナリオ幅を適用
    range_s = {
        "弱気": locked_s + variable_s * (1 - swing),
        "中央": total_s,
        "強気": locked_s + variable_s * (1 + swing),
    }
    range_p = {
        "弱気": locked_p + variable_p * (1 - swing * beta),
        "中央": total_p,
        "強気": locked_p + variable_p * (1 + swing * beta),
    }

    # 前年度（通期）実績
    pfy_s = sum(g(_prev_year_ym(ym), "売上") for ym in months)
    pfy_p = sum(g(_prev_year_ym(ym), "粗利") for ym in months)

    # 月次系列（グラフ用）：確定/当月見込/残り見込
    series = []
    for ym in months:
        if ym < cur_ym:
            series.append({"年月": ym, "区分": "実績", "売上": g(ym, "売上")})
        elif ym == cur_ym:
            series.append({"年月": ym, "区分": "当月見込", "売上": cur_s})
        else:
            series.append({"年月": ym, "区分": "残り見込", "売上": g(_prev_year_ym(ym), "売上") * growth})

    return {
        "会計期ラベル": f"{fy_start.year}年度（{fy_start.year}年4月〜{fy_start.year+1}年3月）",
        "基準日": as_of.strftime("%Y-%m-%d"),
        "確定月数": len(done),
        "残り月数": len(future),
        "確定_売上": locked_s,
        "確定_粗利": locked_p,
        "見込_売上": range_s,
        "見込_粗利": range_p,
        "成長率": growth,
        "前年度_売上": pfy_s,
        "前年度_粗利": pfy_p,
        "前年比_売上": (total_s / pfy_s - 1) if pfy_s else np.nan,
        "前年比_粗利": (total_p / pfy_p - 1) if pfy_p else np.nan,
        "月次系列": series,
    }


def format_fiscal(f: dict) -> str:
    from .loader import yen

    s = f["見込_売上"]
    p = f["見込_粗利"]
    lines = [
        f"■ 今期（{f['会計期ラベル']}）着地見込み（基準日 {f['基準日']}）",
        f"・進捗：確定 {f['確定月数']}ヶ月＋当月見込＋残り {f['残り月数']}ヶ月推計",
        f"・確定分（実績）：売上 {yen(f['確定_売上'])} / 粗利 {yen(f['確定_粗利'])}",
        "・通期着地見込み（未確定分に相場シナリオ±6%）：",
        f"    売上  弱気 {yen(s['弱気'])} ／ 中央 {yen(s['中央'])} ／ 強気 {yen(s['強気'])}",
        f"    粗利  弱気 {yen(p['弱気'])} ／ 中央 {yen(p['中央'])} ／ 強気 {yen(p['強気'])}",
        f"・前提：残り月は前年同月×成長率 {f['成長率']*100:.1f}%（確定月の対前年）で推計",
        f"・前年度（通期）：売上 {yen(f['前年度_売上'])} / 粗利 {yen(f['前年度_粗利'])}",
        f"・前年度比（中央）：売上 {f['前年比_売上']*100:+.1f}% / 粗利 {f['前年比_粗利']*100:+.1f}%",
    ]
    return "\n".join(lines)
