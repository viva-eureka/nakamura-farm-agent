"""擬似CSVの読み込みと共通ユーティリティ。

すべての計算関数はここ経由でデータを取得する。
CSVが無い場合は data/generate_data.py の実行を促す。
"""
from __future__ import annotations

import functools
import os

import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(_HERE), "data")

# デモ基準日（generate_data.py の TODAY と一致させる）
TODAY = pd.Timestamp("2026-08-03")


def _path(name: str) -> str:
    return os.path.join(DATA_DIR, name)


def _require(name: str) -> str:
    p = _path(name)
    if not os.path.exists(p):
        raise FileNotFoundError(
            f"{name} が見つかりません。先に擬似データを生成してください:\n"
            f"    python data/generate_data.py"
        )
    return p


@functools.lru_cache(maxsize=None)
def load_sales() -> pd.DataFrame:
    df = pd.read_csv(_require("sales.csv"))
    df["日付"] = pd.to_datetime(df["日付"])
    df["年月"] = df["日付"].dt.strftime("%Y-%m")
    return df


@functools.lru_cache(maxsize=None)
def load_purchases() -> pd.DataFrame:
    df = pd.read_csv(_require("purchases.csv"))
    df["日付"] = pd.to_datetime(df["日付"])
    df["年月"] = df["日付"].dt.strftime("%Y-%m")
    return df


@functools.lru_cache(maxsize=None)
def load_yield() -> pd.DataFrame:
    df = pd.read_csv(_require("yield.csv"))
    df["日付"] = pd.to_datetime(df["日付"])
    df["年月"] = df["日付"].dt.strftime("%Y-%m")
    return df


@functools.lru_cache(maxsize=None)
def load_market() -> pd.DataFrame:
    return pd.read_csv(_require("market.csv"))


@functools.lru_cache(maxsize=None)
def load_customers() -> pd.DataFrame:
    return pd.read_csv(_require("customers.csv"))


def data_ready() -> bool:
    return all(
        os.path.exists(_path(n))
        for n in ("sales.csv", "purchases.csv", "yield.csv", "market.csv", "customers.csv")
    )


def clear_cache() -> None:
    for fn in (load_sales, load_purchases, load_yield, load_market, load_customers):
        fn.cache_clear()


def yen(x: float) -> str:
    """円の見やすい整形（万円・百万円）。"""
    x = float(x)
    if abs(x) >= 1e8:
        return f"{x/1e8:.2f}億円"
    if abs(x) >= 1e4:
        return f"{x/1e4:,.0f}万円"
    return f"{x:,.0f}円"


def month_label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{y}年{int(m)}月"
