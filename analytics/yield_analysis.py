"""サブ機能：歩留が落ちているロット／期間の抽出。

歩留 = 製品入庫kg / 原料出庫kg。基準（既定75%）を下回るロットや、
直近で悪化している月を抽出する。

注意：歩留は中村牧場（加工〜卸）側の指標。と畜・枝肉計量は
県北食肉センターの管轄で、本指標とは別レイヤー。
"""
from __future__ import annotations

import pandas as pd

from .loader import load_yield, month_label

BENCHMARK = 0.75  # 歩留基準（75%）


def monthly_yield() -> pd.DataFrame:
    """月次の加重平均歩留。"""
    y = load_yield()
    g = y.groupby("年月").apply(
        lambda d: pd.Series(
            {
                "原料出庫kg": d["原料出庫kg"].sum(),
                "製品入庫kg": d["製品入庫kg"].sum(),
                "歩留": d["製品入庫kg"].sum() / d["原料出庫kg"].sum(),
                "ロット数": len(d),
            }
        ),
        include_groups=False,
    )
    return g.reset_index()


def low_yield_lots(threshold: float = BENCHMARK, recent_months: int = 2) -> pd.DataFrame:
    """直近 recent_months ヶ月で threshold を下回るロットを抽出（悪い順）。"""
    y = load_yield().copy()
    months = sorted(y["年月"].unique())
    recent = set(months[-recent_months:])
    y = y[y["年月"].isin(recent)]
    y["歩留"] = y["製品入庫kg"] / y["原料出庫kg"]
    low = y[y["歩留"] < threshold].copy()
    low = low.sort_values("歩留")
    return low[["日付", "年月", "ロット", "原料出庫kg", "製品入庫kg", "歩留"]]


def format_yield(threshold: float = BENCHMARK) -> str:
    my = monthly_yield().sort_values("年月")
    low = low_yield_lots(threshold)
    recent = my.iloc[-1]
    prev = my.iloc[-2] if len(my) >= 2 else recent
    lines = [
        f"■ 歩留の状況（基準 {threshold*100:.0f}%）",
        f"・直近月 {month_label(recent['年月'])}：歩留 {recent['歩留']*100:.1f}%"
        f"（前月 {prev['歩留']*100:.1f}%）",
        f"・直近2ヶ月で基準未満のロット：{len(low)}件",
    ]
    if not low.empty:
        worst = low.iloc[0]
        # 原料換算の損失（基準比）
        loss_kg = (threshold - worst["歩留"]) * worst["原料出庫kg"]
        lines.append(
            f"・最悪ロット：{worst['ロット']}（{worst['日付'].strftime('%m/%d')}）"
            f" 歩留 {worst['歩留']*100:.1f}% → 基準比 約{loss_kg:.0f}kg の製品ロス相当"
        )
        # ロット番号の接頭（月）ごとに件数
        by_month = low.groupby("年月").size()
        dist = " / ".join(f"{month_label(m)} {n}件" for m, n in by_month.items())
        lines.append(f"・分布：{dist}")
    else:
        lines.append("・直近で基準を大きく下回るロットはありません。")
    return "\n".join(lines)
