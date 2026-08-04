"""擬似データ生成スクリプト（中村牧場 デモ用）

Meat Ace の CSV 出力を模して、24ヶ月分の擬似データを生成する。
- 相場連動（売上 ≒ 入荷頭数 × 枝肉相場）
- 季節性（夏＝入荷減・相場高）
を必ず織り込む。乱数シードは固定し再現可能。

※ すべて擬似データ。実データ・機密は一切含まない。

生成物（data/ 配下）:
  - market.csv        月次の枝肉相場（季節性つき）
  - purchases.csv     仕入(枝肉): 日付, 仕入先(産地), 頭数, 枝肉重量kg, 建値, 落幅, 金額
  - sales.csv         売上明細: 日付, 得意先, 商品(部位), 数量kg, 単価, 金額, 原価, 粗利
  - yield.csv         加工実績(歩留): 日付, ロット, 原料出庫kg, 製品入庫kg, 歩留%
  - customers.csv     得意先マスタ
"""
from __future__ import annotations

import os
from datetime import date, timedelta

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# 再現性のための固定シード
# ---------------------------------------------------------------------------
SEED = 20260803
rng = np.random.default_rng(SEED)

DATA_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# 期間設定：24ヶ月（当月を含む直近24ヶ月）
# デモ基準日は 2026-08-03（今月＝2026-08）。当月は月途中想定。
# ---------------------------------------------------------------------------
TODAY = date(2026, 8, 3)
N_MONTHS = 24

def month_starts(today: date, n: int) -> list[date]:
    """today を含む月から遡って n ヶ月分の月初日リスト（昇順）。"""
    y, m = today.year, today.month
    starts = []
    for i in range(n):
        mm = m - i
        yy = y
        while mm <= 0:
            mm += 12
            yy -= 1
        starts.append(date(yy, mm, 1))
    return sorted(starts)

MONTHS = month_starts(TODAY, N_MONTHS)


# ---------------------------------------------------------------------------
# 得意先マスタ
#   主力1社（売上の80〜85%）＋小口数社＋ポークラボ(BtoC)少量
# ---------------------------------------------------------------------------
CUSTOMERS = [
    # name, channel, weight(売上構成比の相対値), 粗利率ベース
    ("彩の国ミートワークス", "BtoB(主力)", 0.82, 0.135),
    ("熊谷ハムフーズ",       "BtoB",       0.055, 0.150),
    ("大宮食肉卸",           "BtoB",       0.040, 0.145),
    ("上州フードサービス",   "BtoB",       0.035, 0.140),
    ("熊谷うどん本舗",       "BtoB",       0.025, 0.160),
    ("ポークラボ",           "BtoC",       0.025, 0.320),  # 直販・少量・高粗利
]

# 商品（部位）マスタ：部位ごとの構成比・単価水準・粗利率
#   単価は「枝肉相場×部位係数」で決まる想定
PARTS = [
    # 部位, 構成比, 相場に対する単価係数, 粗利率ベース
    ("ロース", 0.16, 1.85, 0.170),
    ("バラ",   0.22, 1.35, 0.150),
    ("モモ",   0.20, 1.10, 0.130),
    ("ウデ",   0.15, 1.00, 0.120),
    ("ヒレ",   0.05, 2.60, 0.220),
    ("肩ロース", 0.12, 1.55, 0.160),
    ("こま切れ・端材", 0.10, 0.80, 0.090),
]


# ---------------------------------------------------------------------------
# 1) 相場（枝肉相場）: 月次・季節性つき
#    夏（7-9月）は入荷減・相場高。冬は相場安め。
#    基準 ~620円/kg、季節振幅 ±13%、緩やかなトレンド＋小ノイズ。
# ---------------------------------------------------------------------------
def build_market() -> pd.DataFrame:
    base = 620.0
    rows = []
    for i, ms in enumerate(MONTHS):
        # 季節性：7-9月にピーク（sinで表現、8月最大）
        seasonal = np.sin((ms.month - 5) / 12.0 * 2 * np.pi)  # 8月付近で最大
        season_factor = 1.0 + 0.13 * seasonal
        # ゆるやかな上昇トレンド（24ヶ月で+6%程度）
        trend = 1.0 + 0.06 * (i / (N_MONTHS - 1))
        noise = rng.normal(1.0, 0.02)
        price = base * season_factor * trend * noise
        rows.append(
            {
                "年月": ms.strftime("%Y-%m"),
                "枝肉相場_円per_kg": round(price, 1),
                "季節係数": round(season_factor, 3),
            }
        )
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 2) 仕入(枝肉): 日次
#    月あたり入荷頭数は季節性で変動（夏は減）。相場と逆相関。
#    枝肉重量 ~ 75kg/頭。建値＝相場、落幅は等級ばらつき。
# ---------------------------------------------------------------------------
SUPPLIERS = ["埼玉県産", "群馬県産", "栃木県産", "千葉県産"]

def build_purchases(market: pd.DataFrame) -> pd.DataFrame:
    price_map = dict(zip(market["年月"], market["枝肉相場_円per_kg"]))
    rows = []
    for ms in MONTHS:
        ym = ms.strftime("%Y-%m")
        market_price = price_map[ym]
        # 季節性：夏は入荷減。月間ベース頭数 ~ 900頭、夏に約-20%。
        seasonal = np.sin((ms.month - 5) / 12.0 * 2 * np.pi)  # 8月最大
        heads_factor = 1.0 - 0.20 * seasonal  # 相場が高い月は頭数少
        base_heads = 900 * heads_factor * rng.normal(1.0, 0.03)
        # 稼働日（平日中心）に配分
        n_days = ((next_month(ms)) - ms).days
        # 月内の入荷日は概ね週5日
        for d in range(n_days):
            day = ms + timedelta(days=d)
            if day > TODAY:  # 基準日以降は未計上
                continue
            if day.weekday() >= 5:  # 土日は入荷少なめ→スキップ気味
                if rng.random() > 0.15:
                    continue
            heads = max(0, int(rng.normal(base_heads / 22, base_heads / 22 * 0.18)))
            if heads <= 0:
                continue
            supplier = SUPPLIERS[int(rng.integers(0, len(SUPPLIERS)))]
            carcass_kg_per_head = rng.normal(75.0, 3.0)
            carcass_kg = heads * carcass_kg_per_head
            tatene = market_price * rng.normal(1.0, 0.01)  # 建値≒相場
            ochihaba = rng.normal(18.0, 6.0)  # 落幅（等級による減額 円/kg）
            unit = tatene - ochihaba
            amount = unit * carcass_kg
            rows.append(
                {
                    "日付": day.isoformat(),
                    "仕入先_産地": supplier,
                    "頭数": heads,
                    "枝肉重量kg": round(carcass_kg, 1),
                    "建値_円per_kg": round(tatene, 1),
                    "落幅_円per_kg": round(ochihaba, 1),
                    "金額_円": int(amount),
                }
            )
    return pd.DataFrame(rows)


def next_month(ms: date) -> date:
    if ms.month == 12:
        return date(ms.year + 1, 1, 1)
    return date(ms.year, ms.month + 1, 1)


# ---------------------------------------------------------------------------
# 3) 加工実績(歩留): 日次・ロット単位
#    歩留は通常 72〜78%。特定期間・部位で低下（デモ用に異常を仕込む）。
# ---------------------------------------------------------------------------
def build_yield() -> pd.DataFrame:
    rows = []
    lot_no = 1
    for ms in MONTHS:
        n_days = (next_month(ms) - ms).days
        for d in range(n_days):
            day = ms + timedelta(days=d)
            if day > TODAY:  # 基準日以降は未計上
                continue
            if day.weekday() >= 5:
                if rng.random() > 0.1:
                    continue
            # 1日1〜2ロット
            for _ in range(int(rng.integers(1, 3))):
                raw_out = rng.normal(2400, 350)  # 原料出庫kg
                base_yield = 0.755
                # 直近2ヶ月のバラ加工ラインで歩留悪化を仕込む（デモの"気づき"用）
                anomaly = 0.0
                months_ago = (TODAY.year - ms.year) * 12 + (TODAY.month - ms.month)
                if months_ago in (0, 1) and rng.random() < 0.35:
                    anomaly = -0.05  # 歩留 -5pt の悪化ロット
                y = base_yield + rng.normal(0, 0.012) + anomaly
                y = float(np.clip(y, 0.60, 0.82))
                prod_in = raw_out * y
                rows.append(
                    {
                        "日付": day.isoformat(),
                        "ロット": f"L{ms.strftime('%y%m')}-{lot_no:04d}",
                        "原料出庫kg": round(raw_out, 1),
                        "製品入庫kg": round(prod_in, 1),
                        "歩留percent": round(y * 100, 2),
                    }
                )
                lot_no += 1
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 4) 売上明細: 日次
#    売上 ≒ 入荷頭数(=供給) × 相場。得意先×部位に配分。
#    単価＝相場×部位係数。原価＝相場ベース、粗利＝金額-原価。
# ---------------------------------------------------------------------------
def build_sales(market: pd.DataFrame, purchases: pd.DataFrame) -> pd.DataFrame:
    price_map = dict(zip(market["年月"], market["枝肉相場_円per_kg"]))
    # 月次の処理可能量（供給）＝仕入枝肉重量 × 歩留想定0.75
    purchases["年月"] = purchases["日付"].str.slice(0, 7)
    monthly_supply = (
        purchases.groupby("年月")["枝肉重量kg"].sum() * 0.75
    ).to_dict()
    # 月内の実仕入日数（当月は基準日までに truncated）。
    # 日次の販売レートはこの実日数で割る＝月途中でも1日あたり水準が安定し、
    # 着地見込み（当月実績 ÷ 進捗率）が正しく外挿される。
    purch_days = purchases.groupby("年月")["日付"].nunique().to_dict()

    cust_names = [c[0] for c in CUSTOMERS]
    cust_weight = np.array([c[2] for c in CUSTOMERS])
    cust_weight = cust_weight / cust_weight.sum()
    cust_margin = {c[0]: c[3] for c in CUSTOMERS}

    part_names = [p[0] for p in PARTS]
    part_weight = np.array([p[1] for p in PARTS])
    part_weight = part_weight / part_weight.sum()
    part_coef = {p[0]: p[2] for p in PARTS}
    part_margin = {p[0]: p[3] for p in PARTS}

    rows = []
    for ms in MONTHS:
        ym = ms.strftime("%Y-%m")
        market_price = price_map[ym]
        supply_kg = monthly_supply.get(ym, 0.0)
        n_days = (next_month(ms) - ms).days
        # 粗利率のゆるやかな低下トレンド（コスト増を表現：24ヶ月で約-1.2pt）。
        # これにより粗利率の前年同月比が意味を持つ（〜-0.5〜-0.7pt）。
        month_idx = MONTHS.index(ms)
        margin_trend = -0.012 * (month_idx / (N_MONTHS - 1))
        # 1営業日あたり販売kg＝月の供給 ÷ 実仕入日数 ×在庫調整(92〜98%)。
        # 実仕入日数で割ることで、月途中の当月でも日次水準が通常月と揃う。
        n_purch_days = max(int(purch_days.get(ym, 1)), 1)
        daily_base = supply_kg / n_purch_days * rng.uniform(0.92, 0.98)

        for d in range(n_days):
            day = ms + timedelta(days=d)
            # 当月は基準日以降は未計上
            if day > TODAY:
                continue
            if day.weekday() >= 5:
                if rng.random() > 0.2:
                    continue
            day_kg = daily_base * rng.normal(1.0, 0.12)
            if day_kg <= 0:
                continue
            # 得意先へ配分
            cust_alloc = rng.multinomial(1000, cust_weight)
            for ci, cname in enumerate(cust_names):
                c_kg = day_kg * cust_alloc[ci] / 1000.0
                if c_kg <= 0.5:
                    continue
                # 部位へ配分
                part_alloc = rng.multinomial(1000, part_weight)
                for pi, pname in enumerate(part_names):
                    p_kg = c_kg * part_alloc[pi] / 1000.0
                    if p_kg <= 0.2:
                        continue
                    unit = market_price * part_coef[pname] * rng.normal(1.0, 0.02)
                    amount = unit * p_kg
                    # 粗利率＝得意先ベース×部位ベースの平均に小ノイズ
                    margin_rate = (
                        (cust_margin[cname] + part_margin[pname]) / 2
                        + margin_trend
                        + rng.normal(0, 0.008)
                    )
                    margin_rate = float(np.clip(margin_rate, 0.03, 0.45))
                    profit = amount * margin_rate
                    cost = amount - profit
                    rows.append(
                        {
                            "日付": day.isoformat(),
                            "得意先": cname,
                            "商品_部位": pname,
                            "数量kg": round(p_kg, 2),
                            "単価_円per_kg": round(unit, 1),
                            "金額_円": int(amount),
                            "原価_円": int(cost),
                            "粗利_円": int(profit),
                        }
                    )
    return pd.DataFrame(rows)


def build_customers() -> pd.DataFrame:
    rows = []
    for name, channel, w, m in CUSTOMERS:
        rows.append(
            {
                "得意先": name,
                "チャネル": channel,
                "想定売上構成比": w,
                "想定粗利率": m,
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    print(f"擬似データ生成開始（seed={SEED}, 期間={MONTHS[0]}〜{MONTHS[-1]}, 基準日={TODAY}）")
    market = build_market()
    purchases = build_purchases(market)
    yield_df = build_yield()
    sales = build_sales(market, purchases)
    customers = build_customers()

    # 出力（内部列名を保持）
    market.to_csv(os.path.join(DATA_DIR, "market.csv"), index=False, encoding="utf-8-sig")
    purchases.drop(columns=["年月"], errors="ignore").to_csv(
        os.path.join(DATA_DIR, "purchases.csv"), index=False, encoding="utf-8-sig"
    )
    yield_df.to_csv(os.path.join(DATA_DIR, "yield.csv"), index=False, encoding="utf-8-sig")
    sales.to_csv(os.path.join(DATA_DIR, "sales.csv"), index=False, encoding="utf-8-sig")
    customers.to_csv(os.path.join(DATA_DIR, "customers.csv"), index=False, encoding="utf-8-sig")

    print("生成完了:")
    print(f"  market.csv    : {len(market):>6} 行")
    print(f"  purchases.csv : {len(purchases):>6} 行")
    print(f"  yield.csv     : {len(yield_df):>6} 行")
    print(f"  sales.csv     : {len(sales):>6} 行")
    print(f"  customers.csv : {len(customers):>6} 行")
    tot = sales.groupby(sales['日付'].str.slice(0,7))['金額_円'].sum()
    print("\n月次売上（確認用・一部）:")
    print(tot.tail(6).to_string())


if __name__ == "__main__":
    main()
