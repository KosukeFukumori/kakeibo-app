"""OpenAI / Azure OpenAI / Vertex AI クライアントのファクトリ（共通ユーティリティ）"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Literal

from google import genai
from google.genai import types
from google.oauth2.service_account import Credentials as ServiceAccountCredentials
from openai import AsyncAzureOpenAI, AsyncOpenAI
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AppSettings

_VERTEX_AUTH_SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


def build_openai_client(
    api_key: str,
    base_url: str | None = None,
    api_version: str | None = None,
) -> AsyncOpenAI:
    """設定に応じて AsyncOpenAI または AsyncAzureOpenAI を返す。

    api_version と base_url が両方指定されている場合は Azure クライアントを使用する。
    それ以外は通常の OpenAI クライアントを使用する。
    """
    if api_version and base_url:
        return AsyncAzureOpenAI(
            api_key=api_key,
            azure_endpoint=base_url,
            api_version=api_version,
        )
    return AsyncOpenAI(api_key=api_key, base_url=base_url)


async def _get_setting(db: AsyncSession, key: str) -> str:
    result = await db.execute(select(AppSettings).where(AppSettings.key == key))
    row = result.scalar_one_or_none()
    return row.value if row else ""


# ---------------------------------------------------------------------------
# LLM 設定の解決（OpenAI / Vertex AI 共通）
# ---------------------------------------------------------------------------


@dataclass
class LlmConfig:
    """provider に応じた LLM 接続情報。

    - provider == "openai": api_key / base_url / api_version を使用（build_openai_client 用）。
    - provider == "vertex": project_id / location / credentials を使用（google-genai の Vertex AI ネイティブ呼び出し用）。
    """

    provider: Literal["openai", "vertex"]
    api_key: str = ""
    base_url: str | None = None
    api_version: str | None = None
    project_id: str | None = None
    location: str | None = None
    credentials: ServiceAccountCredentials | None = None


async def resolve_llm_config(db: AsyncSession) -> LlmConfig | None:
    """app_settings の llm_provider に応じて LlmConfig を返す。未設定の場合は None。"""
    provider = (await _get_setting(db, "llm_provider")) or "openai"

    if provider == "vertex":
        service_account_json = await _get_setting(db, "vertex_service_account_json")
        project_id = await _get_setting(db, "vertex_project_id")
        location = await _get_setting(db, "vertex_location")
        if not (service_account_json and project_id and location):
            return None
        info = json.loads(service_account_json)
        credentials = ServiceAccountCredentials.from_service_account_info(
            info, scopes=_VERTEX_AUTH_SCOPES
        )
        return LlmConfig(
            provider="vertex",
            project_id=project_id,
            location=location,
            credentials=credentials,
        )

    api_key = await _get_setting(db, "openai_api_key")
    if not api_key:
        return None
    base_url = await _get_setting(db, "openai_base_url") or None
    api_version = await _get_setting(db, "openai_api_version") or None
    return LlmConfig(provider="openai", api_key=api_key, base_url=base_url, api_version=api_version)


# ---------------------------------------------------------------------------
# Vertex AI ネイティブ呼び出し（google-genai SDK）
# ---------------------------------------------------------------------------


@dataclass
class TextPart:
    """テキスト入力パーツ"""

    text: str


@dataclass
class ImagePart:
    """画像入力パーツ"""

    data: bytes
    mime_type: str


@dataclass
class FilePart:
    """PDF等のファイル入力パーツ"""

    data: bytes
    mime_type: str
    filename: str = ""


InputPart = TextPart | ImagePart | FilePart


def _normalize_vertex_model(model: str) -> str:
    """'google/gemini-...' 形式で入力された場合に publisher プレフィックスを除去する"""
    if "/" in model:
        return model.rsplit("/", 1)[-1]
    return model


def _build_vertex_client(config: LlmConfig) -> genai.Client:
    return genai.Client(
        vertexai=True,
        project=config.project_id,
        location=config.location,
        credentials=config.credentials,
    )


def _to_genai_part(part: InputPart) -> types.Part:
    if isinstance(part, TextPart):
        return types.Part.from_text(text=part.text)
    if isinstance(part, ImagePart):
        return types.Part.from_bytes(data=part.data, mime_type=part.mime_type)
    return types.Part.from_bytes(data=part.data, mime_type=part.mime_type)


async def vertex_generate_structured(
    config: LlmConfig,
    *,
    model: str,
    parts: list[InputPart],
    schema: type[BaseModel],
    system_prompt: str | None = None,
) -> BaseModel | None:
    """Vertex AI ネイティブ generateContent で構造化出力を取得する"""
    client = _build_vertex_client(config)
    contents = types.Content(role="user", parts=[_to_genai_part(p) for p in parts])
    gen_config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        response_mime_type="application/json",
        response_schema=schema,
    )
    response = await client.aio.models.generate_content(
        model=_normalize_vertex_model(model),
        contents=contents,
        config=gen_config,
    )
    parsed = response.parsed
    if parsed is None:
        return None
    return parsed if isinstance(parsed, schema) else schema.model_validate(parsed)


async def vertex_stream_structured(
    config: LlmConfig,
    *,
    model: str,
    parts: list[InputPart],
    schema: type[BaseModel],
    system_prompt: str | None = None,
):
    """Vertex AI ネイティブ generateContentStream で構造化出力をストリーミング取得する

    ("delta", str) を逐次 yield し、最後に ("done", schema インスタンス) を yield する。
    """
    client = _build_vertex_client(config)
    contents = types.Content(role="user", parts=[_to_genai_part(p) for p in parts])
    gen_config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        response_mime_type="application/json",
        response_schema=schema,
    )
    buffer = ""
    async for chunk in await client.aio.models.generate_content_stream(
        model=_normalize_vertex_model(model),
        contents=contents,
        config=gen_config,
    ):
        text = chunk.text
        if text:
            buffer += text
            yield ("delta", text)

    parsed = schema.model_validate_json(buffer)
    yield ("done", parsed)


async def vertex_embed(
    config: LlmConfig,
    *,
    model: str,
    text: str,
    dimensions: int | None = None,
) -> list[float]:
    """Vertex AI ネイティブ embed_content でEmbeddingを取得する"""
    client = _build_vertex_client(config)
    embed_config = (
        types.EmbedContentConfig(output_dimensionality=dimensions) if dimensions else None
    )
    response = await client.aio.models.embed_content(
        model=_normalize_vertex_model(model),
        contents=text,
        config=embed_config,
    )
    if not response.embeddings:
        raise RuntimeError("Vertex AI から Embedding が返されませんでした")
    values = response.embeddings[0].values
    if values is None:
        raise RuntimeError("Vertex AI から Embedding が返されませんでした")
    return list(values)
