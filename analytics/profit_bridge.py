"""主役2：前月比の粗利差を「数量 / 相場(単価) / 歩留」に要因分解。

分解モデル（恒等式・残差ゼロ）:
    粗利 = 数量Q(kg) × 単位粗利m(円/kg)     （m = 平均単価 − 平均原価）
    ΔProfit = Profit(当月) − Profit(前月)
      ・数量要因   = ΔQ × m(前月)
      ・(単価差の総額) = Q(当月) × Δm   … これを次の2つに分割
          - 歩留要因 = Q(当月) × ( − 原価(前月) × (歩留(前月)/歩留(当月) − 1) )
                       ※歩留低下→実効原価上昇→単位粗利減 を表現
          - 相場(単価)要因 = Q(当月) × Δm − 歩留要因（残り＝市況スプレッド）
    → 数量要因 + 相場要因 + 歩留要因 = ΔProfit（厳密に一致）

数値はすべてここで計算。LLMは要約のみ。
"""
from __future__ import annotations

import pandas as pd

from .loader import load_sales, load_yield, month_label


def _month_metrics(ym: str) -> dict:
    sales = load_sales()
    yld = load_yield()
    s = sales[sales["年月"] == ym]
    q = float(s["数量kg"].sum())
    rev = float(s["金額_円"].sum())
    cost = float(s["原価_円"].sum())
    profit = float(s["粗利_円"].sum())
    y = yld[yld["年月"] == ym]
    # 歩留は重量加重平均（原料出庫kgで加重）
    if not y.empty and y["原料出庫kg"].sum() > 0:
        yield_frac = float(
            (y["製品入庫kg"].sum() / y["原料出庫kg"].sum())
        )
    else:
        yield_frac = float(yld["製品入庫kg"].sum() / yld["原料出庫kg"].sum())
    return {
        "年月": ym,
        "数量kg": q,
        "売上": rev,
        "原価": cost,
        "粗利": profit,
        "単価": rev / q if q else 0.0,
        "原価単価": cost / q if q else 0.0,
        "単位粗利": profit / q if q else 0.0,
        "歩留": yield_frac,
    }


def prev_month(ym: str) -> str:
    ts = pd.Timestamp(ym + "-01")
    return (ts - pd.offsets.MonthBegin(1)).strftime("%Y-%m")


def profit_bridge(target_ym: str, base_ym: str | None = None) -> dict:
    """target_ym の粗利を base_ym（既定は前月）と比較して要因分解。"""
    base_ym = base_ym or prev_month(target_ym)
    cur = _month_metrics(target_ym)
    prev = _month_metrics(base_ym)

    q1, q0 = cur["数量kg"], prev["数量kg"]
    m1, m0 = cur["単位粗利"], prev["単位粗利"]
    c0 = prev["原価単価"]
    y1, y0 = cur["歩留"], prev["歩留"]

    delta_profit = cur["粗利"] - prev["粗利"]

    # 1) 数量要因
    f_volume = (q1 - q0) * m0
    # 単価差の総額
    unit_total = q1 * (m1 - m0)
    # 2) 歩留要因（歩留低下で実効原価上昇→粗利減）
    yield_cost_delta = c0 * (y0 / y1 - 1) if y1 else 0.0  # 原価単価の増加分
    f_yield = q1 * (-yield_cost_delta)
    # 3) 相場(単価)要因＝残り
    f_market = unit_total - f_yield

    return {
        "対象月": target_ym,
        "対象月ラベル": month_label(target_ym),
        "比較月": base_ym,
        "比較月ラベル": month_label(base_ym),
        "粗利_対象": cur["粗利"],
        "粗利_比較": prev["粗利"],
        "粗利差": delta_profit,
        "要因": {
            "数量要因": f_volume,
            "相場(単価)要因": f_market,
            "歩留要因": f_yield,
        },
        "明細": {
            "数量kg": (q0, q1),
            "単位粗利_円per_kg": (m0, m1),
            "歩留": (y0, y1),
        },
    }


def format_bridge(b: dict) -> str:
    """UI／LLM用の計算結果テキスト。"""
    from .loader import yen

    f = b["要因"]
    q0, q1 = b["明細"]["数量kg"]
    m0, m1 = b["明細"]["単位粗利_円per_kg"]
    y0, y1 = b["明細"]["歩留"]

    def sign(v: float) -> str:
        return f"{'＋' if v >= 0 else '−'}{yen(abs(v))}"

    # 寄与の大きい順
    ranked = sorted(f.items(), key=lambda kv: abs(kv[1]), reverse=True)
    top = ranked[0][0]

    lines = [
        f"■ {b['対象月ラベル']} の粗利：前月（{b['比較月ラベル']}）比 {sign(b['粗利差'])}",
        f"（{yen(b['粗利_比較'])} → {yen(b['粗利_対象'])}）",
        "・要因分解：",
        f"    数量要因       {sign(f['数量要因'])}",
        f"    相場(単価)要因 {sign(f['相場(単価)要因'])}",
        f"    歩留要因       {sign(f['歩留要因'])}",
        f"・最大要因：{top}",
        "・裏付け：",
        f"    販売数量 {q0:,.0f}kg → {q1:,.0f}kg（{(q1/q0-1)*100:+.1f}%）",
        f"    単位粗利 {m0:.1f} → {m1:.1f} 円/kg",
        f"    歩留     {y0*100:.1f}% → {y1*100:.1f}%",
    ]
    return "\n".join(lines)
