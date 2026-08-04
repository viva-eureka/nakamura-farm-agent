"""計算関数群（すべての数値はここで算出）。

LLMには一切計算させない。各関数の結果テキスト（format_*）を
プロンプトに埋め込んで渡す設計。
"""
from .customer import (
    customer_ranking,
    customer_trend,
    format_customer,
    margin_alerts,
)
from .forecast import (
    current_month_forecast,
    fiscal_year_forecast,
    format_fiscal,
    format_forecast,
    monthly_actuals_series,
)
from .loader import (
    data_ready,
    load_customers,
    load_market,
    load_purchases,
    load_sales,
    load_yield,
    month_label,
    yen,
)
from .profit_bridge import format_bridge, prev_month, profit_bridge
from .sensitivity import format_sensitivity, market_sensitivity
from .yield_analysis import (
    format_yield,
    low_yield_lots,
    monthly_yield,
)

__all__ = [
    "current_month_forecast",
    "fiscal_year_forecast",
    "format_fiscal",
    "format_forecast",
    "monthly_actuals_series",
    "profit_bridge",
    "format_bridge",
    "prev_month",
    "market_sensitivity",
    "format_sensitivity",
    "customer_trend",
    "customer_ranking",
    "margin_alerts",
    "format_customer",
    "monthly_yield",
    "low_yield_lots",
    "format_yield",
    "load_sales",
    "load_purchases",
    "load_yield",
    "load_market",
    "load_customers",
    "data_ready",
    "month_label",
    "yen",
]
