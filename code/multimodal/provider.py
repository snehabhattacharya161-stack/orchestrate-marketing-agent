"""Provider-independent multimodal analyzer interface and Gemini implementation."""

from __future__ import annotations

import base64
import json
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Sequence

import httpx
from pydantic import ValidationError

from agent.exceptions import AgentError, MalformedResponseError
from agent.llm_client import GeminiClient, LLMConfig
from agent.schemas import TokenUsage

from .schemas import CarouselAnalysis, ImageAnalysis, MediaAsset, VideoAnalysis


IMAGE_PROMPT_VERSION = "img_v1.0"
CAROUSEL_PROMPT_VERSION = "carousel_v1.0"
VIDEO_PROMPT_VERSION = "vid_v1.0"

_MAX_INLINE_BYTES = 20 * 1024 * 1024
_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL)


class UnsupportedMediaError(AgentError):
    """Raised when media format or size cannot be analyzed by the provider."""


def _strip_fences(text: str) -> str:
    stripped = text.strip()
    m = _FENCE_RE.match(stripped)
    return m.group(1).strip() if m else stripped


def _mime_for_path(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".jpg", ".jpeg"):
        return "image/jpeg"
    if ext == ".png":
        return "image/png"
    if ext == ".webp":
        return "image/webp"
    if ext == ".mp4":
        return "video/mp4"
    raise UnsupportedMediaError(f"Unsupported media extension: {ext}")


class BaseMultimodalProvider(ABC):
    """Abstract provider interface for image, carousel, and video analysis."""

    provider_name: str
    model_name: str
    model_version: str

    @abstractmethod
    def analyze_image(
        self,
        asset: MediaAsset,
        full_path: Path,
        prompt_version: str = IMAGE_PROMPT_VERSION,
    ) -> tuple[ImageAnalysis, TokenUsage]:
        """Analyze one image asset and return (ImageAnalysis, TokenUsage)."""

    @abstractmethod
    def analyze_carousel(
        self,
        ad_id: str,
        assets: Sequence[MediaAsset],
        full_paths: Sequence[Path],
        prompt_version: str = CAROUSEL_PROMPT_VERSION,
    ) -> tuple[CarouselAnalysis, TokenUsage]:
        """Analyze ordered carousel frames and return (CarouselAnalysis, TokenUsage)."""

    @abstractmethod
    def analyze_video(
        self,
        asset: MediaAsset,
        full_path: Path,
        prompt_version: str = VIDEO_PROMPT_VERSION,
    ) -> tuple[VideoAnalysis, TokenUsage]:
        """Analyze one video asset and return (VideoAnalysis, TokenUsage)."""


class GeminiMultimodalProvider(BaseMultimodalProvider):
    """Gemini REST multimodal implementation reusing GeminiClient retries/auth/tokens."""

    def __init__(
        self,
        config: LLMConfig | None = None,
        transport: httpx.BaseTransport | None = None,
        model_version: str = "2025-05",
    ) -> None:
        self.client = GeminiClient(config=config, transport=transport)
        self.provider_name = self.client.provider_name
        self.model_name = self.client.model_name
        self.model_version = model_version

    def _encode_inline_part(self, file_path: Path) -> dict[str, Any]:
        if not file_path.is_file():
            raise UnsupportedMediaError(f"Missing media file: {file_path}")
        size = file_path.stat().st_size
        if size > _MAX_INLINE_BYTES:
            raise UnsupportedMediaError(
                f"Media file {file_path.name} ({size} bytes) exceeds 20 MB inline limit."
            )
        mime = _mime_for_path(file_path)
        b64 = base64.b64encode(file_path.read_bytes()).decode("ascii")
        return {"inlineData": {"mimeType": mime, "data": b64}}

    def analyze_image(
        self,
        asset: MediaAsset,
        full_path: Path,
        prompt_version: str = IMAGE_PROMPT_VERSION,
    ) -> tuple[ImageAnalysis, TokenUsage]:
        schema = json.dumps(ImageAnalysis.model_json_schema(), indent=2)
        prompt = (
            "Analyze this ad image and return ONLY valid JSON matching ImageAnalysis.\n"
            "Rules:\n"
            "- Only transcribe text in visible_text_ocr that is clearly visible; NEVER invent text.\n"
            "- Separate direct visual observations from inferred_interpretations.\n"
            "- List anything uncertain or unobservable in unobservable_or_unknown.\n"
            f"- Set source_asset_path='{asset.file_path}', source_checksum_sha256='{asset.checksum_sha256}', "
            f"frame_index={asset.carousel_position if asset.carousel_position is not None else 'null'}, "
            f"provider='{self.provider_name}', model='{self.model_name}', "
            f"model_version='{self.model_version}', prompt_version='{prompt_version}'.\n"
            f"Schema:\n{schema}"
        )
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        self._encode_inline_part(full_path),
                        {"text": prompt},
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        }
        resp = self.client.generate_raw(payload)
        if not resp.text:
            raise MalformedResponseError("Empty response from Gemini image analysis.")
        try:
            analysis = ImageAnalysis.model_validate_json(_strip_fences(resp.text))
        except ValidationError as exc:
            raise MalformedResponseError(f"Invalid ImageAnalysis JSON: {exc}") from exc
        if analysis.source_checksum_sha256 != asset.checksum_sha256:
            raise MalformedResponseError(
                "ImageAnalysis checksum does not match deterministic asset checksum."
            )
        return analysis, resp.usage

    def analyze_carousel(
        self,
        ad_id: str,
        assets: Sequence[MediaAsset],
        full_paths: Sequence[Path],
        prompt_version: str = CAROUSEL_PROMPT_VERSION,
    ) -> tuple[CarouselAnalysis, TokenUsage]:
        schema = json.dumps(CarouselAnalysis.model_json_schema(), indent=2)
        frame_meta = [
            {
                "frame_index": a.carousel_position,
                "source_asset_path": a.file_path,
                "source_checksum_sha256": a.checksum_sha256,
            }
            for a in assets
        ]
        prompt = (
            "Analyze this ordered ad carousel (do NOT flatten frames) and return ONLY valid JSON matching CarouselAnalysis.\n"
            "Rules:\n"
            "- Preserve exact frame order (frame_index 1..N) matching the metadata below.\n"
            "- Only report visible OCR text actually seen in each frame; NEVER invent text.\n"
            "- Record repeated_frame_pairs (1-based indices) and materially_different_frames.\n"
            f"- Set ad_id='{ad_id}', frame_count={len(assets)}, provider='{self.provider_name}', "
            f"model='{self.model_name}', model_version='{self.model_version}', prompt_version='{prompt_version}'.\n"
            f"Frames metadata:\n{json.dumps(frame_meta, indent=2)}\n"
            f"Schema:\n{schema}"
        )
        parts: list[dict[str, Any]] = [self._encode_inline_part(fp) for fp in full_paths]
        parts.append({"text": prompt})
        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        }
        resp = self.client.generate_raw(payload)
        if not resp.text:
            raise MalformedResponseError("Empty response from Gemini carousel analysis.")
        try:
            analysis = CarouselAnalysis.model_validate_json(_strip_fences(resp.text))
        except ValidationError as exc:
            raise MalformedResponseError(f"Invalid CarouselAnalysis JSON: {exc}") from exc
        if analysis.ad_id != ad_id or analysis.frame_count != len(assets):
            raise MalformedResponseError("CarouselAnalysis ad_id/frame_count mismatch.")
        return analysis, resp.usage

    def analyze_video(
        self,
        asset: MediaAsset,
        full_path: Path,
        prompt_version: str = VIDEO_PROMPT_VERSION,
    ) -> tuple[VideoAnalysis, TokenUsage]:
        if asset.duration_ms is None:
            raise UnsupportedMediaError("Video asset lacks deterministic duration_ms.")
        schema = json.dumps(VideoAnalysis.model_json_schema(), indent=2)
        prompt = (
            "Analyze this ad video and return ONLY valid JSON matching VideoAnalysis.\n"
            "Rules:\n"
            f"- Container duration is {asset.duration_ms} ms; ALL start_ms/end_ms and scene_transitions_ms MUST lie in [0, {asset.duration_ms}].\n"
            "- NEVER invent timestamps, OCR text, or speech. If audio cannot be reliably heard, set audio_transcript_status='unavailable_uninspectable' and audio_transcript_segments=[].\n"
            "- Keep direct visual observations separate from inferred_interpretations.\n"
            f"- Set source_asset_path='{asset.file_path}', source_checksum_sha256='{asset.checksum_sha256}', "
            f"duration_ms={asset.duration_ms}, provider='{self.provider_name}', model='{self.model_name}', "
            f"model_version='{self.model_version}', prompt_version='{prompt_version}'.\n"
            f"Schema:\n{schema}"
        )
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        self._encode_inline_part(full_path),
                        {"text": prompt},
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        }
        resp = self.client.generate_raw(payload)
        if not resp.text:
            raise MalformedResponseError("Empty response from Gemini video analysis.")
        try:
            analysis = VideoAnalysis.model_validate_json(_strip_fences(resp.text))
        except ValidationError as exc:
            raise MalformedResponseError(f"Invalid VideoAnalysis JSON: {exc}") from exc
        if analysis.duration_ms != asset.duration_ms:
            raise MalformedResponseError(
                f"Provider returned duration_ms={analysis.duration_ms} != container duration_ms={asset.duration_ms}."
            )
        return analysis, resp.usage
