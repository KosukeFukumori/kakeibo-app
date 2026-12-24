"""日本語テキストが文の途中で改行されていないことを検証する。

Markdown の段落内改行と Python docstring の改行は、表示時（GitHub・Swagger UI）に半角スペースへ変換される。
日本語では文の途中にその空白が現れると不自然に見えるため、「折り返し目的の改行を入れない（一文一行）」をリポジトリの規約としている。

文の区切り（。！？ の後）での改行は許可する。
一文ごとに行が分かれていれば差分が読みやすく、表示上の空白も文と文の間に留まるため。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# CJK 記号(U+3000-303F)・ひらがな・カタカナ・漢字・全角形(U+FF01-FF60)
_JA_RE = re.compile(r"[　-〿぀-ゟ゠-ヿ一-鿿！-｠々〆ー]")
_SENTENCE_END = "。！？"
# この直後に半角スペースが来るのが常に不自然な約物
_GLUE_PUNCT = "、，：；（「『【〔［｛〈《"
# 継続行ではなく別ブロックとして扱う書き出し
_BLOCK_PREFIX = ("-", "*", "+", ">", "|", "#", "```", '"""', "'''")

_EXCLUDED_DIRS = {"node_modules", ".venv", ".pytest_cache", "__pycache__", "dist"}


def _is_japanese(char: str) -> bool:
    return bool(char and _JA_RE.match(char))


def _breaks_mid_sentence(current: str, following: str) -> bool:
    """current の行末が「文の途中」で、次行へ続いてしまっているか"""
    cur, nxt = current.strip(), following.strip()
    if not cur or not nxt:
        return False
    if nxt.startswith(_BLOCK_PREFIX) or re.match(r"^\d+[.)]", nxt):
        return False
    if cur.startswith(("#", "|", ">", "```")):
        return False
    if cur[-1] in _SENTENCE_END:
        return False  # 文の区切りでの改行は許可
    if cur[-1] in _GLUE_PUNCT:
        return True
    return _is_japanese(cur[-1]) and _is_japanese(nxt[0])


def _scan(lines: list[str], line_ranges: list[tuple[int, int]] | None = None) -> list[int]:
    """違反行（1-origin）を返す。line_ranges 指定時はその範囲内のみ見る。"""
    violations: list[int] = []
    in_fence = False
    for i in range(len(lines) - 1):
        if lines[i].strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line_ranges is not None and not any(a <= i < b for a, b in line_ranges):
            continue
        if _breaks_mid_sentence(lines[i], lines[i + 1]):
            violations.append(i + 1)
    return violations


def _docstring_ranges(source: str) -> list[tuple[int, int]]:
    """docstring 本文が占める行範囲(0-origin)を返す"""
    ranges: list[tuple[int, int]] = []
    for node in ast.walk(ast.parse(source)):
        body = getattr(node, "body", None)
        if not (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module))
            and body
        ):
            continue
        first = body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
            and first.value.end_lineno is not None
        ):
            ranges.append((first.value.lineno - 1, first.value.end_lineno - 1))
    return ranges


def _collect(pattern: str, base: Path) -> list[Path]:
    return sorted(
        p for p in base.rglob(pattern)
        if not (_EXCLUDED_DIRS & set(p.parts))
    )


MARKDOWN_FILES = _collect("*.md", REPO_ROOT)
PYTHON_FILES = _collect("*.py", REPO_ROOT / "backend")


def _ids(paths: list[Path]) -> list[str]:
    return [str(p.relative_to(REPO_ROOT)) for p in paths]


class TestMarkdown:
    def test_files_were_discovered(self) -> None:
        """探索が壊れていないこと（0件だと以降が素通りしてしまう）"""
        assert len(MARKDOWN_FILES) >= 5

    @pytest.mark.parametrize("path", MARKDOWN_FILES, ids=_ids(MARKDOWN_FILES))
    def test_no_mid_sentence_line_breaks(self, path: Path) -> None:
        violations = _scan(path.read_text(encoding="utf-8").split("\n"))
        assert not violations, (
            f"{path.relative_to(REPO_ROOT)} の {violations} 行目が文の途中で改行されています。"
            "表示時に半角スペースが入るため、文の区切りまで1行にまとめてください。"
        )


class TestPythonDocstrings:
    def test_files_were_discovered(self) -> None:
        assert len(PYTHON_FILES) >= 20

    @pytest.mark.parametrize("path", PYTHON_FILES, ids=_ids(PYTHON_FILES))
    def test_no_mid_sentence_line_breaks(self, path: Path) -> None:
        source = path.read_text(encoding="utf-8")
        lines = source.split("\n")
        violations = _scan(lines, _docstring_ranges(source))
        assert not violations, (
            f"{path.relative_to(REPO_ROOT)} の docstring {violations} 行目が文の途中で改行されています。"
            "Swagger UI 等で半角スペースになるため、文の区切りまで1行にまとめてください。"
        )


class TestDetectorItself:
    """検出ロジックが機能していることを担保する（常に緑になる空振りテストを防ぐ）"""

    def test_flags_a_mid_sentence_break(self) -> None:
        assert _breaks_mid_sentence("これは途中で切れた", "文章です。")

    def test_flags_a_break_after_a_comma(self) -> None:
        assert _breaks_mid_sentence("設定を読み込み、", "Embedding を生成する。")

    def test_allows_a_break_after_a_full_stop(self) -> None:
        assert not _breaks_mid_sentence("ここで文が終わる。", "次の文が始まる。")

    def test_allows_a_break_before_a_list_item(self) -> None:
        assert not _breaks_mid_sentence("以下のとおり", "- 箇条書き")

    def test_ignores_ascii_only_text(self) -> None:
        assert not _breaks_mid_sentence("a plain english line", "continues here")
