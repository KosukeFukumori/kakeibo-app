"""スコープ定義・REST エンドポイント・MCP ツールの整合性テスト

CLAUDE.md が定める2つの規約を構造的に守らせるための回帰テスト。

1. APIキーでアクセス可能なエンドポイントには必ず明示的なスコープを設定する。
   `require_account_scope()` を引数なしで呼ぶとスコープ検証自体がスキップされ、どのスコープのキーでも呼べる抜け穴になる。
2. APIキーで実行できる REST 操作と MCP ツール（`_TOOL_SCOPES`）を一致させる。

いずれも「実装を足したときにテストが落ちて気付ける」ことを狙う。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from fastapi.routing import iter_route_contexts

from app.mcp_server import _TOOL_SCOPES
from app.routers.api_keys import VALID_SCOPES
from app.routers.scopes import SCOPE_DEFINITIONS, _route_scope

MCP_SERVER_PATH = Path(__file__).resolve().parents[1] / "app" / "mcp_server.py"


def _registered_mcp_tool_names() -> set[str]:
    """`@mcp.tool(...)` で登録されている関数名を mcp_server.py から静的に収集する。

    MCPServer インスタンスは build_mcp_asgi_app のローカル変数で外から触れないため、AST を走査して「実際に登録されているツール名」を取り出す。
    """
    tree = ast.parse(MCP_SERVER_PATH.read_text(encoding="utf-8"))
    names: set[str] = set()

    for node in ast.walk(tree):
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        for decorator in node.decorator_list:
            func = decorator.func if isinstance(decorator, ast.Call) else decorator
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "tool"
                and isinstance(func.value, ast.Name)
                and func.value.id == "mcp"
            ):
                names.add(node.name)
    return names


@pytest.fixture(scope="module")
def mcp_tool_names() -> set[str]:
    return _registered_mcp_tool_names()


def _scoped_routes() -> list[tuple[str, str, str | None]]:
    """(method, path, scope) を口座スコープ付きルートについて列挙する。

    scope が None のものは `require_account_scope()` を引数なしで使っているルート。
    """
    from app.main import app

    routes: list[tuple[str, str, str | None]] = []
    for ctx in iter_route_contexts(app.routes):
        dependant = getattr(ctx, "dependant", None)
        path = ctx.path
        if dependant is None or path is None:
            continue
        has_account_scope_dep = any(
            hasattr(d.call, "api_key_scope") for d in dependant.dependencies
        )
        if not has_account_scope_dep:
            continue
        scope = _route_scope(dependant)
        for method in ctx.methods or set():
            routes.append((method.upper(), path, scope))
    return routes


class TestMcpToolRegistration:
    def test_ast_collection_finds_tools(self, mcp_tool_names: set[str]) -> None:
        """収集ロジック自体が壊れていないことを確かめる（空集合なら以降が無意味になる）"""
        assert len(mcp_tool_names) > 30
        assert "list_transactions" in mcp_tool_names

    def test_every_registered_tool_has_a_scope(self, mcp_tool_names: set[str]) -> None:
        """_TOOL_SCOPES に無いツールは非ワイルドカードキーから不可視になり、事実上死にツールになる"""
        missing = mcp_tool_names - set(_TOOL_SCOPES)
        assert not missing, (
            f"_TOOL_SCOPES への登録が漏れているMCPツール: {sorted(missing)}"
        )

    def test_every_mapped_tool_is_registered(self, mcp_tool_names: set[str]) -> None:
        """実体のないツール名が _TOOL_SCOPES に残っていないこと"""
        stale = set(_TOOL_SCOPES) - mcp_tool_names
        assert not stale, (
            f"_TOOL_SCOPES に残っているが実装が無いツール: {sorted(stale)}"
        )

    def test_tool_scopes_use_valid_scope_values(self) -> None:
        invalid = set(_TOOL_SCOPES.values()) - VALID_SCOPES
        assert not invalid, f"未定義のスコープを参照している: {sorted(invalid)}"

    def test_wildcard_is_not_assigned_to_a_tool(self) -> None:
        """個別ツールに '*' を割り当てるとスコープ制御が骨抜きになる"""
        assert "*" not in _TOOL_SCOPES.values()


class TestScopeDefinitions:
    def test_definitions_match_issuable_scopes(self) -> None:
        """APIキー発行時に受け付けるスコープと、画面に出すスコープ定義を一致させる"""
        assert set(SCOPE_DEFINITIONS) == VALID_SCOPES

    def test_every_definition_has_display_metadata(self) -> None:
        for scope, meta in SCOPE_DEFINITIONS.items():
            assert meta.get("label"), f"{scope} に label がありません"
            assert meta.get("description"), f"{scope} に description がありません"
            assert meta.get("color"), f"{scope} に color がありません"


class TestRouteScopes:
    def test_every_account_scoped_route_declares_a_scope(self) -> None:
        """`require_account_scope()` の引数なし呼び出しを禁止する（スコープ検証が無効化されるため）"""
        unscoped = [(m, p) for m, p, scope in _scoped_routes() if scope is None]
        assert not unscoped, (
            "スコープ未指定の require_account_scope() があります"
            f"（APIキーなら誰でも呼べてしまいます）: {sorted(unscoped)}"
        )

    def test_route_scopes_are_valid_values(self) -> None:
        invalid = {
            (m, p, scope)
            for m, p, scope in _scoped_routes()
            if scope is not None and scope not in VALID_SCOPES
        }
        assert not invalid, f"未定義のスコープを要求しているルート: {sorted(invalid)}"

    def test_no_route_requires_the_wildcard_scope(self) -> None:
        """'*' はキー側が持つ権限であって、ルートが要求するものではない"""
        assert not [(m, p) for m, p, scope in _scoped_routes() if scope == "*"]

    def test_scoped_routes_exist(self) -> None:
        assert len(_scoped_routes()) > 20

    def test_every_declared_scope_is_actually_used(self) -> None:
        """定義だけあって使われていないスコープ（発行できるが何もできないキー）を検出する"""
        used = {scope for _, _, scope in _scoped_routes() if scope}
        unused = VALID_SCOPES - used - {"*"}
        assert not unused, f"どのルートからも要求されていないスコープ: {sorted(unused)}"


class TestScopesEndpoint:
    async def test_lists_endpoints_per_scope(self, client, auth_headers: dict) -> None:
        r = await client.get("/api/scopes", headers=auth_headers)
        assert r.status_code == 200, r.text
        body = r.json()
        assert {s["value"] for s in body} == VALID_SCOPES

    async def test_each_scope_except_wildcard_exposes_endpoints(
        self, client, auth_headers: dict
    ) -> None:
        r = await client.get("/api/scopes", headers=auth_headers)
        for scope in r.json():
            if scope["value"] == "*":
                continue
            assert scope["endpoints"], f"{scope['value']} にエンドポイントが1つもありません"

    async def test_requires_jwt(self, client) -> None:
        assert (await client.get("/api/scopes")).status_code == 401
