"""Deterministic media asset inventory, validation, and ad-to-asset mapping."""

from __future__ import annotations

import hashlib
import struct
from collections import defaultdict
from pathlib import Path
from typing import BinaryIO

from PIL import Image, UnidentifiedImageError

from data_engine.ads_deliveries import get_ads_for_campaign
from data_engine.config import DatasetPaths
from data_engine.db import fetch_all
from data_engine.models import AdCreative

from .schemas import MediaAsset


_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
_VIDEO_EXTS = {".mp4", ".mov", ".m4v"}


def compute_file_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest for a file without loading it all at once."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def _iter_bmff_boxes(
    handle: BinaryIO,
    start: int,
    end: int,
) -> list[tuple[bytes, int, int]]:
    """Return immediate ISO BMFF child boxes (box_type, payload_start, box_end)."""
    boxes: list[tuple[bytes, int, int]] = []
    pos = start
    while pos + 8 <= end:
        handle.seek(pos)
        header = handle.read(8)
        if len(header) < 8:
            break
        size, box_type = struct.unpack(">I4s", header)
        payload_start = pos + 8
        if size == 1:
            ext = handle.read(8)
            if len(ext) < 8:
                break
            size = struct.unpack(">Q", ext)[0]
            payload_start = pos + 16
        elif size == 0:
            size = end - pos
        if size < 8 or pos + size > end:
            break
        boxes.append((box_type, payload_start, pos + size))
        pos += size
    return boxes


def _inspect_mp4_metadata(file_path: Path) -> tuple[int, bool]:
    """Parse MP4 container boxes cleanly to extract (duration_ms, has_audio_track)."""
    file_size = file_path.stat().st_size
    if file_size < 16:
        raise ValueError("MP4 file is too small to contain valid container boxes.")

    with file_path.open("rb") as handle:
        top_boxes = _iter_bmff_boxes(handle, 0, file_size)
        box_types = {bt for bt, _, _ in top_boxes}
        if b"ftyp" not in box_types:
            raise ValueError("Missing 'ftyp' box in MP4 container.")
        moov_boxes = [b for b in top_boxes if b[0] == b"moov"]
        if not moov_boxes:
            raise ValueError("Missing 'moov' box in MP4 container.")

        _, moov_start, moov_end = moov_boxes[0]
        moov_children = _iter_bmff_boxes(handle, moov_start, moov_end)

        mvhd_boxes = [b for b in moov_children if b[0] == b"mvhd"]
        if not mvhd_boxes:
            raise ValueError("Missing 'mvhd' header in MP4 'moov' box.")

        _, mvhd_start, mvhd_end = mvhd_boxes[0]
        handle.seek(mvhd_start)
        mvhd_data = handle.read(mvhd_end - mvhd_start)
        if len(mvhd_data) < 20:
            raise ValueError("Truncated 'mvhd' box.")
        version = mvhd_data[0]
        if version == 0:
            timescale, duration = struct.unpack(">II", mvhd_data[12:20])
        elif version == 1:
            if len(mvhd_data) < 32:
                raise ValueError("Truncated v1 'mvhd' box.")
            timescale, duration = struct.unpack(">IQ", mvhd_data[20:32])
        else:
            raise ValueError(f"Unsupported 'mvhd' version: {version}")

        if timescale <= 0 or duration <= 0:
            raise ValueError(f"Invalid MP4 duration/timescale: {duration}/{timescale}")

        duration_ms = max(1, round((duration * 1000) / timescale))

        has_audio = False
        has_video = False
        for bt, t_start, t_end in moov_children:
            if bt != b"trak":
                continue
            for md_bt, md_s, md_e in _iter_bmff_boxes(handle, t_start, t_end):
                if md_bt != b"mdia":
                    continue
                for h_bt, h_s, h_e in _iter_bmff_boxes(handle, md_s, md_e):
                    if h_bt == b"hdlr":
                        handle.seek(h_s)
                        hdlr = handle.read(min(16, h_e - h_s))
                        if len(hdlr) >= 12:
                            handler_type = hdlr[8:12]
                            if handler_type == b"soun":
                                has_audio = True
                            elif handler_type == b"vide":
                                has_video = True

        if not has_video:
            raise ValueError("MP4 file contains no 'vide' track.")

        return duration_ms, has_audio


def _inspect_media_file(
    dataset_dir: Path,
    rel_path: str,
) -> dict[str, object]:
    """Deterministically inspect an image or video file on disk."""
    full_path = dataset_dir / rel_path
    suffix = Path(rel_path).suffix.lower()

    if suffix in _IMAGE_EXTS:
        media_type = "image"
    elif suffix in _VIDEO_EXTS:
        media_type = "video"
    else:
        return {
            "media_type": "image",
            "availability_status": "unreadable",
            "validation_error": f"Unsupported media extension: {suffix}",
        }

    if not full_path.is_file():
        return {
            "media_type": media_type,
            "availability_status": "missing",
            "validation_error": f"Media file not found on disk: {rel_path}",
        }

    try:
        file_size = full_path.stat().st_size
        checksum = compute_file_sha256(full_path)
        if media_type == "image":
            with Image.open(full_path) as img:
                img.verify()
            with Image.open(full_path) as img:
                width, height = img.size
            return {
                "media_type": "image",
                "availability_status": "available",
                "checksum_sha256": checksum,
                "file_size_bytes": file_size,
                "width": width,
                "height": height,
            }
        duration_ms, has_audio = _inspect_mp4_metadata(full_path)
        return {
            "media_type": "video",
            "availability_status": "available",
            "checksum_sha256": checksum,
            "file_size_bytes": file_size,
            "duration_ms": duration_ms,
            "has_audio_track": has_audio,
        }
    except (OSError, ValueError, UnidentifiedImageError, struct.error) as exc:
        return {
            "media_type": media_type,
            "availability_status": "unreadable",
            "file_size_bytes": full_path.stat().st_size if full_path.is_file() else None,
            "validation_error": str(exc),
        }


def _load_all_ads(paths: DatasetPaths) -> list[AdCreative]:
    """Load all AdCreative records from ads.sqlite via read-only helper."""
    rows = fetch_all(paths.ads_db, "SELECT * FROM ads ORDER BY ad_id")
    result: list[AdCreative] = []
    for row in rows:
        raw_media = row["media_path"] or ""
        files = tuple(p.strip() for p in raw_media.splitlines() if p.strip())
        result.append(
            AdCreative(
                ad_id=row["ad_id"],
                campaign_id=row["campaign_id"],
                ad_copy=row["ad_copy"],
                cta=row["cta"],
                media_path=raw_media,
                media_files=files,
                ad_source=row["ad_source"],
                brand=row["brand"],
            )
        )
    return result


class MediaInventory:
    """Deterministic inventory mapping all ads and media files in the dataset."""

    def __init__(self, paths: DatasetPaths) -> None:
        self.paths = paths
        self._assets_by_ad: dict[str, list[MediaAsset]] = defaultdict(list)
        self._ads_by_id: dict[str, AdCreative] = {}
        self._file_meta_cache: dict[str, dict[str, object]] = {}
        self._unreferenced_files: list[str] = []
        self._build_inventory()

    @classmethod
    def from_repo_root(cls, repo_root: Path | str | None = None) -> "MediaInventory":
        """Construct MediaInventory relative to repository root."""
        return cls(DatasetPaths.from_repo_root(repo_root))

    def _build_inventory(self) -> None:
        ads = _load_all_ads(self.paths)
        path_to_ads: dict[str, list[str]] = defaultdict(list)
        checksum_to_paths: dict[str, set[str]] = defaultdict(set)

        for ad in ads:
            self._ads_by_id[ad.ad_id] = ad
            for rel_path in ad.media_files:
                path_to_ads[rel_path].append(ad.ad_id)
                if rel_path not in self._file_meta_cache:
                    self._file_meta_cache[rel_path] = _inspect_media_file(
                        self.paths.dataset_dir,
                        rel_path,
                    )
                cs = self._file_meta_cache[rel_path].get("checksum_sha256")
                if isinstance(cs, str):
                    checksum_to_paths[cs].add(rel_path)

        for ad in ads:
            if not ad.media_files:
                self._assets_by_ad[ad.ad_id].append(
                    MediaAsset(
                        asset_id=f"{ad.ad_id}:none",
                        ad_id=ad.ad_id,
                        campaign_id=ad.campaign_id,
                        brand=ad.brand,
                        ad_source=ad.ad_source,  # type: ignore[arg-type]
                        media_type="none",
                        availability_status="no_media",
                    )
                )
                continue

            total_frames = len(ad.media_files)
            is_carousel = total_frames > 1
            for idx, rel_path in enumerate(ad.media_files, start=1):
                meta = self._file_meta_cache[rel_path]
                cs = meta.get("checksum_sha256")
                shared_ads = [aid for aid in path_to_ads[rel_path] if aid != ad.ad_id]
                identical_paths = (
                    sorted(p for p in checksum_to_paths[cs] if p != rel_path)
                    if isinstance(cs, str)
                    else []
                )
                self._assets_by_ad[ad.ad_id].append(
                    MediaAsset(
                        asset_id=f"{ad.ad_id}:{idx}" if is_carousel else f"{ad.ad_id}:1",
                        ad_id=ad.ad_id,
                        campaign_id=ad.campaign_id,
                        brand=ad.brand,
                        ad_source=ad.ad_source,  # type: ignore[arg-type]
                        media_type=meta["media_type"],  # type: ignore[arg-type]
                        file_path=rel_path,
                        carousel_position=idx if is_carousel else None,
                        carousel_total=total_frames if is_carousel else None,
                        checksum_sha256=cs if isinstance(cs, str) else None,
                        file_size_bytes=meta.get("file_size_bytes"),  # type: ignore[arg-type]
                        width=meta.get("width"),  # type: ignore[arg-type]
                        height=meta.get("height"),  # type: ignore[arg-type]
                        duration_ms=meta.get("duration_ms"),  # type: ignore[arg-type]
                        has_audio_track=meta.get("has_audio_track"),  # type: ignore[arg-type]
                        availability_status=meta["availability_status"],  # type: ignore[arg-type]
                        validation_error=meta.get("validation_error"),  # type: ignore[arg-type]
                        shared_with_ad_ids=shared_ads,
                        identical_bytes_paths=identical_paths,
                    )
                )

        if self.paths.media_dir.is_dir():
            disk_files = {
                p.relative_to(self.paths.dataset_dir).as_posix()
                for p in self.paths.media_dir.rglob("*")
                if p.is_file()
            }
            self._unreferenced_files = sorted(disk_files - set(path_to_ads.keys()))

    def get_ad(self, ad_id: str) -> AdCreative:
        """Return AdCreative metadata for ad_id or raise KeyError."""
        if ad_id not in self._ads_by_id:
            raise KeyError(f"Unknown ad_id: {ad_id}")
        return self._ads_by_id[ad_id]

    def get_assets_for_ad(self, ad_id: str) -> list[MediaAsset]:
        """Return ordered MediaAssets for an ad_id."""
        if ad_id not in self._assets_by_ad:
            raise KeyError(f"Unknown ad_id: {ad_id}")
        return list(self._assets_by_ad[ad_id])

    def list_assets(
        self,
        ad_id: str | None = None,
        campaign_id: str | None = None,
    ) -> list[MediaAsset]:
        """List mapped MediaAssets optionally filtered by ad_id or campaign_id."""
        if ad_id is not None:
            return self.get_assets_for_ad(ad_id)
        if campaign_id is not None:
            ads = get_ads_for_campaign(self.paths.ads_db, campaign_id)
            return [a for ad in ads for a in self._assets_by_ad.get(ad.ad_id, [])]
        return [
            asset
            for aid in sorted(self._assets_by_ad)
            for asset in self._assets_by_ad[aid]
        ]

    def unique_mapped_files(self) -> dict[str, dict[str, object]]:
        """Return inspection metadata keyed by unique relative media file path."""
        return dict(self._file_meta_cache)

    def unreferenced_disk_files(self) -> list[str]:
        """Return any media files present on disk that are not referenced in ads.sqlite."""
        return list(self._unreferenced_files)
