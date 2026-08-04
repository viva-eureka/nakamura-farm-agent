"""LLMアダプタ共通インターフェース。

すべてのプロバイダは `LLMProvider` を実装し、
`complete(system, user) -> str` を提供する。

設計方針（重要）:
  - LLMは「日本語での説明・要約・示唆」だけを担当する。
  - 数値計算は必ず /analytics 側（Python）で行い、その結果を
    プロンプトに埋め込んで渡す（ハルシネーション防止）。
"""
from __future__ import annotations

import abc


class LLMProvider(abc.ABC):
    """推論エンジンの共通IF。"""

    name: str = "base"

    @abc.abstractmethod
    def complete(self, system: str, user: str) -> str:
        """system プロンプトと user メッセージを受け取り、応答テキストを返す。"""
        raise NotImplementedError

    @property
    def available(self) -> bool:
        """APIキー等が揃っていて実呼び出しが可能か。"""
        return True


class EchoProvider(LLMProvider):
    """APIキー未設定でもデモが動くフォールバック。

    実際のLLM呼び出しは行わず、渡された計算結果（user側に整形済み）を
    そのまま整形して返す。「数値はコードで計算」という本アプリの原則上、
    キーが無くても主役機能のデモは成立する。
    """

    name = "echo(フォールバック)"

    def complete(self, system: str, user: str) -> str:
        return (
            "※ LLM APIキーが未設定のため、簡易フォールバック応答を表示しています。\n"
            "（.env に ANTHROPIC_API_KEY 等を設定すると、日本語の要約・示唆が自動生成されます）\n\n"
            + user
        )

    @property
    def available(self) -> bool:
        return True
