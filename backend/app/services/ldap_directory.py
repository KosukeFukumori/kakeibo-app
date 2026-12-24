"""ログインのパスワードを、このアプリの外（NAS の LDAP サーバー）で確かめる。

一覧と名前の検索には、環境変数の検索用アカウント（LDAP_BIND_DN）で bind する。
パスワードの照合は、見つけた DN でそのユーザー本人として bind できるかどうかで行う。
管理者かどうかと使える口座は、これまでどおりこのアプリの DB で決める。
ldap3 は同期のライブラリなので、async のエンドポイントからは asyncio.to_thread で呼ぶこと。
"""

import os
import ssl
from dataclasses import dataclass
from typing import Protocol

from ldap3 import SUBTREE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

TIMEOUT_SECONDS = 5
# 一覧で取り出す上限。家庭や小さな事務所の NAS なら十分
LIST_LIMIT = 1000
# kakeibo のユーザー名の長さの制約（models.User.username / schemas.UserCreate と揃える）
USERNAME_MIN_LENGTH = 1
USERNAME_MAX_LENGTH = 50
_USER_FILTER = "(objectClass=posixAccount)"
UNREACHABLE = "LDAP サーバーにつながりません"


class LdapConfigError(RuntimeError):
    """LDAP の環境変数の設定が足りない、または値が正しくない。"""


class DirectoryError(Exception):
    """LDAP サーバーにつながらない、または応答が想定と違う。パスワードの正誤は分からない。"""


@dataclass(frozen=True)
class LdapSettings:
    """環境変数から読む LDAP サーバーの接続先。"""

    # ldap://ホスト または ldaps://ホスト（ポートを省くと 389 / 636）
    url: str
    # 一覧と名前の検索に使うアカウント
    bind_dn: str
    bind_password: str
    # ユーザーが並ぶ場所（例: ou=people,dc=...）
    user_base_dn: str
    # ユーザー名が入る属性
    user_attr: str = "uid"
    # サーバー証明書を検証する。IP でつなぐときや中間証明書が無いときは False にする
    tls_verify: bool = True


def ldap_settings() -> LdapSettings | None:
    """LDAP の接続先を環境変数から読む。LDAP_URL が空なら None（LDAP を使わない）。"""
    url = os.environ.get("LDAP_URL", "").strip()
    if not url:
        return None
    required = ("LDAP_BIND_DN", "LDAP_BIND_PASSWORD", "LDAP_USER_BASE_DN")
    if missing := [k for k in required if not os.environ.get(k)]:
        raise LdapConfigError(
            f"LDAP_URL を設定したときは、{', '.join(missing)} も設定してください。"
        )
    verify = os.environ.get("LDAP_TLS_VERIFY", "").strip().lower() or "true"
    if verify not in ("true", "false"):
        raise LdapConfigError("LDAP_TLS_VERIFY は true か false にしてください。")
    return LdapSettings(
        url=url,
        bind_dn=os.environ["LDAP_BIND_DN"],
        bind_password=os.environ["LDAP_BIND_PASSWORD"],
        user_base_dn=os.environ["LDAP_USER_BASE_DN"],
        user_attr=os.environ.get("LDAP_USER_ATTR", "").strip() or "uid",
        tls_verify=verify == "true",
    )


@dataclass(frozen=True)
class DirectoryUser:
    """LDAP サーバーにいるユーザー。"""

    # このアプリでのユーザー名（小文字）
    name: str
    display_name: str


class Directory(Protocol):
    """パスワードを確かめる先。テストでは偽物に差し替える。"""

    # 画面に出す接続先
    @property
    def server_label(self) -> str: ...

    def list_users(self) -> list[DirectoryUser]:
        """アプリのユーザー名として使える名前のユーザーだけを、名前順に返す。"""
        ...

    def check_password(self, name: str, password: str) -> bool:
        """パスワードが合っていれば True。確かめられなかったときは DirectoryError。"""
        ...


class LdapDirectory:
    def __init__(self, settings: LdapSettings) -> None:
        self.settings = settings

    @property
    def server_label(self) -> str:
        return self.settings.url

    def _connect(self, user: str, password: str) -> Connection:
        s = self.settings
        tls = Tls(validate=ssl.CERT_REQUIRED if s.tls_verify else ssl.CERT_NONE)
        server = Server(s.url, tls=tls, connect_timeout=TIMEOUT_SECONDS)
        return Connection(
            server,
            user=user,
            password=password,
            receive_timeout=TIMEOUT_SECONDS,
            raise_exceptions=False,
        )

    def _search_conn(self) -> Connection:
        """検索用のアカウントで bind した接続。呼び出し側で unbind する。"""
        s = self.settings
        conn = self._connect(s.bind_dn, s.bind_password)
        try:
            ok = conn.bind()
        except (LDAPException, OSError) as e:
            raise DirectoryError(f"{UNREACHABLE}: {e}") from e
        if not ok:
            raise DirectoryError(
                "LDAP サーバーに検索用のアカウントでログインできません: "
                f"{conn.result['description']}"
            )
        return conn

    def _search(
        self, conn: Connection, search_filter: str, limit: int
    ) -> list[tuple[str, dict[str, list[str]]]]:
        s = self.settings
        try:
            conn.search(
                s.user_base_dn,
                search_filter,
                SUBTREE,
                attributes=[s.user_attr, "displayName", "cn"],
                size_limit=limit,
            )
        except (LDAPException, OSError) as e:
            raise DirectoryError(f"{UNREACHABLE}: {e}") from e
        # 0 success, 4 sizeLimitExceeded（取れた分は使う）, 32 noSuchObject（ベース DN が無い）
        code = conn.result["result"]
        if code == 32:
            raise DirectoryError(f"LDAP サーバーに {s.user_base_dn} がありません")
        if code not in (0, 4):
            raise DirectoryError(
                f"LDAP サーバーで検索できません: {conn.result['description']}"
            )
        return [
            (r["dn"], r["attributes"])
            for r in conn.response or []
            if r.get("type") == "searchResEntry"
        ]

    @staticmethod
    def _first(attrs: dict[str, list[str]], key: str) -> str:
        value = attrs.get(key)
        if isinstance(value, list):
            return str(value[0]) if value else ""
        return str(value) if value else ""

    def list_users(self) -> list[DirectoryUser]:
        conn = self._search_conn()
        try:
            entries = self._search(conn, _USER_FILTER, LIST_LIMIT)
        finally:
            _unbind(conn)
        users: dict[str, DirectoryUser] = {}
        for _, attrs in entries:
            name = self._first(attrs, self.settings.user_attr).strip().lower()
            # アプリのユーザー名に使えない名前は、許可しても登録できないので出さない
            if not USERNAME_MIN_LENGTH <= len(name) <= USERNAME_MAX_LENGTH:
                continue
            display = self._first(attrs, "displayName") or self._first(attrs, "cn")
            users[name] = DirectoryUser(name=name, display_name=display)
        return sorted(users.values(), key=lambda u: u.name)

    def check_password(self, name: str, password: str) -> bool:
        # 空のパスワードの bind は「匿名」として成功してしまうので、問い合わせる前に弾く
        if not name or not password:
            return False
        conn = self._search_conn()
        try:
            # 名前に * や ( が入っていても、ほかのユーザーに当たらないようにエスケープする
            search_filter = (
                f"(&{_USER_FILTER}"
                f"({self.settings.user_attr}={escape_filter_chars(name)}))"
            )
            entries = self._search(conn, search_filter, 2)
        finally:
            _unbind(conn)
        # 見つからない、または同じ名前が2人いるときは照合しない
        if len(entries) != 1:
            return False
        user_conn = self._connect(entries[0][0], password)
        try:
            ok = user_conn.bind()
        except (LDAPException, OSError) as e:
            raise DirectoryError(f"{UNREACHABLE}: {e}") from e
        finally:
            _unbind(user_conn)
        if ok:
            return True
        # 49 invalidCredentials: パスワード違い。それ以外はサーバー側の問題として扱う
        if user_conn.result["result"] == 49:
            return False
        raise DirectoryError(
            f"LDAP サーバーがログインを受け付けません: {user_conn.result['description']}"
        )


def _unbind(conn: Connection) -> None:
    try:
        conn.unbind()
    except (LDAPException, OSError):
        pass


def get_directory() -> Directory | None:
    """FastAPI の依存関数。LDAP が無効なら None。テストでは dependency_overrides で差し替える。"""
    settings = ldap_settings()
    return LdapDirectory(settings) if settings is not None else None
