"""サブ機能：相場感応度（相場が ±X% で利益はどう動くか）。

売上は相場にほぼ線形。粗利は原価も相場に連動して動くため、
売上ほどには増減しない（感応度を profit_beta で表現）。
基準は当月の着地見込み（中央シナリオ）。
"""
from __future__ import annotations

import numpy as np

from .forecast import current_month_forecast
from .loader import TODAY, month_label


def market_sensitivity(
    deltas: list[float] | None = None, profit_beta: float = 0.55, as_of=TODAY
) -> dict:
    """相場変動 deltas（例 [-0.10,-0.05,0,0.05,0.10]）に対する売上・粗利。"""
    if deltas is None:
        deltas = [-0.10, -0.05, 0.0, 0.05, 0.10]
    fc = current_month_forecast(as_of)
    base_sales = fc["見込_売上"]["中央"]
    base_profit = fc["見込_粗利"]["中央"]

    rows = []
    for d in deltas:
        rows.append(
            {
                "相場変動": d,
                "売上": base_sales * (1 + d),
                "粗利": base_profit * (1 + d * profit_beta),
                "売上増減": base_sales * d,
                "粗利増減": base_profit * d * profit_beta,
            }
        )
    return {
        "年月ラベル": fc["年月ラベル"],
        "基準_売上": base_sales,
        "基準_粗利": base_profit,
        "profit_beta": profit_beta,
        "rows": rows,
    }


def format_sensitivity(s: dict, focus_delta: float = 0.10) -> str:
    from .loader import yen

    row = min(s["rows"], key=lambda r: abs(r["相場変動"] - focus_delta))
    lines = [
        f"■ 相場感応度（基準：{s['年月ラベル']} 着地見込み・中央）",
        f"・基準：売上 {yen(s['基準_売上'])} / 粗利 {yen(s['基準_粗利'])}",
        f"・相場 {focus_delta*100:+.0f}% のとき：",
        f"    売上 {yen(row['売上'])}（{yen(row['売上増減'])}）",
        f"    粗利 {yen(row['粗利'])}（{yen(row['粗利増減'])}）",
        f"・前提：粗利の相場感応 β={s['profit_beta']}（原価も相場連動のため売上ほど動かない）",
    ]
    return "\n".join(lines)
