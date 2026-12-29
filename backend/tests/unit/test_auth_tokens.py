"""app.auth のトークン・パスワード周りの単体テスト（DB 非依存）"""

from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException

from app.auth import (ACCESS_TOKEN_EXPIRE_MINUTES, ALGORITHM, BCRYPT_MAX_BYTES,
                      SECRET_KEY, create_access_token, create_refresh_token,
                      decode_token, get_refresh_token_expire, hash_password,
                      hash_token, verify_password)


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


class TestBcryptLengthLimit:
    """72 バイトを超えるパスワードの扱い。

    bcrypt 5.0.0 から 72 バイト超の入力が ValueError になったため、app.auth が先頭 72 バイトへ切り詰めている。
    bcrypt 4.x の暗黙の切り詰めと同じ結果になり、既存ユーザーのハッシュを壊さないことを確かめる。
    """

    def test_hashes_password_longer_than_72_bytes(self) -> None:
        """72 バイトを超えても例外にならずハッシュ化・検証できる"""
        password = "a" * 100
        assert verify_password(password, hash_password(password)) is True

    def test_hashes_multibyte_password_longer_than_72_bytes(self) -> None:
        """マルチバイト文字の途中で切れる長さでも例外にならない（"パ" は UTF-8 で 3 バイト）"""
        password = "a" + "パ" * 30
        assert len(password.encode("utf-8")) > BCRYPT_MAX_BYTES
        assert verify_password(password, hash_password(password)) is True

    def test_truncates_to_72_bytes(self) -> None:
        """72 バイト目以降の違いは無視される（bcrypt アルゴリズム本来の挙動）"""
        hashed = hash_password("a" * 72 + "xxx")
        assert verify_password("a" * 72, hashed) is True
        assert verify_password("a" * 72 + "yyy", hashed) is True

    def test_still_rejects_wrong_password_within_72_bytes(self) -> None:
        """切り詰めても 72 バイト以内の違いは検出する"""
        assert verify_password("b" + "a" * 99, hash_password("a" * 100)) is False

    def test_verifies_hash_created_by_bcrypt4_truncation(self) -> None:
        """bcrypt 4.x が暗黙に切り詰めて作ったハッシュをそのまま検証できる。

        bcrypt 4.3.0 + passlib 1.9.6 で "パスワード" * 10（150 バイト）から生成したハッシュ。
        """
        legacy_hash = "$2b$12$nOpZQ3n2.MU059e58T0JTerA7Ea2hC43iPSVDLmx4ajCyv0Lk5JYK"
        assert verify_password("パスワード" * 10, legacy_hash) is True
        assert verify_password("ちがうパスワード", legacy_hash) is False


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
