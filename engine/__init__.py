"""推論エンジン ファクトリ。

環境変数 `LLM_PROVIDER`（anthropic / openai / gemini）でエンジンを切替。
デフォルトは anthropic（Claude）。キー未設定・SDK未導入なら Echo にフォールバック。

    from engine import get_engine
    engine = get_engine()
    text = engine.complete(system_prompt, user_message)

来月の載せ替え：`.env` の `LLM_PROVIDER` を書き換えるだけ。
"""
from __future__ import annotations

import os

from .base import EchoProvider, LLMProvider
from .providers import AnthropicProvider, GeminiProvider, OpenAIProvider

_PROVIDERS = {
    "anthropic": AnthropicProvider,
    "claude": AnthropicProvider,
    "openai": OpenAIProvider,
    "gpt": OpenAIProvider,
    "gemini": GeminiProvider,
    "google": GeminiProvider,
}


def get_engine(provider: str | None = None) -> LLMProvider:
    """設定に基づき LLMProvider を返す。使用不可なら EchoProvider。"""
    key = (provider or os.getenv("LLM_PROVIDER", "anthropic")).strip().lower()
    cls = _PROVIDERS.get(key, AnthropicProvider)
    engine = cls()
    if not engine.available:
        return EchoProvider()
    return engine


def describe_engine() -> str:
    """現在の設定でどのエンジンが使われるかの説明文字列（UI表示用）。"""
    requested = os.getenv("LLM_PROVIDER", "anthropic")
    engine = get_engine()
    if isinstance(engine, EchoProvider):
        return f"設定={requested} / 実効=Echo（キー未設定のためフォールバック中）"
    return f"設定={requested} / 実効={engine.name}"


__all__ = ["get_engine", "describe_engine", "LLMProvider"]
