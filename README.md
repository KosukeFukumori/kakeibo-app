# 家計簿アプリ

自前サーバーにデプロイして使うセルフホスト型の家計簿Webアプリです。

## 特徴

- **クレジットカードの引き落としサイクル管理**: カードごとに締め日・引き落とし日を設定でき、利用日と実際の口座引き落とし日のズレを可視化します（祝日・休日の調整にも対応）
- **口座変動ベース表示**: ネット銀行の入出金明細と照らし合わせやすい形式で、当月〜2ヶ月先までの口座残高の変動を確認できます
- **レシート読み取り**: レシート画像のOCRで取引をまとめて登録できます
- **PDF明細の取り込み**: クレジットカードの利用明細PDFから取引をインポートできます
- **定期取引・自動分類**: 毎月の定期取引の自動生成や、過去の履歴に基づくカテゴリの自動分類に対応しています
- **意味検索**: Embedding（sqlite-vec）による取引の意味検索に対応しています
- **複数ユーザー対応**: JWT + APIキー認証と口座スコープによるアクセス制御で、複数人での利用を想定した設計です。NAS の LDAP サーバーのユーザーにログインさせることも（「LDAP でログインする」の節）、SSO でログインさせることもできます（「SSO でログインする」の節）

## 必要なもの

- Python 3.13+（[uv](https://docs.astral.sh/uv/) で管理）
- Node.js 18+（npm）

## Docker Compose で動かす（推奨）

Docker Compose を使うと、バックエンドコンテナ1つで API とフロントエンドの静的ファイル配信をまとめて管理できます。

### 0. 環境変数を設定する

```bash
cp .env.example .env
```

`.env` を編集して必要な設定をします：

| 変数名            | デフォルト | 説明                                |
| --------------- | --------- | ---------------------------------- |
| `APP_PORT`      | `80`      | 外部公開ポート（変更可能）              |
| `SECRET_KEY`    | -         | JWT署名キー（本番では必ず変更）        |
| `ALLOWED_ORIGINS` | `http://localhost` | CORS許可オリジン |
| `ADMIN_USERNAME` | `admin`   | 初期管理者ユーザー名                    |
| `ADMIN_PASSWORD` | -         | 初期管理者パスワード（本番では必ず変更） |

開発環境での最小設定例：

```bash
SECRET_KEY=dev-secret-key-change-in-production
ADMIN_PASSWORD=dev-password
```

### 1. コンテナを起動する

```bash
docker compose up --build -d
```

**初回起動時** は DB初期化とマイグレーションが自動で実行されます。

### 2. ログを確認する

```bash
docker compose logs -f
```

起動完了まで待ちます（バックエンドのヘルスチェック完了が目安）。

### 3. ブラウザで開く

<http://localhost> （または `.env` の `APP_PORT` で指定したポート）にアクセスします。

**初回アクセス時** はセットアップ画面が表示されます：

1. 管理者ユーザー名・パスワード（`.env` の `ADMIN_USERNAME/ADMIN_PASSWORD` で事前設定されている場合は不要）
2. 口座の初期残高を入力して登録
3. ログイン後、設定画面でカテゴリと支払い方法を登録

### 4. コンテナを停止する

```bash
docker compose down
```

データベースは `backend/data/` に永続化されるため、停止後も保持されます。

### デプロイサーバーでビルド済みイメージを使う

`main` に push するたびに、GitHub Actions がテストのあとでイメージをビルドし、GHCR（`ghcr.io/kosukefukumori/kakeibo-app`）に公開します。
デプロイサーバーにはソースコードも Node.js も要りません。`docker-compose.yml` と `.env` だけを同じディレクトリに置き、次のように起動します。

```bash
docker compose pull
docker compose up -d --no-build
```

更新するときも同じコマンドです。データは `docker-compose.yml` と同じ場所の `backend/data/` に残ります。

- 前の版に戻すときは、`.env` に `IMAGE_TAG=sha-xxxxxxx`（コミットハッシュの先頭7文字）を書いて、同じコマンドを実行します。
  新しい版でマイグレーションが適用されていた場合は、DB も「マイグレーション前の自動バックアップ」から戻してください。
- イメージは linux/amd64 用です。
- `VITE_PDF_SUGGEST_CONCURRENCY` はビルド時に埋め込まれるため、ビルド済みイメージでは `.env` で変えられません（10 で固定）。
- パッケージが非公開のときは、先に `docker login ghcr.io` が必要です（パスワードには `read:packages` 権限の Personal access token (classic) を使います）。

### アーキテクチャ

```text
ブラウザ
  |  HTTP :80 (外部公開ポート、APP_PORT で変更可)
  v
[backend コンテナ] :8000
  +-- /api/*                        → FastAPI エンドポイント
  +-- /health, /docs, /openapi.json → FastAPI エンドポイント（/docs 等は ENABLE_API_DOCS で無効化可）
  +-- それ以外                       → Vue SPA静的ファイル（ビルド時に同梱、存在すればそのまま／なければ index.html）
```

`Dockerfile` はマルチステージ構成で、まず Node.js ステージで frontend をビルドし、その成果物（`dist/`）と Git のコミットハッシュ・ビルド日時を Python（FastAPI）の最終イメージに同梱します。バックエンドが API と静的ファイル配信の両方を担うため、frontend の API リクエストは相対パス `/api/...` で統一されています。

---

## ローカル開発環境（仮想環境）での実行

Docker を使わず、Python・Node.js の仮想環境で直接実行する場合：

### 0. フロントエンド環境変数を設定する

```bash
cp frontend/.env.example frontend/.env
# または既存の frontend/.env を確認
```

バックエンドのポートを変える場合は `frontend/.env` の `VITE_API_BASE_URL` を調整してください：

```bash
# 例: バックエンド :8000 で起動する場合
VITE_API_BASE_URL=http://localhost:8000
```

### 1. バックエンドを起動する

```bash
cd backend
uv sync
./start.sh
```

起動後: <http://localhost:8000/docs> で Swagger UI を確認できます（環境変数 `ENABLE_API_DOCS` で無効化可能。デフォルトは true）。

### 2. フロントエンドを起動する

別ターミナルで:

```bash
cd frontend
npm install      # 初回のみ
npm run dev
```

起動後: <http://localhost:5173> をブラウザで開いてください。

### 3. 初回セットアップ

1. ブラウザで <http://localhost:5173> を開く
2. 初回アクセス時はセットアップ画面が表示される
3. 管理者ユーザー名・パスワードと、口座の初期残高を入力して登録
4. ログイン後、設定画面でカテゴリと支払い方法を登録する

## 設定のポイント

### 支払い方法（クレジットカード）の設定

取引画面の「設定」→「支払い方法」で各カードを登録します。

| 設定項目               | 説明                           | 例（クレジットカードA） |
| ---------------------- | ------------------------------ | ------------------ |
| 締め日                 | 毎月この日までの利用が対象     | 20                 |
| 引き落とし日           | 毎月この日に口座から引き落とし | 15                 |
| 引き落とし月オフセット | 利用月から何ヶ月後に引き落とし | 1（翌月）          |

設定例: 3月1日利用 → 3月20日締め → 4月15日引き落とし

### 口座変動ベース表示

「口座変動ベース」タブでは、ネット銀行の明細と照らし合わせやすい形式で表示されます。

- カード引き落としは `settlement_date + カード名` でグルーピング
- 当月〜2ヶ月先まで確認可能
- 現金・口座引落は1件ずつ表示

## LDAP でログインする

NAS の LDAP サーバーにいるユーザーを、NAS のパスワードでこのアプリにログインさせられます。
NAS のパスワードはこのアプリには保存せず、ログインのたびに LDAP サーバーに問い合わせて確かめます。
管理者かどうかと使える口座は、これまでどおりこのアプリで決めます。

### 設定

`.env` に `LDAP_URL` などを書いて、コンテナを起動し直します（`LDAP_URL` を空にすると LDAP は使いません）。
たとえば、次のようになります。`dc=...` は LDAP サーバーに設定してあるベース DN に合わせます。

```text
LDAP_URL=ldaps://192.0.2.10
LDAP_BIND_DN=cn=admin,dc=example,dc=com
LDAP_BIND_PASSWORD=LDAP サーバーの画面で設定したパスワード
LDAP_USER_BASE_DN=ou=people,dc=example,dc=com
LDAP_TLS_VERIFY=false
```

- `LDAP_URL` を設定したのに `LDAP_BIND_DN` `LDAP_BIND_PASSWORD` `LDAP_USER_BASE_DN` のどれかが欠けていると、起動時にエラーになります。
- `LDAP_BIND_DN` は、ユーザーの一覧と、ログインする人の DN を探すことだけに使います。このアプリから LDAP のユーザーを書き換えることはありません。
- パスワードを暗号化して送るため、`ldaps://`（636 番）でつなぎます。
- IP アドレスでつなぐと、NAS の証明書の名前と合わないため、証明書の検証が通りません。
  LAN の中だけで使うなら `LDAP_TLS_VERIFY=false` にします（暗号化はされますが、つないだ相手が本物の NAS かは確かめません）。
- ユーザー名が入る属性は、既定では `uid` です。変えるときは `LDAP_USER_ATTR` に書きます。

### ログインを許可する

管理者設定の「ユーザー管理」タブに「ユーザー一覧」と「LDAP」の切り替えが出ます（LDAP が有効なときだけ）。
「LDAP」には LDAP サーバーのユーザーが並びます。
ログインさせたい人にチェックを入れて保存すると、その人は NAS のユーザー名とパスワードでログインできるようになります。

- 許可した人は、まず一般ユーザーとして「ユーザー一覧」に（「LDAP」の印付きで）出ます。管理者にするときは、一覧の「管理者に昇格」を使います。
- LDAP のユーザー名は小文字で扱います。ログインのときは、大文字小文字を区別せずに探します。
- チェックを外すと、その人はこのアプリのユーザーから削除され、ログインできなくなります。自分自身の許可は外せません。
- 取引や月次取引を登録している人は、許可を外せません（削除できないため）。その場合は、次の「ローカルのユーザーに戻す」を使います。
- アプリのユーザー名に使えない名前（1〜50文字に収まらないもの）の LDAP のユーザーは、一覧に出ません。
- LDAP のユーザーは、このアプリでパスワードを変えられません。NAS で変えます。

### いまのユーザーを LDAP に切り替える

LDAP サーバーに同じ名前（大文字小文字は区別しません）のユーザーがいる、このアプリのユーザーは、「LDAP」の一覧に「ローカルのユーザーあり」と出ます。
そのユーザーにチェックを入れて保存すると、確認のあとで LDAP のユーザーに切り替わります。

- `id`・ユーザー名の表記・取引・口座の紐付け・APIキーはそのまま残ります。新しいユーザーは作られません。
- このアプリのパスワードは使えなくなり、NAS のパスワードでログインするようになります。ログイン中の端末のリフレッシュトークンは失効します。
- 大文字小文字だけが違うユーザーが複数いて同名を決められないときは、切り替えずにエラーになります。先に不要なユーザーを削除してください。

### ローカルのユーザーに戻す

LDAP のユーザーを、`id` とデータを保ったまま、このアプリのパスワードでログインするユーザーに戻せます。
「ユーザー一覧」の LDAP のユーザーの「ローカルに戻す」を押し、新しいパスワードを入力します。

- 戻したあとは NAS のパスワードや SSO ではログインできません。リフレッシュトークンは失効します。
- LDAP が無効でも、止まっていても使えます。自分自身も戻せます。
- 戻した人は「LDAP」の一覧で、再び「ローカルのユーザーあり」として出ます。もう一度チェックして切り替えられます。

### LDAP サーバーが止まったとき

- LDAP に問い合わせるのはログインするときだけです。ログイン中の人は、アクセストークンが切れるまでそのまま使えます。
- LDAP のユーザーの新しいログインは「LDAP サーバーにつながりません」と出てできません（パスワード違いとは区別して 503 を返します）。
- 「LDAP」の一覧は、許可済みの人だけを表示し、つながるまで変更できません。
- このアプリのパスワードでログインする管理者は、最低1人残す決まりにしています。削除・一般ユーザーへの降格・LDAP への切り替えは、最後の1人に対してはできません。LDAP サーバーが止まっていても、その管理者ならログインできます。

## SSO でログインする

authentik などの SSO のサーバー（OpenID Connect）でログインできます。
ログイン画面に SSO のボタンが出て、SSO のサーバーでログインすると、このアプリに戻ってきます。

ログインできるのは、「LDAP」の一覧で許可した人だけです。
先に「LDAP でログインする」の設定と許可を済ませてください。
同じ人が SSO でも NAS のパスワードでもログインでき、どちらでも同じユーザーになります。

### SSO のサーバーに登録する

| 項目 | 値 |
| --- | --- |
| クライアントの種類 | confidential（シークレットあり） |
| 使う方式 | 認可コードフロー |
| 戻り先の URL | このアプリの URL に `/login/sso` を付けたもの（例: `http://192.0.2.20/login/sso`） |
| スコープ | `openid` `profile` |
| ID トークンの署名 | RS256 か ES256 |

### このアプリに設定する

`.env` に次のように書いて、コンテナを起動し直します（`OIDC_ISSUER` を空にすると SSO は使いません）。

```text
OIDC_ISSUER=https://sso.example.com/application/o/kakeibo/
OIDC_CLIENT_ID=kakeibo
OIDC_CLIENT_SECRET=SSO のサーバーに登録したシークレット
OIDC_REDIRECT_URI=http://192.0.2.20/login/sso
OIDC_LABEL=SSO でログイン
```

- `OIDC_ISSUER` を設定したのにほかの項目（`OIDC_LABEL` 以外）が欠けていると、起動時にエラーになります。
- `OIDC_REDIRECT_URI` は、ふだんブラウザで開いている URL に合わせます。別の URL（`localhost` など）で開いてログインを始めると、戻ってきたときに続きができず、やり直しになります。
- このアプリのコンテナからも、`OIDC_ISSUER` の URL につながる必要があります。
- 照合には、ID トークンの `preferred_username` を使い、大文字小文字は区別しません。別の項目にするときは `OIDC_USERNAME_CLAIM` に書きます。利用者が自分で書き換えられる項目は選ばないでください（ほかの人としてログインできてしまいます）。

### 知っておくこと

- ローカルのユーザーは SSO ではログインできません。SSO に同じ名前の人がいても結び付けません。
- パスワードでのログインは、SSO を設定しても使えます。ログイン画面の「パスワードでログイン」から開きます。SSO のサーバーが止まったときや、ローカルの管理者でログインするときに使います。
- SSO に問い合わせるのはログインするときだけです。SSO 側でユーザーを無効にしても、ログイン中の端末はログアウトされません。
- このアプリでログアウトしても、SSO のサーバーにはログインしたままです。SSO の期限が切れるまでは、ボタンを押すだけでまた入れます。

## ディレクトリ構成

```text
kakeibo/
├── backend/          # FastAPI バックエンド
│   ├── app/
│   │   ├── main.py           # アプリエントリポイント
│   │   ├── models.py         # SQLAlchemy モデル
│   │   ├── schemas.py        # Pydantic スキーマ
│   │   ├── auth.py           # JWT 認証
│   │   ├── routers/          # APIルーター
│   │   └── services/         # ビジネスロジック（ldap_directory.py: LDAP サーバーでのパスワード照合）
│   └── pyproject.toml
├── frontend/         # Vue 3 フロントエンド
│   ├── src/
│   │   ├── views/            # ページコンポーネント
│   │   ├── components/       # 共通コンポーネント
│   │   ├── stores/           # Pinia ストア
│   │   ├── api/              # API クライアント
│   │   └── types/            # TypeScript 型定義
│   └── package.json
└── docs/
    └── SPEC.md       # 仕様書
```

## データベース

SQLite（`backend/data/kakeibo.db`）を使用しています。

### Docker Compose での扱い

- `backend/data/` ディレクトリがコンテナ内の `/app/data/` にマウントされます
- データは `backend/data/kakeibo.db` に永続化されます
- バックアップ: `backend/data/kakeibo.db` ファイルをコピーするだけでOK
- DB初期化: `backend/data/kakeibo.db` を削除して `docker compose restart backend` で再初期化

### マイグレーション前の自動バックアップ

`migrations/` の SQL はアプリ起動時に自動適用される。
未適用のマイグレーションがある起動時に限り、適用直前の DB スナップショットを `backend/data/backups/` に残す。

- ファイル名は `kakeibo_<日時>_before_<最初に適用するバージョン>.db`
- SQLite のオンラインバックアップ API で取得するため、WAL の内容を含む一貫した状態が 1 ファイルに書き出される
- 復元は該当ファイルを `backend/data/kakeibo.db` に戻すだけ（アプリ停止中に行う）
- ベクトル検索用の `kakeibo_vec.db` は対象外（取引データから再生成できるため）
- バックアップに失敗した場合はマイグレーションを実行せず起動を中止する

| 環境変数 | デフォルト | 説明 |
| --- | --- | --- |
| `MIGRATION_BACKUP_ENABLED` | `true` | 自動バックアップの有効・無効 |
| `MIGRATION_BACKUP_KEEP` | `10` | 保持する世代数（0 以下で無制限） |
| `MIGRATION_BACKUP_DIR` | （空） | 保存先。未指定なら DB ファイルと同じディレクトリの `backups/` |

### ローカル開発環境での扱い

- `backend/kakeibo.db` に直接保存
- バックアップ: `kakeibo.db` をコピーするだけでOK
- DB初期化: `kakeibo.db` を削除して再起動

## トラブルシューティング

### Docker Compose で起動しない

```bash
# ログを確認
docker compose logs -f

# キャッシュを削除して再ビルド
docker compose down
docker compose up --build -d
```

### ポートが既に使われている

別のプロセスがポートを使用しています。`.env` で `APP_PORT` を変更してください：

```bash
# 例: ポート 8080 で起動
APP_PORT=8080 docker compose up -d
```

### データベースの状態をリセットしたい

```bash
# データを削除
rm -rf backend/data/kakeibo.db

# コンテナを再起動（DB初期化が自動で実行される）
docker compose restart backend
```

### バックエンド API に接続できない

```bash
# バックエンドコンテナの状態を確認
docker compose ps

# バックエンドのログを確認
docker compose logs backend
```

## 環境変数

### Docker Compose での環境変数

`.env` ファイルで以下を設定します（詳細は上記の「Docker Compose で動かす」を参照）：

| 変数名            | 説明                                     |
| --------------- | -------------------------------------- |
| `APP_PORT`      | 外部公開ポート（デフォルト: 80）          |
| `IMAGE_TAG`     | 使うイメージの版（デフォルト: `latest`）  |
| `SECRET_KEY`    | JWT署名キー（本番では必ず変更）           |
| `ALLOWED_ORIGINS` | CORS許可オリジン（デフォルト: `http://localhost`） |
| `ADMIN_USERNAME` | 初期管理者ユーザー名（デフォルト: admin）  |
| `ADMIN_PASSWORD` | 初期管理者パスワード（本番では必ず変更）  |
| `ENABLE_API_DOCS` | Swagger UI(`/docs`)・ReDoc(`/redoc`)・`/openapi.json` の公開可否（Docker運用でのデフォルト: `false`） |
| `LDAP_URL` | ログインに使う LDAP サーバー（例: `ldaps://192.0.2.10`）。空なら LDAP を使わない |
| `LDAP_BIND_DN` | LDAP のユーザーの一覧と検索に使うアカウント（`LDAP_URL` を設定したときは必須） |
| `LDAP_BIND_PASSWORD` | `LDAP_BIND_DN` のパスワード（`LDAP_URL` を設定したときは必須） |
| `LDAP_USER_BASE_DN` | ユーザーが並ぶ場所（例: `ou=people,dc=...`。`LDAP_URL` を設定したときは必須） |
| `LDAP_USER_ATTR` | ユーザー名が入る属性（デフォルト: `uid`） |
| `LDAP_TLS_VERIFY` | ldaps のサーバー証明書を検証するか（`true` / `false`、デフォルト: `true`） |

### ローカル開発環境での環境変数

バックエンド環境変数（`backend/.env`）:

| 変数名           | デフォルト                              | 説明                         |
| -------------- | -------------------------------------- | ---------------------------- |
| `PORT`         | `8000`                                 | バックエンドのポート           |
| `SECRET_KEY`   | `dev-secret-key-change-in-production`  | JWT署名キー（本番では必ず変更） |
| `ENABLE_API_DOCS` | `true`                              | Swagger UI等の公開可否（コード側のデフォルトは true） |

フロントエンド環境変数（`frontend/.env`）:

| 変数名                | デフォルト               | 説明                                  |
| ------------------- | ---------------------- | ------------------------------------- |
| `VITE_API_BASE_URL`  | `http://localhost:8000` | バックエンドのURL（ローカル開発でのみ使用）  |

**注意**: `frontend/.env` は **ローカル開発環境（`npm run dev`）でのみ** 使用されます。Docker Compose でのビルドでは使用されません。
