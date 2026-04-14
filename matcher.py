"""
Match DOCX-embedded images to uploaded replacement images
using pHash similarity (0–100 scale).
"""

from dataclasses import dataclass
from typing import List, Optional

from docx_body_parser import DocxImage
from image_repository import UploadedImage


# Max possible Hamming distance for hash_size=16 → 16×16 = 256 bits
_MAX_DISTANCE = 256

# Default confidence thresholds on similarity (0–100, higher = better)
DEFAULT_THRESHOLD_HIGH = 90    # similarity ≥ 90  → 相似度高
DEFAULT_THRESHOLD_REVIEW = 70  # similarity ≥ 70  → 需檢視
                               # similarity < 70  → 未能配對

# Aspect-ratio tolerance (>5% difference triggers a warning)
_AR_TOLERANCE = 0.05


@dataclass
class MatchResult:
    """One proposed replacement for a DOCX image."""
    docx_image: DocxImage
    uploaded_image: Optional[UploadedImage]
    similarity: int       # 0–100, higher = better
    confidence: str       # "high" | "review" | "no_match"
    default_apply: bool   # whether the checkbox should default to checked
    aspect_warning: bool  # True when aspect ratios differ > 5%


def _phash_distance(docx_img: DocxImage, uploaded_img: UploadedImage) -> int:
    """
    Hamming distance between pHash values.
    Returns a value in [0, 256] for hash_size=16.
    """
    return docx_img.hashes["phash"] - uploaded_img.hashes["phash"]


def _distance_to_similarity(dist: float) -> int:
    """Convert Hamming distance to a 0–100 similarity score."""
    return max(0, round(100 * (1 - dist / _MAX_DISTANCE)))


def _classify(similarity: int, threshold_high: int, threshold_review: int) -> str:
    """Assign a confidence label based on similarity score and thresholds."""
    if similarity >= threshold_high:
        return "high"
    elif similarity >= threshold_review:
        return "review"
    else:
        return "no_match"


def _check_aspect_ratio(docx_img: DocxImage, uploaded_img: UploadedImage) -> bool:
    """Return True if the aspect ratios differ by more than the tolerance."""
    if docx_img.height == 0 or uploaded_img.height == 0:
        return False
    ar_docx = docx_img.width / docx_img.height
    ar_upload = uploaded_img.width / uploaded_img.height
    if ar_docx == 0:
        return False
    return abs(ar_docx - ar_upload) / ar_docx > _AR_TOLERANCE


def compute_matches(
    docx_images: List[DocxImage],
    uploaded_images: List[UploadedImage],
    threshold_high: int = DEFAULT_THRESHOLD_HIGH,
    threshold_review: int = DEFAULT_THRESHOLD_REVIEW,
) -> List[MatchResult]:
    """
    For each DOCX image, find the best-matching uploaded image by
    pHash similarity.  Returns a MatchResult per DOCX image.

    For no_match results, uploaded_image is set to None so the UI
    never displays a candidate.
    """
    results: List[MatchResult] = []

    for dimg in docx_images:
        if not uploaded_images:
            results.append(MatchResult(
                docx_image=dimg,
                uploaded_image=None,
                similarity=0,
                confidence="no_match",
                default_apply=False,
                aspect_warning=False,
            ))
            continue

        best_img: Optional[UploadedImage] = None
        best_dist: float = float("inf")

        for uimg in uploaded_images:
            try:
                dist = _phash_distance(dimg, uimg)
            except Exception:
                continue
            if dist < best_dist:
                best_dist = dist
                best_img = uimg

        similarity = _distance_to_similarity(best_dist)
        confidence = _classify(similarity, threshold_high, threshold_review)

        if confidence == "no_match":
            results.append(MatchResult(
                docx_image=dimg,
                uploaded_image=None,
                similarity=similarity,
                confidence="no_match",
                default_apply=False,
                aspect_warning=False,
            ))
        else:
            aspect_warn = _check_aspect_ratio(dimg, best_img) if best_img else False
            results.append(MatchResult(
                docx_image=dimg,
                uploaded_image=best_img,
                similarity=similarity,
                confidence=confidence,
                default_apply=True,
                aspect_warning=aspect_warn,
            ))

    return results
