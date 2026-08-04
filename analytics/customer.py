"""サブ機能：得意先別の粗利推移＋悪化アラート。

主力1社に集中しているため、主力の粗利率悪化は全体に直結。
直近の粗利率が過去平均を一定以上下回る得意先をアラート。
"""
from __future__ import annotations

import pandas as pd

from .loader import load_sales, month_label


def customer_trend(customer: str | None = None) -> pd.DataFrame:
    """得意先×年月の売上・粗利・粗利率。customer 指定でその1社に絞る。"""
    sales = load_sales()
    if customer:
        sales = sales[sales["得意先"] == customer]
    g = (
        sales.groupby(["得意先", "年月"])
        .agg(売上=("金額_円", "sum"), 粗利=("粗利_円", "sum"))
        .reset_index()
    )
    g["粗利率"] = g["粗利"] / g["売上"]
    return g


def customer_ranking() -> pd.DataFrame:
    """得意先別の売上・粗利・粗利率（全期間）。"""
    sales = load_sales()
    g = (
        sales.groupby("得意先")
        .agg(売上=("金額_円", "sum"), 粗利=("粗利_円", "sum"))
        .reset_index()
    )
    g["粗利率"] = g["粗利"] / g["売上"]
    g["売上構成比"] = g["売上"] / g["売上"].sum()
    return g.sort_values("売上", ascending=False).reset_index(drop=True)


def margin_alerts(recent_n: int = 3, drop_threshold_pt: float = 1.0) -> list[dict]:
    """直近 recent_n ヶ月の粗利率が、それ以前の平均を
    drop_threshold_pt（%pt）以上下回る得意先を抽出。"""
    tr = customer_trend()
    months = sorted(tr["年月"].unique())
    if len(months) < recent_n + 1:
        return []
    recent = set(months[-recent_n:])
    alerts = []
    for cust, sub in tr.groupby("得意先"):
        rec = sub[sub["年月"].isin(recent)]
        base = sub[~sub["年月"].isin(recent)]
        if rec.empty or base.empty:
            continue
        rec_rate = rec["粗利"].sum() / rec["売上"].sum()
        base_rate = base["粗利"].sum() / base["売上"].sum()
        drop_pt = (base_rate - rec_rate) * 100
        if drop_pt >= drop_threshold_pt:
            alerts.append(
                {
                    "得意先": cust,
                    "直近粗利率": rec_rate,
                    "従来粗利率": base_rate,
                    "低下pt": drop_pt,
                    "直近売上": float(rec["売上"].sum()),
                }
            )
    return sorted(alerts, key=lambda a: a["低下pt"], reverse=True)


def format_customer(customer: str) -> str:
    from .loader import yen

    tr = customer_trend(customer)
    if tr.empty:
        return f"得意先『{customer}』のデータが見つかりませんでした。"
    tr = tr.sort_values("年月")
    first, last = tr.iloc[0], tr.iloc[-1]
    total_rev = tr["売上"].sum()
    total_prof = tr["粗利"].sum()
    lines = [
        f"■ {customer} の粗利推移",
        f"・期間合計：売上 {yen(total_rev)} / 粗利 {yen(total_prof)}（粗利率 {total_prof/total_rev*100:.1f}%）",
        f"・{month_label(first['年月'])}：粗利率 {first['粗利率']*100:.1f}%"
        f" → {month_label(last['年月'])}：粗利率 {last['粗利率']*100:.1f}%",
    ]
    alerts = [a for a in margin_alerts() if a["得意先"] == customer]
    if alerts:
        a = alerts[0]
        lines.append(
            f"・⚠ 直近3ヶ月の粗利率が従来比 {a['低下pt']:.1f}pt 低下"
            f"（{a['従来粗利率']*100:.1f}%→{a['直近粗利率']*100:.1f}%）"
        )
    else:
        lines.append("・直近の粗利率に大きな悪化アラートはありません。")
    return "\n".join(lines)
