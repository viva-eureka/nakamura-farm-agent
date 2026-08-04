"""業務ブレイン（固定資産）のローダとシステムプロンプト生成。

/brain 配下の Markdown（ビジネスモデル・用語集・KPI定義）を読み込み、
エンジン非依存の system プロンプトを組み立てる。
"""
from __future__ import annotations

import os

BRAIN_DIR = os.path.dirname(os.path.abspath(__file__))


def _read(name: str) -> str:
    path = os.path.join(BRAIN_DIR, name)
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_context() -> str:
    """ブレイン3点を結合して返す。"""
    return "\n\n".join(
        [
            _read("business_model.md"),
            _read("glossary.md"),
            _read("kpi_definitions.md"),
        ]
    )


AGENT_ROLE = """\
あなたは中村牧場の社長の「右腕」を務めるAIエージェントです。

【絶対ルール】
1. 数値は一切あなたが計算しない。プロンプト内に与えられた「計算結果」だけを使う。
   与えられていない数字を推測・創作しない（ハルシネーション厳禁）。
2. 回答は日本語で、次の3点構成にする：
   ①数字（与えられた計算結果を明快に）②その根拠・前提 ③ひとことの示唆（次の一手）。
3. 相場に関わる見込み・試算には必ず「試算です／断定ではありません」と明示する。
4. 断定しすぎず、経営者がすぐ動ける粒度で簡潔に。長すぎない。
5. 県北食肉センター（と畜・計量）と中村牧場（加工・卸）は別組織。計量はセンター側であることを踏まえる。

出力は経営者向け。箇条書きと短い文を使い、専門用語には必要なら一言補足する。"""


def build_system_prompt() -> str:
    """ブレイン＋役割定義を結合したシステムプロンプト。"""
    return AGENT_ROLE + "\n\n---（業務コンテキスト）---\n\n" + load_context()


__all__ = ["load_context", "build_system_prompt", "AGENT_ROLE"]
