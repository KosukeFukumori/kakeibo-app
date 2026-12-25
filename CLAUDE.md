# kakeibo — 家計簿アプリ

夫婦向けの家計簿 Web アプリケーション。クレジットカードの引き落としサイクル管理が特徴。

## 技術スタック

- **バックエンド**: FastAPI (Python 3.13) / SQLAlchemy (async) / SQLite (aiosqlite)
- **フロントエンド**: Vue 3 (Composition API) / TypeScript / Pinia / Vite
- **デプロイ**: Docker Compose（バックエンドコンテナ1つにフロントエンドのビルド済み静的ファイルを同梱し、FastAPI が配信）
- **パッケージ管理**: uv (backend) / npm (frontend)

## ディレクトリ構成

```text
backend/
  app/
    main.py              # FastAPI エントリポイント、ルーター登録
    models.py            # SQLAlchemy モデル
    schemas.py           # Pydantic スキーマ
    auth.py              # JWT + API キー認証
    database.py          # DB 接続・初期化・マイグレーション実行
    migration_runner.py  # migrations/ 内の SQL を自動適用
    seed.py              # 初期データ投入
    routers/             # エンドポイント（transactions/ はパッケージ）
    services/            # ビジネスロジック（決済日計算、Embedding、LDAP 照合、SSO、ユーザー削除 等）
    utils/               # 共通ユーティリティ（date_utils 等）
  migrations/            # SQL マイグレーションファイル（連番）
  data/                  # SQLite DB ファイル格納先
frontend/
  src/
    api/                 # axios ベースの API クライアント群
    components/          # Vue コンポーネント
    stores/              # Pinia ストア（auth, account, master, transactions）
    views/               # ルートビュー
    types/index.ts       # TypeScript 型定義
    router/index.ts      # Vue Router 定義（遅延ロード）
    utils/               # フォーマット等のユーティリティ
```

## ローカル開発

```bash
# バックエンド
cd backend
uv sync
./start.sh  # http://localhost:8000 (Swagger UI: /docs)
# Swagger UI は環境変数 ENABLE_API_DOCS で無効化可能（デフォルト: true）

# フロントエンド
cd frontend
npm install
npm run dev  # http://localhost:5173
# .env に VITE_API_BASE_URL=http://localhost:8000 を設定
```

## Docker 起動

```bash
cp .env.example .env  # SECRET_KEY, ADMIN_PASSWORD を設定
docker compose up --build -d
# http://localhost (APP_PORT で変更可、backend コンテナ1つが API + フロントエンドを配信)
```

デプロイサーバーでは手元でビルドせず、CI が GHCR に公開したイメージを使う（`docker compose pull && docker compose up -d --no-build`）。

## 公開リポジトリとしての注意

ソースとイメージは公開される前提で扱う。コード・テスト・ドキュメント・コミットメッセージ・PR・Issue に、実在の店名・取引名・金額・残高・口座やカードの構成・人名・自宅や NAS のアドレスを書かない。
例が要るときは「クレジットカードA」「給料A」のような架空の値を使い、IP アドレスは `192.0.2.0/24`、ドメインは `example.com` を使う。
動作確認のスクリーンショットや DB のコピーもコミットしない。
LLM の既定プロンプト（`DEFAULT_*_PROMPT`）には一般的な指示だけを書く。特定の店やカードに合わせた指示は、管理画面の AI 設定（DB の `app_settings`）に保存する。

## API 設計

全エンドポイントは口座スコープ: `/api/accounts/{account_id}/...`

認証は `require_account_scope()` 依存で制御。スコープ例: `transactions:read`, `transactions:write`

- **APIキーでアクセス可能にするエンドポイントには必ず明示的なスコープを設定すること**。
  `require_account_scope()` を引数（スコープ文字列）なしで呼ぶとスコープ検証自体がスキップされ、どのスコープのAPIキーでも呼び出せてしまう（`/api/scopes` の一覧にも出ず、抜け穴になる）。
  GUI操作専用でAPIキーを一切受け付けたくないエンドポイントは `require_account_jwt_only()` を使うこと。
- **APIキーで実行できるREST操作と `mcp_server.py` のMCPツール一覧は一致させること**（`_TOOL_SCOPES`）。
  新しいエンドポイントに `require_account_scope(scope)` を追加したら、対応するMCPツールも追加する。
  逆に `require_account_jwt_only()` を使うGUI専用エンドポイントはMCPツール化しない（`mcp_server.py` の `_TOOL_SCOPES` 直前のコメントに対象一覧を記載）。

## 主要パターン

- **トランザクション**: 論理削除（`deleted_at`）、`sort_order` による並び替え
- **決済日計算**: `services/settlement_calculator.py` でクレカ締め日・引き落とし日・祝日調整を一元管理
- **Embedding 検索**: sqlite-vec による意味検索、バックグラウンドで Embedding 生成
- **マイグレーション**: `migrations/` 内の SQL ファイルをアプリ起動時に自動適用。未適用分があるときは適用前に DB のバックアップを `data/backups/` へ取得する（`app/db_backup.py`）
- **認証**: JWT (access 30分 + refresh) + API キー (`kk_` プレフィックス)
- **LDAP ログイン**: `users.auth` が `local` ならこのアプリの `hashed_password`、`ldap`（`hashed_password` は空文字）なら NAS の LDAP サーバーにその人として bind して照合する。`LDAP_URL` が空なら無効。接続層は `services/ldap_directory.py`（ldap3 は同期なので `asyncio.to_thread` で呼び、テストでは依存関数 `get_directory` を差し替える）。LDAP が使えないときのログインは 401 ではなく 503。同名のローカルユーザーは `id` とデータを保ったまま LDAP に切り替え、大文字小文字は区別せずに同名とみなす。ユーザー削除は `services/user_admin.py` の共通関数を通し、取引を持つユーザーは 409、`auth='local'` の管理者は最低1人残す。
- **SSO ログイン**: OpenID Connect の認可コードフロー（PKCE）。`OIDC_ISSUER` が空なら無効。サーバーとのやり取りは `services/oidc_provider.py`（テストでは依存関数 `get_oidc_provider` を差し替える）。ログインできるのは `users.auth` が `ldap` のユーザーだけで、`local` のユーザーには同名でも結び付けない。state・nonce・PKCE の値は、サーバーに保存せず、署名してブラウザの sessionStorage に預ける。戻り先は SPA の `/login/sso` で、そこから `/api/auth/oidc/callback` を呼ぶ。失敗は 400（やり直し）・403（許可されていない）・503（確かめられない）で返し、401 は使わない（フロントの axios が 401 をトークン切れとして扱うため）。

## 日本語テキストの書き方

Markdown の段落内改行と Python docstring の改行は、表示時（GitHub・Swagger UI）に半角スペースへ変換される。
日本語では文の途中にその空白が現れると不自然に見えるため、**折り返し目的の改行を入れない**。

- 文の区切り（`。！？` の後）での改行はよい（一文一行）。差分が読みやすく、空白も文と文の間に留まる。
- 文の途中や読点（`、`）の直後で改行しない。行が長くなっても1文は1行に収める。
- `.markdownlint.yaml` で行長の上限（MD013）は無効化してある。
- `backend/tests/test_japanese_text_wrapping.py` がこの規約を自動検証する。

## コード品質チェック

```bash
# バックエンド（編集したファイルのみ指定）
uvx ruff check <files>
uvx pyright --venvpath . <files>
uvx isort <files>

# フロントエンド
npx vue-tsc --noEmit
```

## テスト

テストはバックエンドのみ。フロントエンドはテストを置かず、型チェック（`vue-tsc`）で担保する。

```bash
cd backend
uv sync --group dev
uv run pytest                      # 全件
uv run pytest tests/unit           # DB 非依存の単体テストのみ
uv run pytest --cov=app            # カバレッジ付き
```

`.github/workflows/test.yml` が push / PR で以下を実行する。

- backend: lint（ruff）・型チェック（pyright）・テスト（pytest）
- frontend: 型チェック（vue-tsc）
- publish: 上の2つが通った main への push だけ、Docker イメージを GHCR へ公開する

### テストの構成

```text
backend/tests/
  conftest.py                   # 共有フィクスチャ（DB・HTTPクライアント・認証）
  unit/                         # DB を使わない純粋ロジック
  api/                          # FastAPI を ASGI 直叩きする結合テスト
  test_balance_calculator.py    # 残高計算（実 SQL）
  test_auto_categorize.py       # カテゴリ推測（テキストマッチ）
  test_schema_drift.py          # モデル定義と migrations/*.sql の乖離検出
  test_scope_mcp_consistency.py # スコープ・REST・MCPツールの整合性
  test_japanese_text_wrapping.py # 日本語テキストの改行規約
```

### テストを書くときの前提

- テスト用 DB は一時ファイル上の SQLite。スキーマは `Base.metadata.create_all` ではなく本番と同じ `run_migrations()` で構築するため、マイグレーション SQL 自体も検証対象になる。
- `conftest.py` が `app.database` のエンジンとセッションファクトリを差し替えるので、テストが `backend/data/kakeibo.db` に触れることはない。
- エンジンをインメモリ + StaticPool にしてはいけない。単一コネクションを共有すると、Embedding 生成などのバックグラウンドタスクがセッションを閉じる際の ROLLBACK が、リクエスト側の未コミットの変更まで巻き戻してしまう。
- 上記の「スコープ・MCP 整合性」「スキーマ乖離」テストは、CLAUDE.md に書かれた規約を構造的に守らせるためのもの。エンドポイントや MCP ツールを追加したときにここが落ちたら、テスト側ではなく実装側の追従漏れを疑うこと。
