"""app.auth のトークン・パスワード周りの単体テスト（DB 非依存）"""

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException

from app.auth import (ACCESS_TOKEN_EXPIRE_MINUTES, ALGORITHM, SECRET_KEY,
                      create_access_token, create_refresh_token, decode_token,
                      get_refresh_token_expire, hash_password, hash_token,
                      verify_password)


class TestPasswordHashing:
    def test_verifies_correct_password(self) -> None:
        assert verify_password("s3cret-pw", hash_password("s3cret-pw")) is True

    def test_rejects_wrong_password(self) -> None:
        assert verify_password("wrong", hash_password("s3cret-pw")) is False

    def test_hash_is_not_plaintext(self) -> None:
        assert hash_password("s3cret-pw") != "s3cret-pw"

    def test_hash_is_salted(self) -> None:
        """同じパスワードでも毎回異なるハッシュになる（レインボーテーブル耐性）"""
        assert hash_password("s3cret-pw") != hash_password("s3cret-pw")


class TestHashToken:
    def test_is_deterministic(self) -> None:
        assert hash_token("kk_abc") == hash_token("kk_abc")

    def test_differs_per_token(self) -> None:
        assert hash_token("kk_abc") != hash_token("kk_abd")

    def test_returns_sha256_hex(self) -> None:
        digest = hash_token("kk_abc")
        assert len(digest) == 64
        assert set(digest) <= set("0123456789abcdef")

    def test_matches_api_key_router_hashing(self) -> None:
        """APIキー発行側とキー検証側が同じハッシュ関数を使っていることを担保する"""
        import hashlib

        raw = "kk_" + "a" * 64
        assert hash_token(raw) == hashlib.sha256(raw.encode()).hexdigest()


class TestAccessToken:
    def test_round_trips_user_id(self) -> None:
        assert decode_token(create_access_token("user-1"))["sub"] == "user-1"

    def test_is_typed_as_access(self) -> None:
        assert decode_token(create_access_token("user-1"))["type"] == "access"

    def test_expires_in_configured_window(self) -> None:
        payload = decode_token(create_access_token("user-1"))
        expires_at = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
        expected = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        assert abs((expires_at - expected).total_seconds()) < 60


class TestRefreshToken:
    def test_is_typed_as_refresh(self) -> None:
        assert decode_token(create_refresh_token("user-1"))["type"] == "refresh"

    def test_is_distinguishable_from_access_token(self) -> None:
        assert create_refresh_token("user-1") != create_access_token("user-1")

    def test_expiry_matches_helper(self) -> None:
        payload = decode_token(create_refresh_token("user-1"))
        expires_at = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
        assert abs((expires_at - get_refresh_token_expire()).total_seconds()) < 60


class TestDecodeToken:
    def test_rejects_garbage(self) -> None:
        with pytest.raises(HTTPException) as exc:
            decode_token("not-a-jwt")
        assert exc.value.status_code == 401

    def test_rejects_token_signed_with_other_key(self) -> None:
        forged = jwt.encode(
            {"sub": "attacker", "type": "access",
             "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            "an-unrelated-signing-key-of-sufficient-length",
            algorithm=ALGORITHM,
        )
        with pytest.raises(HTTPException) as exc:
            decode_token(forged)
        assert exc.value.status_code == 401

    def test_rejects_expired_token(self) -> None:
        expired = jwt.encode(
            {"sub": "user-1", "type": "access",
             "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
            SECRET_KEY,
            algorithm=ALGORITHM,
        )
        with pytest.raises(HTTPException) as exc:
            decode_token(expired)
        assert exc.value.status_code == 401

    def test_rejects_unsigned_token(self) -> None:
        """alg=none による署名回避を受け付けないことを担保する"""
        unsigned = jwt.encode(
            {"sub": "attacker", "type": "access",
             "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            key="",
            algorithm="none",
        )
        with pytest.raises(HTTPException):
            decode_token(unsigned)
