"""ログインを、このアプリの外の SSO（OpenID Connect のサーバー）で確かめる。

認可コードフロー（PKCE つき）を使う。
ログインできるのは、LDAP の一覧で許可した人（users.auth が ldap）だけで、SSO のサーバーは「どのユーザー名の人か」を確かめるためだけに使う。
管理者かどうかと使える口座は、LDAP でのログインと同じく、このアプリの DB で決める。
"""

import base64
import hashlib
import logging
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from jwt import PyJWTError

from app.auth import ALGORITHM, SECRET_KEY

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 10
# SSO の画面でコードの受け取りと入力をしている間の猶予
TRANSACTION_EXPIRE_MINUTES = 15
SCOPE = "openid profile"
# 署名の方式。公開鍵で検証できるものだけを受け付ける（none や、共通鍵の HS256 は受け付けない）
ID_TOKEN_ALGORITHMS = ["RS256", "ES256"]
# サーバー間の時計のずれの許容
LEEWAY_SECONDS = 60
_TRANSACTION_TYPE = "oidc_transaction"


class OidcConfigError(RuntimeError):
    """SSO の環境変数の設定が足りない、または値が正しくない。"""


class OidcUnavailableError(Exception):
    """SSO のサーバーにつながらない、または応答が想定と違う。ログインの正否は分からない。"""


class OidcRejectedError(Exception):
    """ログインのやり取りが無効（期限切れ、使用済み、別の画面で始めたものなど）。"""


@dataclass(frozen=True)
class OidcSettings:
    """環境変数から読む SSO のサーバーの接続先。"""

    # 発行元の URL。この下の /.well-known/openid-configuration を読む
    issuer: str
    client_id: str
    client_secret: str
    # ログインのあとに戻ってくる、このアプリの URL（https://…/login/sso）
    redirect_uri: str
    # ログイン画面のボタンの文字
    label: str = "SSO でログイン"
    # このアプリのユーザー名と照合する、ID トークンの項目
    username_claim: str = "preferred_username"


def oidc_settings() -> OidcSettings | None:
    """SSO の接続先を環境変数から読む。OIDC_ISSUER が空なら None（SSO を使わない）。"""
    issuer = os.environ.get("OIDC_ISSUER", "").strip()
    if not issuer:
        return None
    required = ("OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET", "OIDC_REDIRECT_URI")
    if missing := [k for k in required if not os.environ.get(k, "").strip()]:
        raise OidcConfigError(
            f"OIDC_ISSUER を設定したときは、{', '.join(missing)} も設定してください。"
        )
    if urlsplit(issuer).scheme != "https":
        raise OidcConfigError("OIDC_ISSUER は https:// で始まる URL にしてください。")
    redirect_uri = os.environ["OIDC_REDIRECT_URI"].strip()
    if urlsplit(redirect_uri).path != "/login/sso":
        raise OidcConfigError(
            "OIDC_REDIRECT_URI は、このアプリの URL に /login/sso を付けた値にしてください。"
        )
    return OidcSettings(
        issuer=issuer,
        client_id=os.environ["OIDC_CLIENT_ID"].strip(),
        client_secret=os.environ["OIDC_CLIENT_SECRET"].strip(),
        redirect_uri=redirect_uri,
        label=os.environ.get("OIDC_LABEL", "").strip() or OidcSettings.label,
        username_claim=os.environ.get("OIDC_USERNAME_CLAIM", "").strip()
        or OidcSettings.username_claim,
    )


@dataclass(frozen=True)
class Transaction:
    """ログインを始めてから戻ってくるまでの間、ブラウザに預けておく値。"""

    # 戻ってきたのが、自分が始めたログインかを確かめる値
    state: str
    # ID トークンが、このログインのために発行されたものかを確かめる値
    nonce: str
    # 認可コードを横取りされても使えないようにする値（PKCE）
    code_verifier: str


def new_transaction() -> Transaction:
    return Transaction(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        code_verifier=secrets.token_urlsafe(48),
    )


def seal_transaction(tx: Transaction) -> str:
    """ブラウザに預けられるよう、期限と署名を付ける。"""
    payload = {
        "type": _TRANSACTION_TYPE,
        "state": tx.state,
        "nonce": tx.nonce,
        "code_verifier": tx.code_verifier,
        "exp": datetime.now(timezone.utc)
        + timedelta(minutes=TRANSACTION_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def open_transaction(sealed: str, state: str) -> Transaction:
    """預けた値を取り出す。改ざん、期限切れ、state の不一致は OidcRejectedError。"""
    try:
        payload = jwt.decode(sealed, SECRET_KEY, algorithms=[ALGORITHM])
    except PyJWTError as e:
        raise OidcRejectedError(f"預けた値が無効です: {e}") from e
    # アクセストークンなど、同じ鍵で署名した別のトークンを使わせない
    if payload.get("type") != _TRANSACTION_TYPE:
        raise OidcRejectedError("預けた値の種類が違います")
    if not secrets.compare_digest(payload["state"].encode(), state.encode()):
        raise OidcRejectedError("state が一致しません")
    return Transaction(
        state=payload["state"],
        nonce=payload["nonce"],
        code_verifier=payload["code_verifier"],
    )


class OidcProvider(Protocol):
    """SSO のサーバー。テストでは偽物に差し替える。"""

    # ログイン画面のボタンの文字
    @property
    def label(self) -> str: ...

    async def authorization_url(self, tx: Transaction) -> str:
        """ログインのためにブラウザを移動させる先の URL。"""
        ...

    async def fetch_username(self, code: str, tx: Transaction) -> str:
        """認可コードを引き換え、ログインした人のユーザー名を返す。

        コードが無効なら OidcRejectedError、確かめられなかったときは OidcUnavailableError。
        """
        ...


class HttpOidcProvider:
    def __init__(
        self,
        settings: OidcSettings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self._transport = transport

    @property
    def label(self) -> str:
        return self.settings.label

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport)

    async def _get_json(self, client: httpx.AsyncClient, url: str) -> dict[str, Any]:
        try:
            r = await client.get(url)
            r.raise_for_status()
            body = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise OidcUnavailableError(f"{url} を読めません: {e}") from e
        if not isinstance(body, dict):
            raise OidcUnavailableError(f"{url} の応答が想定と違います")
        return body

    async def _discover(self, client: httpx.AsyncClient) -> dict[str, Any]:
        base = self.settings.issuer.rstrip("/")
        meta = await self._get_json(client, f"{base}/.well-known/openid-configuration")
        keys = ("issuer", "authorization_endpoint", "token_endpoint", "jwks_uri")
        if any(not isinstance(meta.get(k), str) for k in keys):
            raise OidcUnavailableError("SSO のサーバーの設定情報に必要な項目がありません")
        # 別の発行元の設定を読まされていないか（末尾の / の有無だけは区別しない）
        if meta["issuer"].rstrip("/") != base:
            raise OidcUnavailableError(f"発行元が設定と違います: {meta['issuer']}")
        return meta

    async def authorization_url(self, tx: Transaction) -> str:
        async with self._client() as client:
            meta = await self._discover(client)
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(tx.code_verifier.encode()).digest()
        )
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self.settings.client_id,
                "redirect_uri": self.settings.redirect_uri,
                "scope": SCOPE,
                "state": tx.state,
                "nonce": tx.nonce,
                "code_challenge": challenge.rstrip(b"=").decode(),
                "code_challenge_method": "S256",
            }
        )
        endpoint = meta["authorization_endpoint"]
        return f"{endpoint}{'&' if '?' in endpoint else '?'}{query}"

    async def fetch_username(self, code: str, tx: Transaction) -> str:
        async with self._client() as client:
            meta = await self._discover(client)
            id_token = await self._exchange(client, meta["token_endpoint"], code, tx)
            jwks = await self._get_json(client, meta["jwks_uri"])
        claims = self._verify(id_token, jwks, meta["issuer"], tx)
        username = claims.get(self.settings.username_claim)
        if not isinstance(username, str) or not username.strip():
            raise OidcUnavailableError(
                f"ID トークンに {self.settings.username_claim} がありません"
            )
        return username.strip()

    async def _exchange(
        self, client: httpx.AsyncClient, endpoint: str, code: str, tx: Transaction
    ) -> str:
        s = self.settings
        try:
            r = await client.post(
                endpoint,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": s.redirect_uri,
                    "client_id": s.client_id,
                    "client_secret": s.client_secret,
                    "code_verifier": tx.code_verifier,
                },
            )
            body = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise OidcUnavailableError(f"認可コードを引き換えられません: {e}") from e
        if not isinstance(body, dict):
            raise OidcUnavailableError("認可コードの引き換えの応答が想定と違います")
        # invalid_grant はコードの期限切れや使い回し。それ以外（invalid_client など）は設定かサーバーの問題
        if body.get("error") == "invalid_grant":
            raise OidcRejectedError("認可コードが無効です")
        if r.status_code != 200 or not isinstance(body.get("id_token"), str):
            raise OidcUnavailableError(
                f"認可コードを引き換えられません: {r.status_code} {body.get('error')}"
            )
        return body["id_token"]

    def _verify(
        self, id_token: str, jwks: dict[str, Any], issuer: str, tx: Transaction
    ) -> dict[str, Any]:
        try:
            kid = jwt.get_unverified_header(id_token).get("kid")
            keys = jwt.PyJWKSet.from_dict(jwks).keys
            key = next((k for k in keys if k.key_id == kid), None)
            if key is None:
                raise OidcUnavailableError("ID トークンの署名に合う公開鍵がありません")
            claims = jwt.decode(
                id_token,
                key,
                algorithms=ID_TOKEN_ALGORITHMS,
                audience=self.settings.client_id,
                issuer=issuer,
                leeway=LEEWAY_SECONDS,
                options={"require": ["iss", "aud", "exp", "iat", "sub"]},
            )
        except PyJWTError as e:
            raise OidcUnavailableError(f"ID トークンを検証できません: {e}") from e
        if claims.get("nonce") != tx.nonce:
            raise OidcRejectedError("nonce が一致しません")
        return claims


def get_oidc_provider() -> OidcProvider | None:
    """FastAPI の依存関数。SSO が無効なら None。テストでは dependency_overrides で差し替える。"""
    settings = oidc_settings()
    return HttpOidcProvider(settings) if settings is not None else None
