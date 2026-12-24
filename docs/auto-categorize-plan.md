# 取引カテゴリ・支払方法の自動推測機能 — 実装計画書

## 概要

取引登録時に `description`（説明）を入力すると、過去の取引履歴に基づいて
**カテゴリ** と **支払方法** を推測し、**提案チップ**として表示する機能を実装する。

### UX 方針

- **自動セットは一切しない**。信頼度に関わらず、常にチップとして提案を表示する
- ユーザーがチップをタップして初めてフォームに値がセットされる
- 1タップで適用、既にセレクトで選択済みの値はチップ適用で上書き

### 3段階フォールバック戦略

| 段階 | 手法 | 条件 |
|------|------|------|
| 1st | SQLテキストマッチ | 過去に同一 or 類似の description がある場合 |
| 2nd | Embedding + ベクトル検索 | テキストマッチで見つからず、意味的に近い取引がある場合 |
| 3rd | LLM推論 | 1st・2nd で候補が得られない場合（完全に未知の店名等） |

---

## 技術スタック（追加分）

| 用途 | 技術 | 備考 |
|------|------|------|
| Embedding | OpenAI `text-embedding-3-small` | 既存のOpenAI SDKを流用。モデルは AppSettings で設定可能にする |
| ベクトルストア | `sqlite-vec` | SQLite拡張。既存のSQLite DBをそのまま利用できる。chromadb等の外部サービス不要 |
| Python バインディング | `sqlite-vec` PyPI パッケージ | `uv add sqlite-vec` |

### なぜ sqlite-vec か

- 既存の SQLite DB にベクトルカラムを追加するだけでよい
- 外部サービス（Chroma, Qdrant等）のデプロイ・管理が不要
- 夫婦2人の家計簿なのでデータ量は小規模（数千〜数万件）
- aiosqlite と相性が良い

---

## Phase 1: バックエンド API

### 1.1 新規 API エンドポイント

```text
POST /api/accounts/{account_id}/transactions/suggest
```

#### リクエスト

```json
{
  "description": "サンプルマート",
  "type": "expense"
}
```

#### レスポンス

```json
{
  "category_id": "uuid-xxx",
  "category_name": "食費",
  "payment_method_id": "uuid-yyy",
  "payment_method_name": "クレジットカードA",
  "confidence": "high",
  "source": "text_match"
}
```

| フィールド | 型 | 説明 |
|------------|------|------|
| `category_id` | `string \| null` | 推測されたカテゴリID |
| `category_name` | `string \| null` | カテゴリ名（表示用） |
| `payment_method_id` | `string \| null` | 推測された支払方法ID |
| `payment_method_name` | `string \| null` | 支払方法名（表示用） |
| `confidence` | `"high" \| "medium" \| "low"` | 信頼度 |
| `source` | `"text_match" \| "embedding" \| "llm"` | どの段階で推測されたか |

- いずれも推測できなかった場合は `null` を返す（エラーにはしない）
- `confidence` がどの段階で切り替わるかの目安:
  - `high`: 完全一致 or 前方一致（1st）
  - `medium`: ベクトル類似度が閾値以上（2nd）
  - `low`: LLMによる推論（3rd）

### 1.2 新規ファイル構成

```text
backend/app/
├── routers/
│   └── transactions.py          # 既存ファイルに suggest エンドポイント追加
├── services/
│   ├── auto_categorize.py       # 新規: 3段階の推測ロジック本体
│   └── embedding_store.py       # 新規: Embedding 管理 + ベクトル検索
```

---

## Phase 2: 1st — SQLテキストマッチ

### 2.1 ロジック

`backend/app/services/auto_categorize.py` に実装。

```python
async def suggest_by_text_match(
    db: AsyncSession,
    account_id: str,
    description: str,
    tx_type: str,  # "income" | "expense"
) -> SuggestResult | None:
```

1. **完全一致**: 同一 account_id の過去取引で `description` が完全一致するものを検索
2. **前方一致**: 完全一致がなければ、`description LIKE '{input}%'` で前方一致
3. **部分一致**: 前方一致もなければ、`description LIKE '%{input}%'` で部分一致

いずれかでヒットした場合、**最も最近の取引**の `category_id` と `payment_method_id` を返す。

```sql
-- 例: 完全一致の場合
SELECT category_id, payment_method_id
FROM transactions
WHERE account_id = :account_id
  AND type = :tx_type
  AND description = :description
  AND category_id IS NOT NULL
ORDER BY transaction_date DESC, updated_at DESC
LIMIT 1
```

### 2.2 注意点

- `description` の前後空白は trim する
- 空文字の場合は即座に `None` を返す
- SQLインジェクション対策: SQLAlchemy のバインドパラメータを必ず使用

---

## Phase 3: 2nd — Embedding + ベクトル検索

### 3.1 sqlite-vec のセットアップ

#### 依存関係追加

```bash
uv add sqlite-vec
```

#### SQLite 拡張のロード

`backend/app/database.py` の engine 作成後に、sqlite-vec 拡張をロードする必要がある。
aiosqlite の接続時に拡張をロードするコールバックを設定する。

```python
import sqlite_vec

@event.listens_for(engine.sync_engine, "connect")
def _load_sqlite_extensions(dbapi_conn, connection_record):
    """sqlite-vec 拡張をロード"""
    dbapi_conn.enable_load_extension(True)
    sqlite_vec.load(dbapi_conn)
    dbapi_conn.enable_load_extension(False)
```

#### ベクトルテーブルの作成

sqlite-vec は仮想テーブルを使う。SQLAlchemy のモデルとは別に、起動時の `create_all` の後に手動で作成する。

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS transaction_embeddings USING vec0(
    transaction_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    embedding FLOAT[1536]
);
```

- `1536` は `text-embedding-3-small` の次元数
- `account_id` を含めることで、検索時にアカウントスコープを絞れる

> **注意**: Embedding モデルが変更されたら次元数も変わる。
> AppSettings に `embedding_model` / `embedding_dimensions` を追加し、
> テーブル再作成が必要な場合はマイグレーションで対応する。

### 3.2 Embedding の生成と保存

`backend/app/services/embedding_store.py` に実装。

```python
async def generate_embedding(text: str, api_key: str, ...) -> list[float]:
    """OpenAI Embedding API で description のベクトルを取得"""
    client = AsyncOpenAI(api_key=api_key, base_url=base_url)
    response = await client.embeddings.create(
        model=embedding_model,  # デフォルト: "text-embedding-3-small"
        input=text,
    )
    return response.data[0].embedding

async def store_embedding(
    db: AsyncSession,
    transaction_id: str,
    account_id: str,
    embedding: list[float],
) -> None:
    """ベクトルを transaction_embeddings テーブルに upsert"""
    ...

async def search_similar(
    db: AsyncSession,
    account_id: str,
    query_embedding: list[float],
    limit: int = 5,
    distance_threshold: float = 0.3,
) -> list[SimilarTransaction]:
    """ベクトル類似度検索で近い取引を返す"""
    ...
```

### 3.3 Embedding の生成タイミング

取引が **作成・更新されたとき** にバックグラウンドで Embedding を生成・保存する。

```python
# transactions.py の create_transaction / update_transaction 内で
# トランザクション commit 後に非同期タスクとして実行
import asyncio

asyncio.create_task(
    generate_and_store_embedding(transaction.id, transaction.description, ...)
)
```

- Embedding 生成に失敗してもトランザクション登録自体は成功させる（ベストエフォート）
- 失敗時はログに記録するのみ

### 3.4 既存取引の一括 Embedding 生成

初回導入時に、既存の取引にも Embedding を付与する必要がある。
管理者用のバッチエンドポイントを用意する。

```text
POST /api/accounts/{account_id}/transactions/rebuild-embeddings
```

- 管理者のみ実行可能
- 全取引の description に対して Embedding を生成し、一括保存
- レート制限に注意（OpenAI API の rate limit）
- バッチサイズ: 100件ずつ、間隔を空けて処理
- 進捗を SSE で返すか、完了までブロックするかは実装者の判断に委ねる

### 3.5 AppSettings への設定追加

| キー | デフォルト値 | 説明 |
|------|-------------|------|
| `embedding_model` | `text-embedding-3-small` | Embedding モデル名 |
| `embedding_dimensions` | `1536` | ベクトル次元数 |

`app_settings.py` の `_ALLOWED_KEYS` に追加すること。

### 3.6 ベクトル検索のロジック

```python
async def suggest_by_embedding(
    db: AsyncSession,
    account_id: str,
    description: str,
    tx_type: str,
) -> SuggestResult | None:
```

1. `description` の Embedding を生成
2. `transaction_embeddings` テーブルで `account_id` が一致するベクトルと距離計算
3. 距離が閾値（0.3）以内の上位5件を取得
4. 取得した取引IDから `transactions` テーブルを JOIN して `category_id`, `payment_method_id` を取得
5. 最頻出の組み合わせを返す（多数決）

---

## Phase 4: 3rd — LLM フォールバック

### 4.1 ロジック

1st・2nd で候補が得られなかった場合、LLM に推論させる。

```python
async def suggest_by_llm(
    db: AsyncSession,
    account_id: str,
    description: str,
    tx_type: str,
) -> SuggestResult | None:
```

#### プロンプト設計

```text
あなたは家計簿アプリのアシスタントです。
ユーザーが入力した取引の説明文から、最も適切なカテゴリと支払い方法を推測してください。

## 利用可能なカテゴリ一覧
{categories_json}

## 利用可能な支払い方法一覧
{payment_methods_json}

## 取引情報
- 説明: {description}
- 種別: {type}（income=収入, expense=支出）

## 出力形式
JSON で返してください:
{
  "category_id": "推測したカテゴリのID（不明な場合はnull）",
  "payment_method_id": "推測した支払い方法のID（不明な場合はnull）",
  "reasoning": "推測の理由（1文）"
}
```

#### 実装上の注意

- Structured Output (`response_format`) を使い、JSONの parse エラーを防ぐ
- カテゴリ・支払方法の一覧はその口座のものを DB から取得してプロンプトに含める
- **LLM の呼び出しは OpenAI SDK の既存設定を流用**（api_key, base_url, model は AppSettings から取得）
- タイムアウト: 10秒
- LLM エラー時は `None` を返す（エラーにしない）

---

## Phase 5: 3段階統合ロジック

`backend/app/services/auto_categorize.py` のメインエントリポイント

```python
async def suggest_category(
    db: AsyncSession,
    account_id: str,
    description: str,
    tx_type: str,
) -> SuggestResult:
    """
    3段階フォールバックで取引のカテゴリ・支払方法を推測する。

    1. SQLテキストマッチ（高速・高信頼）
    2. Embedding ベクトル検索（表記揺れ対応）
    3. LLM 推論（未知の店名対応）
    """
    # --- 1st: テキストマッチ ---
    result = await suggest_by_text_match(db, account_id, description, tx_type)
    if result:
        result.confidence = "high"
        result.source = "text_match"
        return result

    # --- 2nd: Embedding 検索 ---
    # OpenAI API キーが設定されていない場合はスキップ
    api_key = await _get_setting(db, "openai_api_key")
    if api_key:
        result = await suggest_by_embedding(db, account_id, description, tx_type)
        if result:
            result.confidence = "medium"
            result.source = "embedding"
            return result

        # --- 3rd: LLM フォールバック ---
        result = await suggest_by_llm(db, account_id, description, tx_type)
        if result:
            result.confidence = "low"
            result.source = "llm"
            return result

    # すべて失敗
    return SuggestResult(
        category_id=None,
        category_name=None,
        payment_method_id=None,
        payment_method_name=None,
        confidence="low",
        source="none",
    )
```

---

## Phase 6: フロントエンド

### 6.1 API クライアント追加

`frontend/src/api/transactions.ts` に追加:

```typescript
export interface SuggestResult {
  category_id: string | null
  category_name: string | null
  payment_method_id: string | null
  payment_method_name: string | null
  confidence: 'high' | 'medium' | 'low'
  source: 'text_match' | 'embedding' | 'llm' | 'none'
}

export async function suggestCategory(
  accountId: string,
  description: string,
  type: 'income' | 'expense',
): Promise<SuggestResult> {
  const { data } = await apiClient.post(
    `/api/accounts/${accountId}/transactions/suggest`,
    { description, type },
  )
  return data
}
```

### 6.2 TransactionForm の改修

`frontend/src/components/transaction/TransactionForm.vue` を改修:

#### debounce 付き自動提案

`description` フィールドへの入力が **500ms 停止した時点** で suggest API を呼ぶ。

```typescript
import { useDebounceFn } from '@vueuse/core'
// @vueuse/core が未導入なら npm で追加

const suggestResult = ref<SuggestResult | null>(null)
const isSuggesting = ref(false)

const debouncedSuggest = useDebounceFn(async (desc: string) => {
  if (!desc || desc.length < 2) {
    suggestResult.value = null
    return
  }
  isSuggesting.value = true
  try {
    const result = await suggestCategory(accountId, desc, form.type)
    suggestResult.value = result
  } finally {
    isSuggesting.value = false
  }
}, 500)

watch(() => form.description, (newVal) => {
  debouncedSuggest(newVal)
})
```

#### 提案の適用方針（重要）

- **自動セットは一切しない**。信頼度（high/medium/low）に関わらず、常にチップとして提案を表示する
- ユーザーがチップをタップして初めてフォームに値がセットされる
- カテゴリと支払方法は独立したチップとして表示する（片方だけ適用することも可能にする）
- 既にセレクトで値が選択済みでも、チップは表示する（タップすると上書き）

#### UI: 提案チップの配置

各 `<select>` の直下にチップを表示する:

```text
┌──────────────────────────────┐
│ 内容                          │
│ ┌──────────────────────────┐ │
│ │ サンプルマート             │ │
│ └──────────────────────────┘ │
│                               │
│ カテゴリ                      │
│ ┌──────────────────────────┐ │
│ │ なし                  ▼  │ │
│ └──────────────────────────┘ │
│  💡 🍚 食費                   │  ← チップ（タップで適用）
│                               │
│ 支払い方法                    │
│ ┌──────────────────────────┐ │
│ │ なし                  ▼  │ │
│ └──────────────────────────┘ │
│  💡 クレジットカードA         │  ← チップ（タップで適用）
└──────────────────────────────┘
```

#### チップの HTML 構造

```html
<!-- カテゴリ select の直後 -->
<div v-if="suggestResult?.category_id" class="suggest-chip-row">
  <button
    class="suggest-chip"
    :class="'suggest-' + suggestResult.confidence"
    @click="form.category_id = suggestResult.category_id"
  >
    💡 {{ suggestResult.category_name }}
  </button>
</div>

<!-- 支払い方法 select の直後 -->
<div v-if="suggestResult?.payment_method_id" class="suggest-chip-row">
  <button
    class="suggest-chip"
    :class="'suggest-' + suggestResult.confidence"
    @click="form.payment_method_id = suggestResult.payment_method_id"
  >
    💡 {{ suggestResult.payment_method_name }}
  </button>
</div>
```

#### チップのスタイル

```css
.suggest-chip-row {
  margin-top: 4px;
}

.suggest-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 12px;
  border-radius: 16px;
  border: 1px solid #e0e0e0;
  background: #f5f5f5;
  font-size: 0.85rem;
  cursor: pointer;
  transition: background 0.15s;
}

.suggest-chip:hover {
  background: #e8e8e8;
}

/* 信頼度による色分け */
.suggest-high {
  border-color: #4caf50;
  background: #e8f5e9;
}
.suggest-high:hover {
  background: #c8e6c9;
}

.suggest-medium {
  border-color: #ff9800;
  background: #fff3e0;
}
.suggest-medium:hover {
  background: #ffe0b2;
}

.suggest-low {
  border-color: #9e9e9e;
  background: #fafafa;
}
.suggest-low:hover {
  background: #eeeeee;
}
```

#### チップ適用後の挙動

- チップをタップしたら `suggestResult` は **クリアしない**
  （ユーザーが別の値に変えたくなったとき、再タップできるように）
- `description` が変更されたら `suggestResult` はリセットされる（新しい入力に対して再検索が走るため）

#### 新規作成 / 編集の挙動

- **新規作成時**: suggest を有効化
- **編集時**: suggest を無効化（既存のカテゴリ・支払方法が設定済み）
- ただし、編集中に description を変更した場合は suggest を再実行する

#### ローディング表示

- `isSuggesting === true` の間、チップの位置に小さいスピナーを表示

```html
<div v-if="isSuggesting" class="suggest-loading">
  <span class="spinner-small"></span> 推測中...
</div>
```

### 6.3 @vueuse/core の導入

debounce のために `@vueuse/core` が必要。
既に入っている場合はスキップ。入っていなければ:

```bash
cd frontend && npm install @vueuse/core
```

---

## Phase 7: Embedding 管理用の管理画面（オプション）

設定画面に以下を追加:

- `embedding_model` の設定フィールド
- 「Embedding を再構築」ボタン（`POST /rebuild-embeddings` を呼ぶ）
- 現在の Embedding 数の表示

**この Phase は優先度低。Phase 1〜6 が完了してから着手すること。**

---

## 実装順序

```text
Phase 1 → Phase 2 → Phase 5(1stのみ統合) → Phase 6(フロントエンド)
  → 動作確認 → Phase 3 → Phase 5(2nd統合) → 動作確認
  → Phase 4 → Phase 5(3rd統合) → 動作確認
  → Phase 7(オプション)
```

各 Phase ごとにコミットすること。

---

## 既存コードの参照ポイント

実装時に参考にすべきファイル:

| 参照先 | 理由 |
|--------|------|
| `backend/app/services/llm_parser.py` | OpenAI クライアントの生成パターン（Azure/標準の分岐） |
| `backend/app/routers/app_settings.py` | AppSettings の CRUD パターン、`_ALLOWED_KEYS` |
| `backend/app/routers/transactions.py` の `get_frequently_used` | 似た用途のエンドポイントの実装パターン |
| `backend/app/routers/pdf_import.py` | LLM 呼び出しの実装パターン（エラーハンドリング含む） |
| `backend/app/database.py` | SQLite engine 設定、`@event.listens_for` の追加場所 |
| `frontend/src/components/transaction/TransactionForm.vue` | フォーム構造、`watch`/`computed` の使い方 |
| `frontend/src/api/transactions.ts` | API クライアントの構造、`apiClient` の使い方 |

---

## 環境変数・設定

新たに **環境変数の追加は不要**。すべて AppSettings（DB内のキーバリューストア）で管理する。

追加する AppSettings キー:

| キー | デフォルト | 説明 |
|------|-----------|------|
| `embedding_model` | `text-embedding-3-small` | Embedding モデル |
| `embedding_dimensions` | `1536` | ベクトル次元数 |

既存の `openai_api_key`, `openai_base_url` を共用する。

---

## Docker 関連

- `sqlite-vec` は Pure Python ではなく C 拡張を含む。
  Dockerfile の `uv sync` で自動的にビルドされるはずだが、ビルドに失敗する場合は `build-essential` 等のパッケージ追加が必要になる可能性がある。
- Dockerfile を確認し、必要に応じて `apt-get install build-essential` を追加する。

---

## テスト方針

- 各 Phase の完了後に手動で動作確認
- suggest API は curl で直接叩いて確認可能:

```bash
curl -X POST \
  http://localhost:8000/api/accounts/{account_id}/transactions/suggest \
  -H "Authorization: Bearer {token}" \
  -H "Content-Type: application/json" \
  -d '{"description": "サンプルマート", "type": "expense"}'
```

---

## リスク・注意事項

1. **sqlite-vec のビルド**: ARM (Apple Silicon) / x86 で動作が異なる場合がある → Docker内はx86なので問題ないはず
2. **OpenAI API コスト**: Embedding はcompletion より安い（$0.02/1M tokens）が、取引登録のたびに呼ばれる点に注意
3. **レイテンシ**: Embedding生成は~100ms、LLM推論は~1-3秒。フロントで debounce + loading 表示が必須
4. **sqlite-vec の互換性**: aiosqlite + SQLAlchemy async との組み合わせ実績を確認すること
