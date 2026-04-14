"""
Perceptual hashing and thumbnail generation for images.
"""

import io
from typing import Dict, Optional, Tuple

import imagehash
from PIL import Image


def _to_rgb_white_bg(image_bytes: bytes) -> Image.Image:
    """
    Open an image and convert to RGB.
    For images with transparency (RGBA/LA/PA), composite onto a white background
    so that transparent regions hash consistently regardless of source.
    """
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode in ("RGBA", "LA", "PA"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.getchannel("A"))
        return bg
    return img.convert("RGB")


def compute_hashes(image_bytes: bytes) -> Dict[str, imagehash.ImageHash]:
    """
    Compute perceptual hash (pHash) from raw image bytes.
    Uses 16×16 hash size (256-bit) for high discrimination.
    Transparent images are composited onto white before hashing.
    """
    img = _to_rgb_white_bg(image_bytes)
    return {
        "phash": imagehash.phash(img, hash_size=16),
    }


def compute_thumbnail(image_bytes: bytes, size: Tuple[int, int] = (150, 150)) -> bytes:
    """
    Generate a JPEG thumbnail from raw image bytes.
    Returns the thumbnail as JPEG bytes.
    """
    img = _to_rgb_white_bg(image_bytes)
    img.thumbnail(size, Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def get_image_dimensions(image_bytes: bytes) -> Tuple[int, int]:
    """Return (width, height) of an image from its raw bytes."""
    img = Image.open(io.BytesIO(image_bytes))
    return img.size


def get_image_format(image_bytes: bytes) -> Optional[str]:
    """Return the PIL-detected format string (e.g. 'JPEG', 'PNG') or None."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        return img.format
    except Exception:
        return None
