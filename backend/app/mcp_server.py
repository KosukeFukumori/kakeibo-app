"""取引機能をAPIキー認証でMCPツールとして公開するMCPサーバー

APIキーは発行時に1つの口座（account）に紐づいているため、MCPクライアントは
Authorization: Bearer kk_... ヘッダーのみで操作対象の口座を特定できる。

ツールの実処理は既存の REST エンドポイント（/api/accounts/{account_id}/transactions/...）を ASGI 内部呼び出し（ネットワークを経由しない httpx リクエスト）で叩くことで実現する。
これにより、バリデーション・スコープチェック・業務ロジックを二重実装しない。

公開するツールは APIキーが持つスコープ（transactions:read / transactions:write /
transactions:update / transactions:delete / settings:read）に応じて list_tools の結果から動的に絞り込まれる（スコープ不足のツールはそもそも見えない）。各ツール呼び出し時にも改めてスコープを検証するため、ツール一覧を経由しない直接呼び出しに対しても安全である。

read（参照）・write（新規登録）・update（更新）・delete（削除）の4種類にスコープを分けているのは、LLM経由の誤操作で既存データが書き換え・削除されるリスクを、APIキー発行時にスコープを絞ることで抑えられるようにするため（例: 新規登録は許可するが更新・削除は許可しない、といったキー発行が可能）。
"""

from __future__ import annotations

import base64
import binascii
import json
from typing import Annotated, Any

import httpx
from fastapi import FastAPI
from mcp.server.context import ServerRequestContext
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ListToolsResult, PaginatedRequestParams, ToolAnnotations
from pydantic import Field
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from app.auth import authenticate_api_key_for_mcp, get_api_key_scopes
from app.database import AsyncSessionLocal

_TRANSACTIONS_READ_SCOPE = "transactions:read"
_TRANSACTIONS_WRITE_SCOPE = "transactions:write"
_TRANSACTIONS_UPDATE_SCOPE = "transactions:update"
_TRANSACTIONS_DELETE_SCOPE = "transactions:delete"
_SETTINGS_READ_SCOPE = "settings:read"
_SETTINGS_WRITE_SCOPE = "settings:write"
_SETTINGS_UPDATE_SCOPE = "settings:update"
_SETTINGS_DELETE_SCOPE = "settings:delete"

# ツール名 -> 必要スコープ（list_tools のフィルタリングに使用）
#
# APIキーで実行できるREST操作は原則すべて対応するMCPツールを持つ（MCPとREST APIの
# 公開範囲を統一する方針）。ただし以下はGUI操作時の利便性のためだけの機能
# （PDF明細解析・レシートのクイックスキャン・エッジ検出・Embedding再構築・カテゴリ提案・
# 入力補完・よく使う項目・月次登録リマインダーの非表示設定）であり、そもそもAPIキー認証を
# 受け付けない（require_account_jwt_only）ためMCPツール化していない。
_TOOL_SCOPES: dict[str, str] = {
    # --- 取引: 参照 ---
    "list_transactions": _TRANSACTIONS_READ_SCOPE,
    "search_transactions": _TRANSACTIONS_READ_SCOPE,
    "search_transactions_semantic": _TRANSACTIONS_READ_SCOPE,
    "get_transaction": _TRANSACTIONS_READ_SCOPE,
    "list_recent_transactions": _TRANSACTIONS_READ_SCOPE,
    "list_pending_transactions": _TRANSACTIONS_READ_SCOPE,
    # --- 取引: 新規登録・更新・削除 ---
    "create_transaction": _TRANSACTIONS_WRITE_SCOPE,
    "update_transaction": _TRANSACTIONS_UPDATE_SCOPE,
    "delete_transaction": _TRANSACTIONS_DELETE_SCOPE,
    "restore_transaction": _TRANSACTIONS_DELETE_SCOPE,
    "cancel_transaction": _TRANSACTIONS_UPDATE_SCOPE,
    "uncancel_transaction": _TRANSACTIONS_UPDATE_SCOPE,
    "reorder_transactions": _TRANSACTIONS_UPDATE_SCOPE,
    "update_settlement_period": _TRANSACTIONS_UPDATE_SCOPE,
    "reorder_settlement_transactions": _TRANSACTIONS_UPDATE_SCOPE,
    # --- 残高・決済サイクル・レポート（参照のみ） ---
    "get_balance": _TRANSACTIONS_READ_SCOPE,
    "get_month_start_balance": _TRANSACTIONS_READ_SCOPE,
    "get_annual_usage": _TRANSACTIONS_READ_SCOPE,
    "list_settlements": _TRANSACTIONS_READ_SCOPE,
    "calculate_settlement": _TRANSACTIONS_READ_SCOPE,
    "get_monthly_summary": _TRANSACTIONS_READ_SCOPE,
    "get_monthly_overview": _TRANSACTIONS_READ_SCOPE,
    # --- 月次一括生成 ---
    "preview_monthly_generate": _TRANSACTIONS_READ_SCOPE,
    "confirm_monthly_generate": _TRANSACTIONS_WRITE_SCOPE,
    # --- PDF明細取り込み（確定登録のみ。解析はGUI専用） ---
    "confirm_pdf_import": _TRANSACTIONS_WRITE_SCOPE,
    # --- レシート ---
    "get_receipt": _TRANSACTIONS_READ_SCOPE,
    "get_receipt_image": _TRANSACTIONS_READ_SCOPE,
    "list_receipt_items": _TRANSACTIONS_READ_SCOPE,
    "search_receipt_items": _TRANSACTIONS_READ_SCOPE,
    "upload_receipt": _TRANSACTIONS_WRITE_SCOPE,
    "reparse_receipt": _TRANSACTIONS_UPDATE_SCOPE,
    "delete_receipt": _TRANSACTIONS_DELETE_SCOPE,
    # --- 設定: 参照 ---
    "list_categories": _SETTINGS_READ_SCOPE,
    "list_payment_methods": _SETTINGS_READ_SCOPE,
    "list_recurring": _SETTINGS_READ_SCOPE,
    # --- 設定: 新規登録・更新・削除 ---
    "create_category": _SETTINGS_WRITE_SCOPE,
    "update_category": _SETTINGS_UPDATE_SCOPE,
    "delete_category": _SETTINGS_DELETE_SCOPE,
    "reorder_categories": _SETTINGS_UPDATE_SCOPE,
    "create_payment_method": _SETTINGS_WRITE_SCOPE,
    "update_payment_method": _SETTINGS_UPDATE_SCOPE,
    "delete_payment_method": _SETTINGS_DELETE_SCOPE,
    "reorder_payment_methods": _SETTINGS_UPDATE_SCOPE,
    "create_recurring": _SETTINGS_WRITE_SCOPE,
    "update_recurring": _SETTINGS_UPDATE_SCOPE,
    "delete_recurring": _SETTINGS_DELETE_SCOPE,
}


# LiteLLM等のMCPクライアントはツールの `annotations`（readOnlyHint/destructiveHint/
# idempotentHint/openWorldHint）を見て「参照」「新規作成」「更新」「削除」等に分類する。
# 未設定のツールは "Unclassified" として一括表示されてしまうため、_TOOL_SCOPES の
# read/write/update/delete 分類にあわせて付与する。
_READ_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False,
)
_WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False,
)
_UPDATE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False,
)
_DELETE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False,
)

class _ScopedMCPServer(MCPServer):
    """APIキーのスコープに応じてツール一覧を動的に絞り込む MCPServer"""

    async def _handle_list_tools(
        self, ctx: ServerRequestContext[Any], params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        result = await super()._handle_list_tools(ctx, params)
        request: Request | None = ctx.request
        if request is None:
            return ListToolsResult(tools=[])

        token = _extract_bearer_token(request)
        if token is None:
            return ListToolsResult(tools=[])

        async with AsyncSessionLocal() as db:
            scopes = await get_api_key_scopes(token, db)

        if scopes is None:
            return ListToolsResult(tools=[])
        if "*" in scopes:
            return result
        return ListToolsResult(tools=[t for t in result.tools if _TOOL_SCOPES.get(t.name) in scopes])


def _extract_bearer_token(request: Request) -> str | None:
    """Authorization: Bearer <token> ヘッダーからトークン文字列を取り出す"""
    auth_header = request.headers.get("authorization", "")
    if not auth_header.lower().startswith("bearer "):
        return None
    return auth_header[len("Bearer "):].strip()


def _get_request(ctx: Context) -> Request:
    request = ctx.request_context.request
    if request is None:
        raise RuntimeError("この操作はHTTP経由のMCPリクエストでのみサポートされます")
    return request


async def _resolve_account(ctx: Context, required_scope: str) -> tuple[str, str]:
    """(account_id, token) を返す。APIキーが無効・スコープ不足の場合は例外を送出する"""
    request = _get_request(ctx)
    token = _extract_bearer_token(request)
    if token is None:
        raise PermissionError("Authorization: Bearer <APIキー> ヘッダーが必要です")

    async with AsyncSessionLocal() as db:
        try:
            _, account_id = await authenticate_api_key_for_mcp(token, db, required_scope=required_scope)
        finally:
            await db.commit()
    return account_id, token


async def _call_rest(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    token: str,
    **kwargs: Any,
) -> Any:
    """既存の REST エンドポイントを ASGI 内部呼び出しで叩く"""
    response = await client.request(
        method,
        path,
        headers={"Authorization": f"Bearer {token}"},
        **kwargs,
    )
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except (ValueError, AttributeError):
            detail = response.text
        raise ValueError(f"[{response.status_code}] {detail}")
    if response.status_code == 204 or not response.content:
        return {"result": "ok"}
    return response.json()


async def _call_rest_upload(
    client: httpx.AsyncClient,
    path: str,
    token: str,
    file_content_base64: str,
    filename: str,
    mime_type: str,
    **kwargs: Any,
) -> Any:
    """base64エンコードされたファイルを multipart/form-data として REST エンドポイントに送る"""
    try:
        raw_bytes = base64.b64decode(file_content_base64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError(f"file_content_base64 のデコードに失敗しました: {e}") from e

    response = await client.post(
        path,
        headers={"Authorization": f"Bearer {token}"},
        files={"file": (filename, raw_bytes, mime_type)},
        **kwargs,
    )
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except (ValueError, AttributeError):
            detail = response.text
        raise ValueError(f"[{response.status_code}] {detail}")
    return response.json()


async def _call_rest_download_base64(
    client: httpx.AsyncClient,
    path: str,
    token: str,
    **kwargs: Any,
) -> dict[str, str]:
    """REST エンドポイントからバイナリを取得し、base64文字列として返す"""
    response = await client.get(
        path,
        headers={"Authorization": f"Bearer {token}"},
        **kwargs,
    )
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except (ValueError, AttributeError):
            detail = response.text
        raise ValueError(f"[{response.status_code}] {detail}")
    return {
        "content_base64": base64.b64encode(response.content).decode("ascii"),
        "mime_type": response.headers.get("content-type", "application/octet-stream"),
    }


async def _call_rest_sse_snapshot(
    client: httpx.AsyncClient,
    path: str,
    token: str,
) -> Any:
    """SSEストリームの最初の1イベントだけを読んで切断する（現在の進捗のスナップショット取得用）"""
    async with client.stream(
        "GET", path, headers={"Authorization": f"Bearer {token}"},
    ) as response:
        if response.status_code >= 400:
            body = await response.aread()
            raise ValueError(f"[{response.status_code}] {body.decode(errors='replace')}")
        async for line in response.aiter_lines():
            if line.startswith("data:"):
                return json.loads(line[len("data:"):].strip())
    return {"status": "unknown"}


def build_mcp_asgi_app(fastapi_app: FastAPI) -> Starlette:
    """家計簿MCPサーバーを構築し、ルートパスにHTTPエンドポイントを持つASGIアプリを返す"""

    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=fastapi_app),
        base_url="http://mcp-internal",
        timeout=30.0,
    )
    fastapi_app.state.mcp_http_client = client

    mcp = _ScopedMCPServer(
        name="kakeibo",
        title="家計簿",
        description="夫婦2人用家計簿アプリの取引データをAPIキー認証で操作するMCPサーバー",
        version="1.0.0",
    )

    @mcp.tool(description="月別の取引一覧を取得する（利用日ベースまたは口座変動ベース）", annotations=_READ_ANNOTATIONS)
    async def list_transactions(
        month: Annotated[str, Field(description="YYYY-MM 形式")],
        ctx: Context,
        view: Annotated[
            str, Field(description="transaction_date（利用日ベース）または settlement（口座変動ベース）")
        ] = "transaction_date",
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/transactions", token,
            params={"month": month, "view": view},
        )

    @mcp.tool(description="取引を検索する（説明文の部分一致・金額範囲・種別・カテゴリ等で絞り込み、全期間横断）", annotations=_READ_ANNOTATIONS)
    async def search_transactions(
        ctx: Context,
        q: Annotated[str, Field(description="検索キーワード（説明文の部分一致）")] = "",
        amount_min: Annotated[int | None, Field(description="最小金額", ge=0)] = None,
        amount_max: Annotated[int | None, Field(description="最大金額", ge=0)] = None,
        type: Annotated[str | None, Field(description="income または expense")] = None,
        category_id: Annotated[str | None, Field(description="カテゴリID")] = None,
        payment_method_id: Annotated[str | None, Field(description="支払い方法ID")] = None,
        status: Annotated[str | None, Field(description="pending または confirmed")] = None,
        limit: Annotated[int, Field(description="取得件数", ge=1, le=200)] = 50,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        params: dict[str, Any] = {"q": q, "limit": limit}
        for key, value in (
            ("amount_min", amount_min),
            ("amount_max", amount_max),
            ("type", type),
            ("category_id", category_id),
            ("payment_method_id", payment_method_id),
            ("status", status),
        ):
            if value is not None:
                params[key] = value
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/transactions/search", token, params=params,
        )

    @mcp.tool(description="ID指定で取引を1件取得する", annotations=_READ_ANNOTATIONS)
    async def get_transaction(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/transactions/{transaction_id}", token,
        )

    @mcp.tool(description="最近作成・更新された取引を返す", annotations=_READ_ANNOTATIONS)
    async def list_recent_transactions(
        ctx: Context,
        limit: Annotated[int, Field(description="取得件数", ge=1, le=100)] = 20,
        offset: Annotated[int, Field(description="取得開始位置", ge=0)] = 0,
        include_deleted: Annotated[bool, Field(description="論理削除済みの取引も含めるか")] = False,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/transactions/recent", token,
            params={"limit": limit, "offset": offset, "include_deleted": include_deleted},
        )

    @mcp.tool(description="未確認（pending）の取引をすべて返す（古い順）", annotations=_READ_ANNOTATIONS)
    async def list_pending_transactions(ctx: Context) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/transactions/pending", token,
        )

    @mcp.tool(description="カテゴリ一覧を取得する（取引作成・更新時の category_id の特定に使用）", annotations=_READ_ANNOTATIONS)
    async def list_categories(ctx: Context) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/categories", token,
        )

    @mcp.tool(description="支払い方法一覧を取得する（取引作成・更新時の payment_method_id の特定に使用）", annotations=_READ_ANNOTATIONS)
    async def list_payment_methods(ctx: Context) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/payment-methods", token,
        )

    @mcp.tool(
        description=(
            "取引を新規作成する。"
            "ポイント利用（値引き含む）がある支出では、amount には利用額（ポイント込みの元の金額）ではなく、ポイントを差し引いた実質支払額を指定する。"
            "利用額は amount + point_usage として扱われる。"
            "例: 3,600円のうち1,000ポイント利用なら amount=2600, point_usage=1000。"
            "全額ポイント利用なら amount=0, point_usage=3600。"
            "照合済みの引き落とし月に入る場合は、allow_reconciled=true を指定しない限り 409 エラーで拒否される。"
        ),
        annotations=_WRITE_ANNOTATIONS,
    )
    async def create_transaction(
        type: Annotated[str, Field(description="income（収入）または expense（支出）")],
        amount: Annotated[
            int,
            Field(description="実質支払額（ポイント利用額を差し引いた後の金額）。利用額そのものではない", ge=0),
        ],
        transaction_date: Annotated[str, Field(description="取引日（YYYY-MM-DD）")],
        ctx: Context,
        category_id: Annotated[str | None, Field(description="カテゴリID")] = None,
        payment_method_id: Annotated[str | None, Field(description="支払い方法ID")] = None,
        description: Annotated[str, Field(description="内容・メモ")] = "",
        status: Annotated[str, Field(description="pending または confirmed")] = "confirmed",
        point_usage: Annotated[
            int | None,
            Field(description="ポイント利用額・値引額（支出のみ）。amount とは別枠で、amount からは差し引き済みであること", ge=0),
        ] = None,
        settlement_year_month: Annotated[
            str | None,
            Field(
                description="引き落とし月（YYYY-MM。クレジットカード払いの支出のみ有効）。省略時は取引日と支払い方法の締め日から自動算出する。カード会社の明細で支払月が自動算出とずれている場合（月末利用が翌々月請求に回った等）に指定する",
                pattern=r"^\d{4}-\d{2}$",
            ),
        ] = None,
        allow_reconciled: Annotated[
            bool,
            Field(description="照合済みの引き落とし月の集計が変わる場合でも実行するか。false（既定）では 409 エラーで拒否される。利用者の了承を得た場合のみ true にする"),
        ] = False,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_WRITE_SCOPE)
        body = {
            "type": type,
            "amount": amount,
            "transaction_date": transaction_date,
            "category_id": category_id,
            "payment_method_id": payment_method_id,
            "description": description,
            "status": status,
            "point_usage": point_usage,
            "override_year_month": settlement_year_month,
            "allow_reconciled": allow_reconciled,
        }
        return await _call_rest(
            client, "POST", f"/api/accounts/{account_id}/transactions", token, json=body,
        )

    @mcp.tool(
        description=(
            "取引を更新する（部分更新。指定したフィールドのみ変更される）。"
            "amount は実質支払額（ポイント利用額を差し引いた後の金額）で、利用額は amount + point_usage として扱われる。"
            "point_usage を変更しても amount は自動で再計算されないため、point_usage を設定・変更するときは amount も「利用額 - point_usage」に更新すること。"
            "例: 3,600円の取引を全額ポイント利用に変える場合は amount=0, point_usage=3600 を同時に指定する（point_usage だけ変えると利用額が7,200円になり二重計上される）。"
            "照合済みの引き落とし月の集計が変わる更新（照合済みの月の取引の金額・種別・状態の変更、照合済みの月への移動・照合済みの月からの移動）は、allow_reconciled=true を指定しない限り 409 エラーで拒否される。"
        ),
        annotations=_UPDATE_ANNOTATIONS,
    )
    async def update_transaction(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
        type: Annotated[str | None, Field(description="income または expense")] = None,
        amount: Annotated[
            int | None,
            Field(description="実質支払額（ポイント利用額を差し引いた後の金額）。利用額そのものではない", ge=0),
        ] = None,
        transaction_date: Annotated[str | None, Field(description="取引日（YYYY-MM-DD）")] = None,
        category_id: Annotated[str | None, Field(description="カテゴリID")] = None,
        payment_method_id: Annotated[str | None, Field(description="支払い方法ID")] = None,
        description: Annotated[str | None, Field(description="内容・メモ")] = None,
        status: Annotated[str | None, Field(description="pending または confirmed")] = None,
        point_usage: Annotated[
            int | None,
            Field(description="ポイント利用額・値引額（支出のみ）。変更時は amount も合わせて更新すること", ge=0),
        ] = None,
        settlement_year_month: Annotated[
            str | None,
            Field(
                description="引き落とし月（YYYY-MM。クレジットカード払いの支出のみ有効）。指定すると取引日・支払い方法からの自動算出より優先される。省略したまま取引日や支払い方法を変更すると引き落とし月は自動算出し直されるため、手動で移した月を維持したい場合は同時に指定すること",
                pattern=r"^\d{4}-\d{2}$",
            ),
        ] = None,
        allow_reconciled: Annotated[
            bool,
            Field(description="照合済みの引き落とし月の集計が変わる場合でも実行するか。false（既定）では 409 エラーで拒否される。利用者の了承を得た場合のみ true にする"),
        ] = False,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_UPDATE_SCOPE)
        body = {
            key: value
            for key, value in (
                ("type", type),
                ("amount", amount),
                ("transaction_date", transaction_date),
                ("category_id", category_id),
                ("payment_method_id", payment_method_id),
                ("description", description),
                ("status", status),
                ("point_usage", point_usage),
                ("override_year_month", settlement_year_month),
            )
            if value is not None
        }
        body["allow_reconciled"] = allow_reconciled
        return await _call_rest(
            client, "PUT", f"/api/accounts/{account_id}/transactions/{transaction_id}", token, json=body,
        )

    @mcp.tool(description="取引を論理削除する", annotations=_DELETE_ANNOTATIONS)
    async def delete_transaction(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_DELETE_SCOPE)
        return await _call_rest(
            client, "DELETE", f"/api/accounts/{account_id}/transactions/{transaction_id}", token,
        )

    @mcp.tool(description="論理削除された取引を復元する", annotations=_DELETE_ANNOTATIONS)
    async def restore_transaction(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_DELETE_SCOPE)
        return await _call_rest(
            client, "POST", f"/api/accounts/{account_id}/transactions/{transaction_id}/restore", token,
        )

    @mcp.tool(description="取引をキャンセルする（一覧には残るが残高計算から除外される）", annotations=_UPDATE_ANNOTATIONS)
    async def cancel_transaction(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_UPDATE_SCOPE)
        return await _call_rest(
            client, "POST", f"/api/accounts/{account_id}/transactions/{transaction_id}/cancel", token,
        )

    @mcp.tool(description="キャンセルされた取引を元に戻す", annotations=_UPDATE_ANNOTATIONS)
    async def uncancel_transaction(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_UPDATE_SCOPE)
        return await _call_rest(
            client, "POST", f"/api/accounts/{account_id}/transactions/{transaction_id}/uncancel", token,
        )

    @mcp.tool(description="同一日付内の取引の表示順を更新する", annotations=_UPDATE_ANNOTATIONS)
    async def reorder_transactions(
        ordered_ids: Annotated[list[str], Field(description="新しい並び順での取引IDリスト")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_UPDATE_SCOPE)
        return await _call_rest(
            client, "PATCH", f"/api/accounts/{account_id}/transactions/reorder", token,
            json={"ordered_ids": ordered_ids},
        )

    @mcp.tool(description="口座変動ベース表示の同一日付内の表示順を更新する", annotations=_UPDATE_ANNOTATIONS)
    async def reorder_settlement_transactions(
        items: Annotated[
            list[dict[str, Any]],
            Field(description="各要素は settlement_period_id か transaction_id のいずれかと sort_order を持つ"),
        ],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_UPDATE_SCOPE)
        return await _call_rest(
            client, "PATCH", f"/api/accounts/{account_id}/transactions/reorder-settlement", token,
            json={"items": items},
        )

    @mcp.tool(description="引き落とし期間の引き落とし日・照合済みフラグを更新する（部分更新）", annotations=_UPDATE_ANNOTATIONS)
    async def update_settlement_period(
        settlement_period_id: Annotated[str, Field(description="引き落とし期間ID")],
        ctx: Context,
        settlement_date: Annotated[str | None, Field(description="引き落とし日（YYYY-MM-DD）")] = None,
        reconciled: Annotated[bool | None, Field(description="照合済みフラグ")] = None,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_UPDATE_SCOPE)
        body = {
            key: value
            for key, value in (("settlement_date", settlement_date), ("reconciled", reconciled))
            if value is not None
        }
        return await _call_rest(
            client, "PATCH",
            f"/api/accounts/{account_id}/transactions/settlement-periods/{settlement_period_id}",
            token, json=body,
        )

    @mcp.tool(description="Embeddingベクトル類似度で取引を意味検索する（全期間横断）", annotations=_READ_ANNOTATIONS)
    async def search_transactions_semantic(
        q: Annotated[str, Field(description="検索クエリ（意味検索）")],
        ctx: Context,
        limit: Annotated[int, Field(description="取得件数", ge=1, le=200)] = 50,
        threshold: Annotated[
            float | None, Field(description="類似度しきい値（省略時はAppSettings設定値を使用）", ge=0.0, le=1.0)
        ] = None,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        params: dict[str, Any] = {"q": q, "limit": limit}
        if threshold is not None:
            params["threshold"] = threshold
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/transactions/search/semantic", token, params=params,
        )

    @mcp.tool(description="口座残高・カード引落待ち金額・引き落とし後の残高を返す", annotations=_READ_ANNOTATIONS)
    async def get_balance(ctx: Context) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(client, "GET", f"/api/accounts/{account_id}/balance", token)

    @mcp.tool(description="指定月の月初残高を返す", annotations=_READ_ANNOTATIONS)
    async def get_month_start_balance(
        month: Annotated[str, Field(description="YYYY-MM 形式")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/balance/at-month-start", token,
            params={"month": month},
        )

    @mcp.tool(description="年間利用額集計が有効なカードの利用額を返す", annotations=_READ_ANNOTATIONS)
    async def get_annual_usage(ctx: Context) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(client, "GET", f"/api/accounts/{account_id}/balance/annual-usage", token)

    @mcp.tool(description="カード決済サイクル一覧を取得する（SettlementPeriodベースでグループ化）", annotations=_READ_ANNOTATIONS)
    async def list_settlements(
        ctx: Context,
        card_id: Annotated[str | None, Field(description="支払い方法IDでフィルタ")] = None,
        month: Annotated[str | None, Field(description="YYYY-MM形式でフィルタ")] = None,
        reconciled: Annotated[
            bool | None, Field(description="True=照合済みのみ / False=未照合のみ / 未指定=全件")
        ] = None,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        params: dict[str, Any] = {}
        for key, value in (("card_id", card_id), ("month", month), ("reconciled", reconciled)):
            if value is not None:
                params[key] = value
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/settlements", token, params=params,
        )

    @mcp.tool(description="取引日と支払い方法から引き落とし月・引き落とし日を算出する", annotations=_READ_ANNOTATIONS)
    async def calculate_settlement(
        transaction_date: Annotated[str, Field(description="取引日（YYYY-MM-DD）")],
        payment_method_id: Annotated[str, Field(description="支払い方法ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/settlements/calculate", token,
            params={"transaction_date": transaction_date, "payment_method_id": payment_method_id},
        )

    @mcp.tool(description="指定月の月次収支サマリーを返す", annotations=_READ_ANNOTATIONS)
    async def get_monthly_summary(
        month: Annotated[str, Field(description="YYYY-MM 形式")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/reports/monthly-summary", token,
            params={"month": month},
        )

    @mcp.tool(description="指定月の詳細集計レポート（カテゴリ別内訳・日別収支・月次推移等）を返す", annotations=_READ_ANNOTATIONS)
    async def get_monthly_overview(
        month: Annotated[str, Field(description="YYYY-MM 形式")],
        ctx: Context,
        average_months: Annotated[int, Field(description="支出カテゴリ平均の対象月数", ge=1, le=12)] = 3,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/reports/monthly-overview", token,
            params={"month": month, "average_months": average_months},
        )

    @mcp.tool(description="定期取引テンプレートから指定月の月次一括生成プレビューを取得する", annotations=_READ_ANNOTATIONS)
    async def preview_monthly_generate(
        month: Annotated[str, Field(description="YYYY-MM 形式")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/monthly-generate/preview", token,
            params={"month": month},
        )

    @mcp.tool(description="月次一括生成を確定して取引を登録する", annotations=_WRITE_ANNOTATIONS)
    async def confirm_monthly_generate(
        items: Annotated[
            list[dict[str, Any]],
            Field(description="各要素: recurring_id, transaction_date, type, description, amount, category_id?, payment_method_id?, status?"),
        ],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_WRITE_SCOPE)
        return await _call_rest(
            client, "POST", f"/api/accounts/{account_id}/monthly-generate/confirm", token,
            json={"items": items},
        )

    @mcp.tool(description="PDF明細解析（GUIで実行）の結果として選択された明細を一括登録する", annotations=_WRITE_ANNOTATIONS)
    async def confirm_pdf_import(
        items: Annotated[
            list[dict[str, Any]],
            Field(description="各要素: transaction_date, description, amount, payment_method_id, category_id?"),
        ],
        ctx: Context,
        settlement_year_month: Annotated[
            str | None, Field(description="引き落とし年月（YYYY-MM）。省略時は取引日から自動算出")
        ] = None,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_WRITE_SCOPE)
        body: dict[str, Any] = {"items": items}
        if settlement_year_month is not None:
            body["settlement_year_month"] = settlement_year_month
        return await _call_rest(
            client, "POST", f"/api/accounts/{account_id}/pdf-import/confirm", token, json=body,
        )

    @mcp.tool(description="取引に紐づくレシート画像のメタ情報と読み取りアイテムを取得する", annotations=_READ_ANNOTATIONS)
    async def get_receipt(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/receipts/transactions/{transaction_id}/receipt", token,
        )

    @mcp.tool(description="レシート画像ファイルをbase64で取得する", annotations=_READ_ANNOTATIONS)
    async def get_receipt_image(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
        thumbnail: Annotated[bool, Field(description="trueの場合サムネイルを返す（なければフルサイズ）")] = False,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest_download_base64(
            client,
            f"/api/accounts/{account_id}/receipts/transactions/{transaction_id}/receipt/image",
            token, params={"thumbnail": thumbnail},
        )

    @mcp.tool(description="レシート画像をアップロードし、OCRをバックグラウンドで実行する", annotations=_WRITE_ANNOTATIONS)
    async def upload_receipt(
        transaction_id: Annotated[str, Field(description="取引ID")],
        image_base64: Annotated[str, Field(description="画像ファイルのbase64エンコード文字列")],
        filename: Annotated[str, Field(description="ファイル名")],
        mime_type: Annotated[str, Field(description="MIMEタイプ（例: image/jpeg）")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_WRITE_SCOPE)
        return await _call_rest_upload(
            client,
            f"/api/accounts/{account_id}/receipts/transactions/{transaction_id}/receipt",
            token, image_base64, filename, mime_type,
        )

    @mcp.tool(description="既存のレシート画像を再度OCR解析する（プロンプト変更後の再実行用）", annotations=_UPDATE_ANNOTATIONS)
    async def reparse_receipt(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_UPDATE_SCOPE)
        return await _call_rest(
            client, "POST",
            f"/api/accounts/{account_id}/receipts/transactions/{transaction_id}/receipt/reparse", token,
        )

    @mcp.tool(description="レシート画像と読み取りアイテムを削除する", annotations=_DELETE_ANNOTATIONS)
    async def delete_receipt(
        transaction_id: Annotated[str, Field(description="取引ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_DELETE_SCOPE)
        return await _call_rest(
            client, "DELETE", f"/api/accounts/{account_id}/receipts/transactions/{transaction_id}/receipt", token,
        )

    @mcp.tool(description="口座内の全取引のレシートアイテムを一覧取得する（ページネーション対応）", annotations=_READ_ANNOTATIONS)
    async def list_receipt_items(
        ctx: Context,
        offset: Annotated[int, Field(description="取得開始位置", ge=0)] = 0,
        limit: Annotated[int, Field(description="取得件数", ge=1)] = 20,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/receipts/receipt-items", token,
            params={"offset": offset, "limit": limit},
        )

    @mcp.tool(description="レシートアイテムを商品名で検索する（テキスト部分一致 + ベクター類似検索）", annotations=_READ_ANNOTATIONS)
    async def search_receipt_items(
        ctx: Context,
        q: Annotated[str, Field(description="検索キーワード")] = "",
        limit: Annotated[int, Field(description="取得件数", ge=1)] = 50,
        use_vector: Annotated[bool, Field(description="ベクター類似検索も併用するか")] = True,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _TRANSACTIONS_READ_SCOPE)
        return await _call_rest(
            client, "GET", f"/api/accounts/{account_id}/receipts/receipt-items/search", token,
            params={"q": q, "limit": limit, "use_vector": use_vector},
        )

    @mcp.tool(description="定期取引一覧を取得する", annotations=_READ_ANNOTATIONS)
    async def list_recurring(ctx: Context) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_READ_SCOPE)
        return await _call_rest(client, "GET", f"/api/accounts/{account_id}/recurring", token)

    @mcp.tool(description="定期取引を新規作成する", annotations=_WRITE_ANNOTATIONS)
    async def create_recurring(
        type: Annotated[str, Field(description="income または expense")],
        amount: Annotated[int, Field(description="取引金額", ge=0)],
        day_of_month: Annotated[int, Field(description="生成日（1〜28、または末日は31）", ge=1, le=31)],
        ctx: Context,
        category_id: Annotated[str | None, Field(description="カテゴリID")] = None,
        description: Annotated[str, Field(description="内容・メモ")] = "",
        payment_method_id: Annotated[str | None, Field(description="支払い方法ID")] = None,
        offset_months: Annotated[int, Field(description="生成月のオフセット", ge=0, le=12)] = 0,
        default_pending: Annotated[bool, Field(description="生成時のデフォルトをpendingにするか")] = False,
        adjust_for_holiday: Annotated[bool, Field(description="休日の場合に翌営業日へ調整するか")] = False,
        start_date: Annotated[str | None, Field(description="開始日（YYYY-MM-DD）")] = None,
        end_date: Annotated[str | None, Field(description="終了日（YYYY-MM-DD）")] = None,
        is_active: Annotated[bool, Field(description="有効かどうか")] = True,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_WRITE_SCOPE)
        body = {
            "type": type,
            "amount": amount,
            "day_of_month": day_of_month,
            "category_id": category_id,
            "description": description,
            "payment_method_id": payment_method_id,
            "offset_months": offset_months,
            "default_pending": default_pending,
            "adjust_for_holiday": adjust_for_holiday,
            "start_date": start_date,
            "end_date": end_date,
            "is_active": is_active,
        }
        return await _call_rest(
            client, "POST", f"/api/accounts/{account_id}/recurring", token, json=body,
        )

    @mcp.tool(description="定期取引を更新する（部分更新。指定したフィールドのみ変更される）", annotations=_UPDATE_ANNOTATIONS)
    async def update_recurring(
        recurring_id: Annotated[str, Field(description="定期取引ID")],
        ctx: Context,
        type: Annotated[str | None, Field(description="income または expense")] = None,
        amount: Annotated[int | None, Field(description="取引金額", ge=0)] = None,
        category_id: Annotated[str | None, Field(description="カテゴリID")] = None,
        description: Annotated[str | None, Field(description="内容・メモ")] = None,
        payment_method_id: Annotated[str | None, Field(description="支払い方法ID")] = None,
        day_of_month: Annotated[int | None, Field(description="生成日（1〜28、または末日は31）", ge=1, le=31)] = None,
        offset_months: Annotated[int | None, Field(description="生成月のオフセット", ge=0, le=12)] = None,
        default_pending: Annotated[bool | None, Field(description="生成時のデフォルトをpendingにするか")] = None,
        adjust_for_holiday: Annotated[bool | None, Field(description="休日の場合に翌営業日へ調整するか")] = None,
        start_date: Annotated[str | None, Field(description="開始日（YYYY-MM-DD）")] = None,
        end_date: Annotated[str | None, Field(description="終了日（YYYY-MM-DD）")] = None,
        is_active: Annotated[bool | None, Field(description="有効かどうか")] = None,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_UPDATE_SCOPE)
        body = {
            key: value
            for key, value in (
                ("type", type),
                ("amount", amount),
                ("category_id", category_id),
                ("description", description),
                ("payment_method_id", payment_method_id),
                ("day_of_month", day_of_month),
                ("offset_months", offset_months),
                ("default_pending", default_pending),
                ("adjust_for_holiday", adjust_for_holiday),
                ("start_date", start_date),
                ("end_date", end_date),
                ("is_active", is_active),
            )
            if value is not None
        }
        return await _call_rest(
            client, "PUT", f"/api/accounts/{account_id}/recurring/{recurring_id}", token, json=body,
        )

    @mcp.tool(description="定期取引を削除する", annotations=_DELETE_ANNOTATIONS)
    async def delete_recurring(
        recurring_id: Annotated[str, Field(description="定期取引ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_DELETE_SCOPE)
        return await _call_rest(
            client, "DELETE", f"/api/accounts/{account_id}/recurring/{recurring_id}", token,
        )

    @mcp.tool(description="カテゴリを新規作成する", annotations=_WRITE_ANNOTATIONS)
    async def create_category(
        name: Annotated[str, Field(description="カテゴリ名", min_length=1, max_length=100)],
        ctx: Context,
        icon: Annotated[str | None, Field(description="アイコン")] = None,
        sort_order: Annotated[int, Field(description="表示順")] = 0,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_WRITE_SCOPE)
        return await _call_rest(
            client, "POST", f"/api/accounts/{account_id}/categories", token,
            json={"name": name, "icon": icon, "sort_order": sort_order},
        )

    @mcp.tool(description="カテゴリを更新する（部分更新。指定したフィールドのみ変更される）", annotations=_UPDATE_ANNOTATIONS)
    async def update_category(
        category_id: Annotated[str, Field(description="カテゴリID")],
        ctx: Context,
        name: Annotated[str | None, Field(description="カテゴリ名", min_length=1, max_length=100)] = None,
        icon: Annotated[str | None, Field(description="アイコン")] = None,
        sort_order: Annotated[int | None, Field(description="表示順")] = None,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_UPDATE_SCOPE)
        body = {
            key: value
            for key, value in (("name", name), ("icon", icon), ("sort_order", sort_order))
            if value is not None
        }
        return await _call_rest(
            client, "PUT", f"/api/accounts/{account_id}/categories/{category_id}", token, json=body,
        )

    @mcp.tool(description="カテゴリを削除する", annotations=_DELETE_ANNOTATIONS)
    async def delete_category(
        category_id: Annotated[str, Field(description="カテゴリID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_DELETE_SCOPE)
        return await _call_rest(
            client, "DELETE", f"/api/accounts/{account_id}/categories/{category_id}", token,
        )

    @mcp.tool(description="カテゴリの表示順を更新する", annotations=_UPDATE_ANNOTATIONS)
    async def reorder_categories(
        ordered_ids: Annotated[list[str], Field(description="新しい並び順でのカテゴリIDリスト")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_UPDATE_SCOPE)
        return await _call_rest(
            client, "PATCH", f"/api/accounts/{account_id}/categories/reorder", token,
            json={"ordered_ids": ordered_ids},
        )

    @mcp.tool(description="支払い方法を新規作成する", annotations=_WRITE_ANNOTATIONS)
    async def create_payment_method(
        name: Annotated[str, Field(description="支払い方法名", min_length=1, max_length=100)],
        type: Annotated[str, Field(description="bank_transfer / cash / credit_card / e_money / prepaid など")],
        ctx: Context,
        closing_day: Annotated[int | None, Field(description="締め日", ge=1, le=31)] = None,
        settlement_day: Annotated[int | None, Field(description="引き落とし日", ge=1, le=31)] = None,
        settlement_offset_months: Annotated[int | None, Field(description="引き落とし月オフセット", ge=0)] = None,
        sort_order: Annotated[int, Field(description="表示順")] = 0,
        is_active: Annotated[bool, Field(description="有効かどうか")] = True,
        adjust_for_holiday: Annotated[bool, Field(description="休日の場合に翌営業日へ調整するか")] = False,
        annual_usage_tracking: Annotated[bool, Field(description="年間利用額集計を有効にするか")] = False,
        annual_usage_start_month: Annotated[int | None, Field(description="年間利用額集計の起算月", ge=1, le=12)] = None,
        annual_usage_start_day: Annotated[int | None, Field(description="年間利用額集計の起算日", ge=1, le=31)] = None,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_WRITE_SCOPE)
        body = {
            "name": name,
            "type": type,
            "closing_day": closing_day,
            "settlement_day": settlement_day,
            "settlement_offset_months": settlement_offset_months,
            "sort_order": sort_order,
            "is_active": is_active,
            "adjust_for_holiday": adjust_for_holiday,
            "annual_usage_tracking": annual_usage_tracking,
            "annual_usage_start_month": annual_usage_start_month,
            "annual_usage_start_day": annual_usage_start_day,
        }
        return await _call_rest(
            client, "POST", f"/api/accounts/{account_id}/payment-methods", token, json=body,
        )

    @mcp.tool(description="支払い方法を更新する（部分更新。指定したフィールドのみ変更される）", annotations=_UPDATE_ANNOTATIONS)
    async def update_payment_method(
        method_id: Annotated[str, Field(description="支払い方法ID")],
        ctx: Context,
        name: Annotated[str | None, Field(description="支払い方法名", min_length=1, max_length=100)] = None,
        type: Annotated[str | None, Field(description="bank_transfer / cash / credit_card / e_money / prepaid など")] = None,
        closing_day: Annotated[int | None, Field(description="締め日", ge=1, le=31)] = None,
        settlement_day: Annotated[int | None, Field(description="引き落とし日", ge=1, le=31)] = None,
        settlement_offset_months: Annotated[int | None, Field(description="引き落とし月オフセット", ge=0)] = None,
        sort_order: Annotated[int | None, Field(description="表示順")] = None,
        is_active: Annotated[bool | None, Field(description="有効かどうか")] = None,
        adjust_for_holiday: Annotated[bool | None, Field(description="休日の場合に翌営業日へ調整するか")] = None,
        annual_usage_tracking: Annotated[bool | None, Field(description="年間利用額集計を有効にするか")] = None,
        annual_usage_start_month: Annotated[int | None, Field(description="年間利用額集計の起算月", ge=1, le=12)] = None,
        annual_usage_start_day: Annotated[int | None, Field(description="年間利用額集計の起算日", ge=1, le=31)] = None,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_UPDATE_SCOPE)
        body = {
            key: value
            for key, value in (
                ("name", name),
                ("type", type),
                ("closing_day", closing_day),
                ("settlement_day", settlement_day),
                ("settlement_offset_months", settlement_offset_months),
                ("sort_order", sort_order),
                ("is_active", is_active),
                ("adjust_for_holiday", adjust_for_holiday),
                ("annual_usage_tracking", annual_usage_tracking),
                ("annual_usage_start_month", annual_usage_start_month),
                ("annual_usage_start_day", annual_usage_start_day),
            )
            if value is not None
        }
        return await _call_rest(
            client, "PUT", f"/api/accounts/{account_id}/payment-methods/{method_id}", token, json=body,
        )

    @mcp.tool(description="支払い方法を削除する", annotations=_DELETE_ANNOTATIONS)
    async def delete_payment_method(
        method_id: Annotated[str, Field(description="支払い方法ID")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_DELETE_SCOPE)
        return await _call_rest(
            client, "DELETE", f"/api/accounts/{account_id}/payment-methods/{method_id}", token,
        )

    @mcp.tool(description="支払い方法の表示順を更新する", annotations=_UPDATE_ANNOTATIONS)
    async def reorder_payment_methods(
        ordered_ids: Annotated[list[str], Field(description="新しい並び順での支払い方法IDリスト")],
        ctx: Context,
    ) -> Any:
        account_id, token = await _resolve_account(ctx, _SETTINGS_UPDATE_SCOPE)
        return await _call_rest(
            client, "PATCH", f"/api/accounts/{account_id}/payment-methods/reorder", token,
            json={"ordered_ids": ordered_ids},
        )

    # MCP SDKはローカル開発サーバーを想定したDNS rebinding対策として既定でHostヘッダーを
    # 127.0.0.1/localhost に限定するが、本アプリはDockerでの実運用ホスト名を問わず動作する必要があり、
    # かつ実際の認可はHostヘッダーではなくAPIキー（Bearerトークン）で行っているため無効化する
    # （他のREST APIエンドポイントもHostヘッダー検証は行っていない）。
    return mcp.streamable_http_app(
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )


class _MountRootShim:
    """`Mount` はマウント先の裸パス（末尾スラッシュなし）にはマッチしない Starlette の仕様があるため、`path` 単体へのアクセスを明示的に MCP サブアプリのルート（`/`）へ委譲するための薄いASGIラッパー。
    """

    def __init__(self, asgi_app: Starlette) -> None:
        self._asgi_app = asgi_app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._asgi_app({**scope, "path": "/", "raw_path": b"/"}, receive, send)


def mount_mcp_app(fastapi_app: FastAPI, path: str, mcp_asgi_app: Starlette) -> None:
    """MCPサブアプリを `path` にマウントする。

    `Mount` だけでは `path` 単体（末尾スラッシュなし、例: "/mcp"）にはアクセスできず
    `path + "/"` 以下にしか到達できないため、`path` 単体を明示的なルートとして別途登録し、両方から到達可能にする。
    """
    fastapi_app.router.routes.append(
        Route(path, endpoint=_MountRootShim(mcp_asgi_app), include_in_schema=False)
    )
    fastapi_app.mount(path, mcp_asgi_app)
