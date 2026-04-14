"""
Process uploaded images and ZIP files into a normalised collection
of UploadedImage objects with perceptual hashes and thumbnails.
"""

import io
import os
import zipfile
from dataclasses import dataclass, field
from typing import List, Tuple

from hasher import compute_hashes, compute_thumbnail, get_image_dimensions, get_image_format


ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "tif", "tiff", "webp", "bmp"}


@dataclass
class UploadedImage:
    """One high-resolution replacement image supplied by the user."""
    filename: str
    hashes: dict
    thumbnail_bytes: bytes
    width: int
    height: int
    file_size: int
    fmt: str
    image_bytes: bytes = field(repr=False)


def _is_allowed(filename: str) -> bool:
    """Check whether a filename has an allowed image extension."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in ALLOWED_EXTENSIONS


def _try_process_image(filename: str, raw: bytes) -> Tuple[UploadedImage | None, str | None]:
    """
    Attempt to hash and thumbnail a single image.
    Returns (UploadedImage, None) on success or (None, warning_message) on failure.
    """
    try:
        hashes = compute_hashes(raw)
        thumb = compute_thumbnail(raw)
        w, h = get_image_dimensions(raw)
        fmt = get_image_format(raw) or ""
        return UploadedImage(
            filename=filename,
            hashes=hashes,
            thumbnail_bytes=thumb,
            width=w,
            height=h,
            file_size=len(raw),
            fmt=fmt,
            image_bytes=raw,
        ), None
    except Exception as exc:
        return None, f"無法處理圖片 '{filename}'：{exc}"


def process_uploads(uploaded_files) -> Tuple[List[UploadedImage], List[str]]:
    """
    Accept a list of Streamlit UploadedFile objects.
    Returns (images, warnings).
    - Images from ZIPs are extracted and filtered by extension.
    - Corrupt or unsupported files are skipped with a warning.
    """
    images: List[UploadedImage] = []
    warnings: List[str] = []

    if not uploaded_files:
        return images, warnings

    for uf in uploaded_files:
        name = uf.name
        raw = uf.getvalue()

        # --- ZIP handling ---
        if name.lower().endswith(".zip"):
            try:
                zf = zipfile.ZipFile(io.BytesIO(raw))
            except zipfile.BadZipFile:
                warnings.append(f"'{name}' 不是有效的 ZIP 檔案，已跳過")
                continue

            for entry in zf.namelist():
                basename = os.path.basename(entry)
                if not basename or basename.startswith(".") or not _is_allowed(basename):
                    continue
                try:
                    entry_bytes = zf.read(entry)
                except Exception:
                    warnings.append(f"ZIP '{name}' 中的 '{entry}' 無法讀取，已跳過")
                    continue

                img, warn = _try_process_image(basename, entry_bytes)
                if img:
                    images.append(img)
                if warn:
                    warnings.append(warn)
            continue

        # --- Single image handling ---
        if not _is_allowed(name):
            warnings.append(f"'{name}' 的格式不受支援，已跳過")
            continue

        img, warn = _try_process_image(name, raw)
        if img:
            images.append(img)
        if warn:
            warnings.append(warn)

    return images, warnings
