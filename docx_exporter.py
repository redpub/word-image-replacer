"""
Export an updated .docx by cloning the original ZIP and replacing
only the approved embedded media binaries.
"""

import io
import zipfile
from typing import Dict


def export_docx(original_bytes: bytes, replacements: Dict[str, bytes]) -> bytes:
    """
    Create a new .docx with selected images replaced.

    Parameters
    ----------
    original_bytes : bytes
        The raw bytes of the original .docx file.
    replacements : dict
        Mapping of media_path (e.g. "word/media/image1.jpeg") → new image bytes.

    Returns
    -------
    bytes
        The new .docx file content.
    """
    src = zipfile.ZipFile(io.BytesIO(original_bytes), "r")
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)

            if item.filename in replacements:
                data = replacements[item.filename]

            # Preserve the original ZipInfo metadata (compression, flags, etc.)
            dst.writestr(item, data)

    src.close()
    return buf.getvalue()
