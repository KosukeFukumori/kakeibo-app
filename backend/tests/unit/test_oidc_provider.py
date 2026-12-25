"""SSO（OpenID Connect）のサーバーとのやり取りのテスト

SSO のサーバーには接続せず、httpx の MockTransport で応答を作る。
ID トークンは、テスト用に作った RSA 鍵で実際に署名する。
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from app.auth import create_access_token
from app.services import oidc_provider as oidc
from app.services.oidc_provider import (
    HttpOidcProvider,
    OidcConfigError,
    OidcRejectedError,
    OidcSettings,
    OidcUnavailableError,
    new_transaction,
    oidc_settings,
    open_transaction,
    seal_transaction,
)

ISSUER = "https://sso.example/application/o/kakeibo/"
SETTINGS = OidcSettings(
    issuer=ISSUER,
    client_id="kakeibo",
    client_secret="client-secret-for-test-0123456789abcdef",
    redirect_uri="http://192.0.2.1:8088/login/sso",
)
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ENV_NAMES = (
    "OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET",
    "OIDC_REDIRECT_URI", "OIDC_LABEL", "OIDC_USERNAME_CLAIM",
)


class FakeServer:
    """SSO のサーバーの代わり。応答は属性を書き換えて変える。"""

    def __init__(self) -> None:
        self.metadata: dict[str, Any] = {
            "issuer": ISSUER,
            "authorization_endpoint": "https://sso.example/authorize/",
            "token_endpoint": "https://sso.example/token/",
            "jwks_uri": "https://sso.example/jwks/",
        }
        jwk = json.loads(RSAAlgorithm.to_jwk(KEY.public_key()))
        self.jwks: dict[str, Any] = {"keys": [{**jwk, "kid": "k1", "alg": "RS256", "use": "sig"}]}
        self.token_status = 200
        self.token_body: dict[str, Any] = {}
        self.token_form: dict[str, list[str]] = {}
        self.down = False

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        path = request.url.path
        if path.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, json=self.metadata)
        if path == "/jwks/":
            return httpx.Response(200, json=self.jwks)
        if path == "/token/":
            self.token_form = parse_qs(request.content.decode())
            return httpx.Response(self.token_status, json=self.token_body)
        return httpx.Response(404)

    def issue(
        self, nonce: str, key: Any = KEY, alg: str = "RS256", kid: str = "k1", **claims: Any
    ) -> None:
        now = int(time.time())
        payload = {
            "iss": ISSUER, "aud": "kakeibo", "sub": "hana", "iat": now,
            "exp": now + 300, "nonce": nonce, "preferred_username": "hana", **claims,
        }
        payload = {k: v for k, v in payload.items() if v is not None}
        self.token_body = {"id_token": jwt.encode(payload, key, algorithm=alg, headers={"kid": kid})}


@pytest.fixture
def server() -> FakeServer:
    return FakeServer()


@pytest.fixture
def provider(server: FakeServer) -> HttpOidcProvider:
    return HttpOidcProvider(SETTINGS, httpx.MockTransport(server.handle))


class TestSettings:
    @pytest.fixture(autouse=True)
    def _clear_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in ENV_NAMES:
            monkeypatch.delenv(name, raising=False)

    def _set(self, monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
        base = {
            "OIDC_ISSUER": ISSUER, "OIDC_CLIENT_ID": "kakeibo",
            "OIDC_CLIENT_SECRET": "s", "OIDC_REDIRECT_URI": SETTINGS.redirect_uri,
        }
        for k, v in {**base, **values}.items():
            monkeypatch.setenv(k, v)

    def test_disabled_without_issuer(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert oidc_settings() is None
        # docker-compose.yml は、未設定の項目を空文字で渡す
        monkeypatch.setenv("OIDC_ISSUER", "")
        assert oidc_settings() is None
        assert oidc.get_oidc_provider() is None

    def test_reads_values_and_defaults(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._set(monkeypatch, OIDC_LABEL="", OIDC_USERNAME_CLAIM="")
        s = oidc_settings()
        assert s is not None
        assert (s.label, s.username_claim) == ("SSO でログイン", "preferred_username")
        self._set(monkeypatch, OIDC_LABEL="我が家の SSO", OIDC_USERNAME_CLAIM="sub")
        s = oidc_settings()
        assert s is not None
        assert (s.label, s.username_claim) == ("我が家の SSO", "sub")

    def test_missing_values_are_an_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._set(monkeypatch, OIDC_CLIENT_SECRET="")
        with pytest.raises(OidcConfigError, match="OIDC_CLIENT_SECRET"):
            oidc_settings()

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("OIDC_ISSUER", "http://sso.example/"),
            ("OIDC_REDIRECT_URI", "http://192.0.2.1:8088"),
            ("OIDC_REDIRECT_URI", "http://192.0.2.1:8088/login"),
        ],
    )
    def test_wrong_urls_are_an_error(
        self, monkeypatch: pytest.MonkeyPatch, name: str, value: str
    ) -> None:
        self._set(monkeypatch, **{name: value})
        with pytest.raises(OidcConfigError, match=name):
            oidc_settings()


class TestTransaction:
    def test_round_trip(self) -> None:
        tx = new_transaction()
        assert open_transaction(seal_transaction(tx), tx.state) == tx

    def test_values_are_different_every_time(self) -> None:
        a, b = new_transaction(), new_transaction()
        assert len({a.state, a.nonce, a.code_verifier, b.state, b.nonce, b.code_verifier}) == 6

    def test_other_state_is_rejected(self) -> None:
        sealed = seal_transaction(new_transaction())
        for state in ("", "other", new_transaction().state):
            with pytest.raises(OidcRejectedError):
                open_transaction(sealed, state)

    def test_expired_is_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(oidc, "TRANSACTION_EXPIRE_MINUTES", -1)
        tx = new_transaction()
        with pytest.raises(OidcRejectedError):
            open_transaction(seal_transaction(tx), tx.state)

    def test_tampered_or_other_tokens_are_rejected(self) -> None:
        tx = new_transaction()
        forged = jwt.encode(
            {"type": "oidc_transaction", "state": tx.state, "nonce": "n", "code_verifier": "v"},
            "attacker-key-0123456789-0123456789", algorithm="HS256",
        )
        # 同じ鍵で署名したアクセストークンも、預けた値としては使えない
        for sealed in (forged, create_access_token("u1"), "broken"):
            with pytest.raises(OidcRejectedError):
                open_transaction(sealed, tx.state)


class TestAuthorizationUrl:
    async def test_contains_required_parameters(self, provider: HttpOidcProvider) -> None:
        tx = new_transaction()
        url = urlsplit(await provider.authorization_url(tx))
        assert f"{url.scheme}://{url.netloc}{url.path}" == "https://sso.example/authorize/"
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        digest = hashlib.sha256(tx.code_verifier.encode()).digest()
        assert q == {
            "response_type": "code",
            "client_id": "kakeibo",
            "redirect_uri": SETTINGS.redirect_uri,
            "scope": "openid profile",
            "state": tx.state,
            "nonce": tx.nonce,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
        # PKCE の元の値と秘密の値は、URL に出さない
        assert tx.code_verifier not in url.query
        assert SETTINGS.client_secret not in url.query

    async def test_unusable_server_is_unavailable(
        self, provider: HttpOidcProvider, server: FakeServer
    ) -> None:
        server.metadata["issuer"] = "https://evil.example/"
        with pytest.raises(OidcUnavailableError, match="発行元"):
            await provider.authorization_url(new_transaction())
        server.metadata = {"issuer": ISSUER}
        with pytest.raises(OidcUnavailableError):
            await provider.authorization_url(new_transaction())
        server.down = True
        with pytest.raises(OidcUnavailableError):
            await provider.authorization_url(new_transaction())


class TestFetchUsername:
    async def test_returns_username(self, provider: HttpOidcProvider, server: FakeServer) -> None:
        tx = new_transaction()
        server.issue(tx.nonce)
        assert await provider.fetch_username("the-code", tx) == "hana"
        assert {k: v[0] for k, v in server.token_form.items()} == {
            "grant_type": "authorization_code",
            "code": "the-code",
            "redirect_uri": SETTINGS.redirect_uri,
            "client_id": "kakeibo",
            "client_secret": SETTINGS.client_secret,
            "code_verifier": tx.code_verifier,
        }

    async def test_username_claim_can_be_changed(self, server: FakeServer) -> None:
        settings = OidcSettings(**{**vars(SETTINGS), "username_claim": "sub"})
        provider = HttpOidcProvider(settings, httpx.MockTransport(server.handle))
        tx = new_transaction()
        server.issue(tx.nonce, sub="taro")
        assert await provider.fetch_username("c", tx) == "taro"

    @pytest.mark.parametrize(
        "claims",
        [
            {"iss": "https://evil.example/"},
            {"aud": "other-app"},
            {"exp": int(time.time()) - 3600},
            {"exp": None},
            {"sub": None},
            {"preferred_username": None},
            {"preferred_username": " "},
            {"preferred_username": ["hana"]},
        ],
    )
    async def test_wrong_claims_are_not_accepted(
        self, provider: HttpOidcProvider, server: FakeServer, claims: dict[str, Any]
    ) -> None:
        tx = new_transaction()
        server.issue(tx.nonce, **claims)
        with pytest.raises(OidcUnavailableError):
            await provider.fetch_username("c", tx)

    async def test_wrong_signatures_are_not_accepted(
        self, provider: HttpOidcProvider, server: FakeServer
    ) -> None:
        tx = new_transaction()
        server.issue(tx.nonce, key=OTHER_KEY)
        with pytest.raises(OidcUnavailableError):
            await provider.fetch_username("c", tx)
        server.issue(tx.nonce, kid="unknown")
        with pytest.raises(OidcUnavailableError):
            await provider.fetch_username("c", tx)
        # 共通鍵（クライアントシークレット）での署名と、署名なしは受け付けない
        server.issue(tx.nonce, key=SETTINGS.client_secret, alg="HS256")
        with pytest.raises(OidcUnavailableError):
            await provider.fetch_username("c", tx)
        server.issue(tx.nonce, key=None, alg="none")
        with pytest.raises(OidcUnavailableError):
            await provider.fetch_username("c", tx)

    async def test_token_for_another_login_is_rejected(
        self, provider: HttpOidcProvider, server: FakeServer
    ) -> None:
        for nonce in ("other", None):
            server.issue(nonce)  # type: ignore[arg-type]
            with pytest.raises(OidcRejectedError):
                await provider.fetch_username("c", new_transaction())

    async def test_used_code_is_rejected_but_config_errors_are_not(
        self, provider: HttpOidcProvider, server: FakeServer
    ) -> None:
        server.token_status = 400
        server.token_body = {"error": "invalid_grant"}
        with pytest.raises(OidcRejectedError):
            await provider.fetch_username("c", new_transaction())
        # シークレットの間違いは、利用者のやり直しでは直らない
        server.token_body = {"error": "invalid_client"}
        with pytest.raises(OidcUnavailableError, match="invalid_client"):
            await provider.fetch_username("c", new_transaction())
