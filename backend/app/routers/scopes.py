"""スコープ定義エンドポイント — APIキー発行画面向けのメタデータを返す"""

from fastapi import APIRouter, Depends, Request
from fastapi.routing import iter_route_contexts
from pydantic import BaseModel

from app.auth import require_jwt_only
from app.models import User

router = APIRouter(prefix="/api/scopes", tags=["scopes"])

# スコープの静的メタデータ（label・description・表示色）
SCOPE_DEFINITIONS: dict[str, dict[str, str]] = {
    "*": {
        "label": "全アクセス",
        "description": "すべての口座スコープ付き API エンドポイントへのアクセスを許可します。",
        "color": "danger",
    },
    "transactions:read": {
        "label": "取引 読み取り",
        "description": "取引データの参照・検索が可能です。",
        "color": "info",
    },
    "transactions:write": {
        "label": "取引 新規登録",
        "description": "取引の新規登録が可能です（更新・削除は不可）。",
        "color": "success",
    },
    "transactions:update": {
        "label": "取引 更新",
        "description": "既存取引の変更・キャンセル/キャンセル解除・並び替えが可能です（削除は不可）。",
        "color": "warning",
    },
    "transactions:delete": {
        "label": "取引 削除",
        "description": "取引の削除・削除の取り消し（復元）が可能です。",
        "color": "danger",
    },
    "settings:read": {
        "label": "設定 読み取り",
        "description": "カテゴリ・支払い方法・定期取引などのマスターデータの参照が可能です。",
        "color": "info",
    },
    "settings:write": {
        "label": "設定 新規登録",
        "description": "カテゴリ・支払い方法・定期取引などのマスターデータの新規登録が可能です（更新・削除は不可）。",
        "color": "success",
    },
    "settings:update": {
        "label": "設定 更新",
        "description": "カテゴリ・支払い方法・定期取引などのマスターデータの変更・並び替えが可能です（削除は不可）。",
        "color": "warning",
    },
    "settings:delete": {
        "label": "設定 削除",
        "description": "カテゴリ・支払い方法・定期取引などのマスターデータの削除が可能です。",
        "color": "danger",
    },
}


class EndpointInfo(BaseModel):
    method: str
    path: str
    desc: str


class ScopeInfo(BaseModel):
    value: str
    label: str
    description: str
    color: str
    endpoints: list[EndpointInfo]


def _route_scope(dependant: object) -> str | None:
    """ルートが要求する APIキースコープを依存関係グラフから取得する。

    `require_account_scope(scope)`（app.auth）が返す依存関数には `api_key_scope`
    属性としてスコープ文字列が埋め込まれている。openapi_extra 等での手動タグ付けを廃止し、ここから直接読み取ることで実装とドキュメントの乖離を構造的に防ぐ。
    """
    for dependency in dependant.dependencies:  # type: ignore[attr-defined]
        scope = getattr(dependency.call, "api_key_scope", None)
        if scope is not None:
            return scope
    return None


@router.get("", response_model=list[ScopeInfo])
async def list_scopes(
    request: Request,
    _user: User = Depends(require_jwt_only),
) -> list[ScopeInfo]:
    """スコープ定義とそれに属するエンドポイント一覧を返す。

    各ルートの依存関係（require_account_scope）からスコープを判定し、スコープ別に集計する。
    APIエンドポイントの構成（パス・メソッド）を外部に無条件で晒さないよう、ログインユーザー（JWT）限定とし、APIキーでのアクセスは拒否する。

    FastAPI はサブルーターの include を `_IncludedRouter`（遅延展開のプロキシ）として保持しており、`request.app.routes` を素朴に走査しても中身の APIRoute（＝プレフィックス適用後のパス）には到達できない。`iter_route_contexts()` で展開して辿る。
    """
    openapi = request.app.openapi()

    # (method, path) → scope のマップをルートの依存関係グラフから構築する
    scope_by_route: dict[tuple[str, str], str] = {}
    for ctx in iter_route_contexts(request.app.routes):
        # RouteContext は route/_EffectiveRouteContext への __getattr__ 委譲のため静的型を持たない
        dependant = getattr(ctx, "dependant", None)
        path = ctx.path
        if dependant is None or path is None:
            continue
        scope = _route_scope(dependant)
        if scope is None or scope not in SCOPE_DEFINITIONS:
            continue
        for method in ctx.methods or set():
            scope_by_route[(method.upper(), path)] = scope

    scope_endpoints: dict[str, list[EndpointInfo]] = {s: [] for s in SCOPE_DEFINITIONS}

    for path, path_item in openapi.get("paths", {}).items():
        for method, operation in path_item.items():
            if method.upper() not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                continue
            if not isinstance(operation, dict):
                continue
            scope = scope_by_route.get((method.upper(), path))
            if scope:
                # FastAPI はドキュメント文字列の1行目を summary にする
                desc = operation.get("summary") or operation.get("description") or ""
                scope_endpoints[scope].append(
                    EndpointInfo(
                        method=method.upper(),
                        path=path,
                        desc=desc,
                    )
                )

    return [
        ScopeInfo(
            value=scope_id,
            label=meta["label"],
            description=meta["description"],
            color=meta["color"],
            endpoints=scope_endpoints.get(scope_id, []),
        )
        for scope_id, meta in SCOPE_DEFINITIONS.items()
    ]
