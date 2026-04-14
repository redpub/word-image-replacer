"""
Parse a .docx (ZIP) to extract body-embedded image references and their binary data.
Only processes the main document body — headers/footers are out of scope.
"""

import zipfile
import io
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from lxml import etree

from hasher import compute_hashes, compute_thumbnail, get_image_dimensions, get_image_format


# XML namespaces used in OOXML
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
}

RELATIONSHIP_TYPE_IMAGE = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
)


@dataclass
class DocxImage:
    """Represents one embedded image found in the document body."""
    rel_id: str
    media_path: str  # e.g. "word/media/image1.jpeg"
    hashes: Dict
    thumbnail_bytes: bytes
    width: int
    height: int
    fmt: Optional[str]
    page_number: int
    file_size: int
    image_bytes: bytes = field(repr=False)  # kept for export; not stored in session_state


def _find_document_xml_paths(zf: zipfile.ZipFile) -> List[str]:
    """
    Return paths to the main document XML(s) inside the DOCX ZIP.
    Typically just 'word/document.xml'.
    """
    candidates = []
    for name in zf.namelist():
        lower = name.lower()
        if lower.startswith("word/document") and lower.endswith(".xml"):
            candidates.append(name)
    if not candidates:
        raise ValueError("找不到 word/document.xml — 此檔案可能不是有效的 .docx")
    return sorted(candidates)


def _parse_rels(zf: zipfile.ZipFile, doc_xml_path: str) -> Dict[str, str]:
    """
    Parse the .rels file for a given document XML and return a mapping of
    rId → Target path (resolved to full ZIP path).
    Only includes image relationships.
    """
    # e.g. "word/document.xml" → "word/_rels/document.xml.rels"
    parts = doc_xml_path.rsplit("/", 1)
    if len(parts) == 2:
        rels_path = f"{parts[0]}/_rels/{parts[1]}.rels"
    else:
        rels_path = f"_rels/{parts[0]}.rels"

    if rels_path not in zf.namelist():
        return {}

    tree = etree.parse(zf.open(rels_path))
    root = tree.getroot()

    rid_to_path: Dict[str, str] = {}
    for rel in root.findall("{%s}Relationship" % NS["rel"]):
        rel_type = rel.get("Type", "")
        if rel_type == RELATIONSHIP_TYPE_IMAGE:
            rid = rel.get("Id", "")
            target = rel.get("Target", "")
            # Resolve relative target to full ZIP path
            if not target.startswith("/"):
                base = doc_xml_path.rsplit("/", 1)[0] if "/" in doc_xml_path else ""
                full_path = f"{base}/{target}" if base else target
            else:
                full_path = target.lstrip("/")
            rid_to_path[rid] = full_path

    return rid_to_path


def _collect_blip_rids_with_pages(zf: zipfile.ZipFile, doc_xml_path: str) -> List[Tuple[str, int]]:
    """
    Walk the document XML in document order, tracking page breaks via
    <w:lastRenderedPageBreak/>.  For each <a:blip r:embed="…"> found,
    record (rId, page_number).
    """
    tree = etree.parse(zf.open(doc_xml_path))
    root = tree.getroot()

    page = 1
    TAG_PAGE_BREAK = "{%s}lastRenderedPageBreak" % NS["w"]
    TAG_BLIP = "{%s}blip" % NS["a"]
    ATTR_EMBED = "{%s}embed" % NS["r"]

    results: List[Tuple[str, int]] = []

    for elem in root.iter():
        if elem.tag == TAG_PAGE_BREAK:
            page += 1
        elif elem.tag == TAG_BLIP:
            embed = elem.get(ATTR_EMBED)
            if embed:
                results.append((embed, page))

    return results


def parse_docx_images(docx_bytes: bytes) -> List[DocxImage]:
    """
    Main entry point: given raw .docx bytes, return a list of DocxImage objects
    for every image embedded in the document body.
    """
    zf = zipfile.ZipFile(io.BytesIO(docx_bytes))
    doc_paths = _find_document_xml_paths(zf)

    # Collect all rId → media path mappings and blip references with page numbers
    all_rid_to_path: Dict[str, str] = {}
    all_blips: List[Tuple[str, int]] = []  # (rid, page)

    for doc_path in doc_paths:
        rid_map = _parse_rels(zf, doc_path)
        all_rid_to_path.update(rid_map)
        all_blips.extend(_collect_blip_rids_with_pages(zf, doc_path))

    # Deduplicate while preserving order; keep the first page number seen
    seen_media: Dict[str, Tuple[str, int]] = {}  # media_path → (rId, page)
    ordered_items: List[Tuple[str, str, int]] = []  # (rid, media_path, page)

    for rid, page in all_blips:
        media_path = all_rid_to_path.get(rid)
        if not media_path:
            continue
        if media_path not in seen_media:
            seen_media[media_path] = (rid, page)
            ordered_items.append((rid, media_path, page))

    images: List[DocxImage] = []
    for rid, media_path, page in ordered_items:
        if media_path not in zf.namelist():
            continue
        try:
            raw = zf.read(media_path)
            hashes = compute_hashes(raw)
            thumb = compute_thumbnail(raw)
            w, h = get_image_dimensions(raw)
            fmt = get_image_format(raw)
            images.append(DocxImage(
                rel_id=rid,
                media_path=media_path,
                hashes=hashes,
                thumbnail_bytes=thumb,
                width=w,
                height=h,
                fmt=fmt,
                page_number=page,
                file_size=len(raw),
                image_bytes=raw,
            ))
        except Exception:
            # Skip unreadable images
            continue

    return images
