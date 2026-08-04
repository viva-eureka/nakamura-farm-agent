# 中村牧場「社長の右腕」AI エージェント — お試しモックアップ

豚肉の卸・精肉加工を営む[中村牧場](https://nakamurabokujyou.com/)向けの、
**経営の問いに日本語で即答する**エージェントのデモ（Streamlit）。
販売管理パッケージ（Meat Ace）や計量器の“その先”＝**データ活用**を担う。

> 主役は次の2問：
> 1. **「今月の着地見込みは？」** — 入荷頭数(季節性)×相場でレンジ試算＋前年比
> 2. **「先月、利益が動いた主因は？」** — 粗利前月差を「数量 / 相場(単価) / 歩留」に分解

---

## 前提と仮定（重要）

- **すべて擬似データ**。実データ・機密は一切扱いません（`data/generate_data.py` が生成、乱数シード固定で再現可能）。
- **数値は必ずコード（`/analytics`）で計算**します。**LLMは日本語の説明・要約・示唆のみ**担当（ハルシネーション防止）。
- **相場に関わる回答は「試算です／断定ではありません」と明示**します。
- ビジネスモデル：**売上 ≒ 入荷頭数 × 枝肉相場**、**夏は入荷減・相場高**の季節性、**BtoB主体・主力ほぼ1社（売上の約8割）**。
- **役割の境界**：と畜〜枝肉計量は**県北食肉センター**（別組織）の管轄。本アプリが扱う歩留・粗利・取引は**中村牧場（加工〜卸）側**の数字。
- デモ基準日は **2026-08-03**（当月＝月途中の想定）。会計期の定義など未確定事項は、上記の仮定で進めています。

---

## セットアップ

```bash
cd nakamura-farm-agent   # このリポジトリの直下（Streamlitのmain file は app.py）

# 1) 依存インストール（仮想環境推奨）
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2) 擬似データ生成（data/ に CSV を出力・シード固定で再現可能）
python data/generate_data.py

# 3) APIキー設定（任意。未設定でも計算＋根拠表示は動作）
cp .env.example .env      # .env に ANTHROPIC_API_KEY 等を記入

# 4) 起動
streamlit run app.py
```

ブラウザで開いたら、上部の**ワンクリック例示ボタン**（主役2問＋サブ問）から試せます。
自由入力の質問にも対応（該当がなければデータサマリを渡してLLMが日本語で回答）。

---

## 推論エンジンの切替（Claude / OpenAI / Gemini）

共通インターフェース `complete(system, user) -> str`（`/engine`）で抽象化。
**来月これに載せ替え可**：`.env` の 1 行を書き換えるだけ。

```bash
LLM_PROVIDER=anthropic   # 既定（Claude）
# LLM_PROVIDER=openai    # GPT系
# LLM_PROVIDER=gemini    # Google Gemini
```

各プロバイダのキー（`ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY`）を `.env` に設定。
**キー未設定・SDK未導入の場合は自動でフォールバック**し、計算結果と根拠はそのまま表示されます。

---

## ディレクトリ構成

```
（リポジトリ直下）
├─ data/            擬似CSVと生成スクリプト（generate_data.py）
├─ engine/          LLMアダプタ（provider共通IF: complete(system, user) -> str）
├─ brain/           業務コンテキスト＝固定資産（ビジネスモデル/用語集/KPI定義/役割）
├─ analytics/       計算関数（着地見込み・利益要因分解・感度・得意先粗利・歩留）
├─ assistant.py     意図判定→計算→LLM要約 のオーケストレーション
├─ app.py           Streamlit本体（チャット＋例示ボタン＋グラフ）
├─ requirements.txt
├─ .env.example
├─ .gitignore
└─ README.md
```

### 機能一覧

| 機能 | 質問例 | 計算(コード) | グラフ |
|---|---|---|---|
| 主役1 着地見込み | 「今月の着地見込みは？」 | `analytics/forecast.py` | 実績＋見込みレンジ |
| 主役2 利益の主因 | 「先月、利益が動いた主因は？」 | `analytics/profit_bridge.py` | ウォーターフォール |
| 感度分析 | 「相場が+10%なら利益は？」 | `analytics/sensitivity.py` | 棒グラフ |
| 得意先粗利 | 「◯◯の粗利推移は？」 | `analytics/customer.py` | 粗利＋粗利率＋アラート |
| 歩留 | 「歩留が落ちてるロットは？」 | `analytics/yield_analysis.py` | 月次歩留＋基準線 |
| 自由Q&A | 上記以外 | データサマリをLLMへ | — |

---

## 擬似データの中身（24ヶ月）

| ファイル | 内容 |
|---|---|
| `market.csv` | 月次の枝肉相場（季節性：夏高・冬安） |
| `purchases.csv` | 仕入(枝肉)：日付/仕入先(産地)/頭数/枝肉重量kg/建値/落幅/金額 |
| `sales.csv` | 売上明細：日付/得意先/商品(部位)/数量kg/単価/金額/原価/粗利 |
| `yield.csv` | 加工実績(歩留)：日付/ロット/原料出庫kg/製品入庫kg/歩留% |
| `customers.csv` | 得意先マスタ（主力1社＋小口＋BtoC「ポークラボ」） |

相場連動・季節性・主力集中・歩留悪化ロットを織り込み済み（**シード固定で毎回同じ結果**）。

---

## 注意書き

- 本デモは**擬似データによる試算**であり、実際の経営数値・意思決定を保証するものではありません。
- APIキー等の秘密情報は `.env` で管理し、**コミットしないでください**（`.gitignore` 済み）。
