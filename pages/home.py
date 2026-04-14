"""
Main page: upload → analyse → review → export workflow.
"""

import base64
import hashlib

import streamlit as st

from docx_body_parser import parse_docx_images
from image_repository import process_uploads
from matcher import compute_matches, DEFAULT_THRESHOLD_HIGH, DEFAULT_THRESHOLD_REVIEW
from docx_exporter import export_docx


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ITEMS_PER_PAGE = 10

CONFIDENCE_LABELS = {
    "high": "相似度高",
    "review": "需檢視",
    "no_match": "未能配對",
}

CONFIDENCE_COLORS = {
    "high": ("#27ae60", "#e8fde8"),
    "review": ("#e67e22", "#fef3e2"),
    "no_match": ("#7f8c8d", "#ecf0f1"),
}

FILTER_OPTIONS = ["全部", "相似度高", "需檢視", "未能配對"]
FILTER_MAP = {
    "全部": None,
    "相似度高": "high",
    "需檢視": "review",
    "未能配對": "no_match",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _thumb_src(thumb_bytes: bytes) -> str:
    """Return a base64 data-URI for an inline <img> tag."""
    b64 = base64.b64encode(thumb_bytes).decode()
    return f"data:image/jpeg;base64,{b64}"


def _format_size(nbytes: int) -> str:
    """Format byte count as human-readable string."""
    if nbytes < 1024:
        return f"{nbytes} B"
    elif nbytes < 1024 * 1024:
        return f"{nbytes / 1024:.1f} KB"
    else:
        return f"{nbytes / (1024 * 1024):.1f} MB"


def _confidence_badge(confidence: str) -> str:
    """Return an HTML pill-style badge for the confidence level."""
    label = CONFIDENCE_LABELS.get(confidence, confidence)
    fg, bg = CONFIDENCE_COLORS.get(confidence, ("#333", "#eee"))
    return (
        f'<span style="display:inline-block;padding:2px 10px;border-radius:12px;'
        f'font-size:0.85em;font-weight:600;color:{fg};background:{bg};">'
        f'{label}</span>'
    )


def _render_pagination(key_suffix: str, current_page: int, total_pages: int):
    """Render [⬅️ 上一頁] [Dropdown] [下一頁 ➡️] pagination row."""
    st.session_state[f"pg_sel_{key_suffix}"] = current_page

    def _on_prev():
        st.session_state["review_page"] = max(1, st.session_state["review_page"] - 1)

    def _on_next():
        st.session_state["review_page"] = min(total_pages, st.session_state["review_page"] + 1)

    def _on_select(ks=key_suffix):
        st.session_state["review_page"] = st.session_state[f"pg_sel_{ks}"]

    col_prev, col_sel, col_next = st.columns([1, 2, 1])
    with col_prev:
        st.button("⬅️ 上一頁", key=f"pg_prev_{key_suffix}",
                  disabled=(current_page <= 1),
                  use_container_width=True, on_click=_on_prev)
    with col_sel:
        st.selectbox(
            "頁面",
            options=list(range(1, total_pages + 1)),
            format_func=lambda x: f"第 {x} / {total_pages} 頁",
            key=f"pg_sel_{key_suffix}",
            label_visibility="collapsed",
            on_change=_on_select,
        )
    with col_next:
        st.button("下一頁 ➡️", key=f"pg_next_{key_suffix}",
                  disabled=(current_page >= total_pages),
                  use_container_width=True, on_click=_on_next)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    st.title("🖼️ Word圖片替換工具")
    st.markdown("上傳 Word 文件與高解析度圖片，自動比對並替換文件內嵌圖片")

    # ---- Sidebar ----
    with st.sidebar:
        st.header("⚙️ 設定")

        threshold_review, threshold_high = st.slider(
            "圖片相似度",
            min_value=0,
            max_value=100,
            value=(DEFAULT_THRESHOLD_REVIEW, DEFAULT_THRESHOLD_HIGH),
            step=1,
            help="左端為『需檢視』門檻，右端為『相似度高』門檻",
            key="threshold_slider",
        )
        st.markdown(
            f'<div style="font-size:0.85em;line-height:1.8;margin-top:-0.5em;">'
            f'<span style="color:#27ae60;">●</span> ≥ {threshold_high} → 相似度高<br/>'
            f'<span style="color:#e67e22;">●</span> {threshold_review}–{threshold_high - 1} → 需檢視<br/>'
            f'<span style="color:#7f8c8d;">●</span> &lt; {threshold_review} → 未能配對'
            f'</div>',
            unsafe_allow_html=True,
        )

        st.markdown("---")
        st.markdown("### 關於")
        st.markdown(
            "本工具可自動比對 Word 文件中的嵌入圖片與上傳的高解析度原圖，"
            "讓編輯人員檢視並選擇要替換的圖片後匯出新文件。"
        )

    # ---- Step 1: Upload ----
    docx_file = st.file_uploader(
        "上傳 Word 文件 (.docx)",
        type=["docx"],
        help="選擇要處理的 .docx 檔案",
    )

    image_files = st.file_uploader(
        "上傳高解析度圖片或 ZIP",
        type=["jpg", "jpeg", "png", "tif", "tiff", "webp", "bmp", "zip"],
        accept_multiple_files=True,
        help="支援 JPG、PNG、TIFF、WebP、BMP 以及包含圖片的 ZIP",
    )

    # Clear stale results when a different docx is uploaded
    if docx_file is not None:
        sig = hashlib.md5(docx_file.getvalue()).hexdigest()
        if st.session_state.get("docx_sig") != sig:
            for k in ["docx_sig", "docx_bytes", "matches", "review_page",
                       "upload_images", "upload_warnings", "docx_images", "docx_filename"]:
                st.session_state.pop(k, None)
            st.session_state["docx_sig"] = sig
            st.session_state["docx_bytes"] = docx_file.getvalue()
            st.session_state["docx_filename"] = docx_file.name

    analyse_disabled = docx_file is None or not image_files
    if st.button("🚀 開始分析", type="primary", use_container_width=True,
                 disabled=analyse_disabled):
        _run_analysis(docx_file, image_files, threshold_high, threshold_review)

    # ---- Step 3 & 4: Review + Export (from session_state) ----
    if "matches" in st.session_state:
        _render_review()


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

def _run_analysis(docx_file, image_files, threshold_high, threshold_review):
    """Parse the DOCX and uploaded images, compute matches, store in session_state."""
    docx_bytes = docx_file.getvalue()
    st.session_state["docx_bytes"] = docx_bytes

    progress = st.progress(0)
    status = st.empty()

    # 1. Parse DOCX images
    status.text("📖 解析 Word 文件中的圖片…")
    progress.progress(10)
    try:
        docx_images = parse_docx_images(docx_bytes)
    except Exception as exc:
        st.error(f"❌ 無法解析 .docx 檔案：{exc}")
        progress.empty()
        status.empty()
        return

    if not docx_images:
        st.warning("⚠️ 文件中未找到任何嵌入圖片")
        progress.empty()
        status.empty()
        return

    progress.progress(30)

    # 2. Process uploaded images
    status.text("🖼️ 處理上傳的圖片…")
    uploaded_images, warnings = process_uploads(image_files)
    progress.progress(60)

    if warnings:
        for w in warnings:
            st.warning(w)

    if not uploaded_images:
        st.warning("⚠️ 沒有可用的替換圖片")
        progress.empty()
        status.empty()
        return

    # 3. Match
    status.text("🔍 比對圖片中…")
    matches = compute_matches(docx_images, uploaded_images,
                               threshold_high=threshold_high,
                               threshold_review=threshold_review)
    progress.progress(100)
    status.empty()
    progress.empty()

    # Store lightweight data in session_state
    st.session_state["docx_images"] = docx_images
    st.session_state["upload_images"] = uploaded_images
    st.session_state["upload_warnings"] = warnings
    st.session_state["matches"] = matches
    st.session_state["review_page"] = 1

    # Initialize persistent apply map (survives pagination reruns)
    apply_map = {}
    for i, m in enumerate(matches):
        apply_map[i] = m.default_apply
    st.session_state["apply_map"] = apply_map

    # Summary
    high_count = sum(1 for m in matches if m.confidence == "high")
    review_count = sum(1 for m in matches if m.confidence == "review")
    no_match_count = sum(1 for m in matches if m.confidence == "no_match")
    st.success(
        f"✅ 找到 {len(docx_images)} 張文件圖片，"
        f"{len(uploaded_images)} 張上傳圖片 — "
        f"相似度高 {high_count}、需檢視 {review_count}、未能配對 {no_match_count}"
    )


# ---------------------------------------------------------------------------
# Review UI
# ---------------------------------------------------------------------------

def _render_review():
    matches = st.session_state["matches"]

    st.markdown("---")
    st.subheader("📋 比對結果")

    # Filter
    filter_choice = st.radio(
        "篩選",
        FILTER_OPTIONS,
        horizontal=True,
        key="review_filter",
    )
    target_confidence = FILTER_MAP[filter_choice]

    if target_confidence:
        filtered = [(i, m) for i, m in enumerate(matches) if m.confidence == target_confidence]
    else:
        filtered = list(enumerate(matches))

    if not filtered:
        st.info("目前篩選條件下沒有比對結果")
        return

    total_items = len(filtered)
    total_pages = max(1, (total_items + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)

    if "review_page" not in st.session_state:
        st.session_state["review_page"] = 1
    st.session_state["review_page"] = max(1, min(st.session_state["review_page"], total_pages))
    current_page = st.session_state["review_page"]

    # Top pagination
    if total_pages > 1:
        _render_pagination("top", current_page, total_pages)

    start = (current_page - 1) * ITEMS_PER_PAGE
    end = min(start + ITEMS_PER_PAGE, total_items)
    page_items = filtered[start:end]

    # Render cards
    total_images = len(matches)
    for idx, match in page_items:
        _render_match_card(idx, match, total_images)

    # Bottom pagination
    if total_pages > 1:
        _render_pagination("bottom", current_page, total_pages)

    # Download
    st.markdown("---")
    apply_map = st.session_state.get("apply_map", {})
    approved_count = sum(1 for i in range(len(matches)) if apply_map.get(i, False))
    st.markdown(f"**已勾選 {approved_count} / {len(matches)} 張圖片進行替換**")

    if approved_count > 0:
        export_bytes = _build_export()
        if export_bytes is not None:
            original_name = st.session_state.get("docx_filename", "replaced.docx")
            name_without_ext = original_name.rsplit(".", 1)[0] if "." in original_name else original_name
            download_name = f"{name_without_ext}_img_replaced.docx"
            st.download_button(
                label="⬇️ 下載圖片替換後的文件",
                data=export_bytes,
                file_name=download_name,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                type="primary",
                use_container_width=True,
            )


def _render_match_card(idx: int, match, total_images: int):
    """Render one review card with side-by-side thumbnails and checkbox."""
    dimg = match.docx_image
    uimg = match.uploaded_image
    badge = _confidence_badge(match.confidence)

    col_left, col_right = st.columns(2)

    with col_left:
        aspect_warn_html = ""
        if match.aspect_warning:
            aspect_warn_html = (
                '<span style="display:inline-block;padding:2px 8px;border-radius:12px;'
                'font-size:0.8em;font-weight:600;color:#c0392b;background:#fde8e8;">'
                '⚠️ 長寬比不符</span>'
            )

        st.markdown(
            f'<div style="padding:0.75em 1em;border:1px solid #ddd;border-radius:6px;">'
            f'<p style="margin:0 0 6px;font-weight:600;">'
            f'📄 圖片 {idx + 1} / {total_images} {aspect_warn_html}</p>'
            f'<img src="{_thumb_src(dimg.thumbnail_bytes)}" '
            f'style="max-width:100%;border-radius:4px;" />'
            f'<p style="margin:6px 0 0;font-size:0.85em;color:#555;">'
            f'頁碼：第 {dimg.page_number} 頁<br/>'
            f'解析度：{dimg.width} × {dimg.height}<br/>'
            f'格式：{dimg.fmt or "未知"}<br/>'
            f'大小：{_format_size(dimg.file_size)}</p>'
            f'</div>',
            unsafe_allow_html=True,
        )

    with col_right:
        if uimg:
            st.markdown(
                f'<div style="padding:0.75em 1em;border:1px solid #ddd;border-radius:6px;">'
                f'<p style="margin:0 0 6px;font-weight:600;">🖼️ 替換圖片 {badge}</p>'
                f'<img src="{_thumb_src(uimg.thumbnail_bytes)}" '
                f'style="max-width:100%;border-radius:4px;" />'
                f'<p style="margin:6px 0 0;font-size:0.85em;color:#555;">'
                f'{uimg.filename}<br/>'
                f'解析度：{uimg.width} × {uimg.height}<br/>'
                f'格式：{uimg.fmt or "未知"} · 大小：{_format_size(uimg.file_size)}<br/>'
                f'相似度：{match.similarity}</p>'
                f'</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div style="padding:0.75em 1em;border:1px solid #ddd;border-radius:6px;">'
                f'<p style="margin:0 0 6px;font-weight:600;">{badge}</p>'
                f'<p style="color:#999;">未能配對到相符的圖片</p>'
                f'</div>',
                unsafe_allow_html=True,
            )

    apply_map = st.session_state.get("apply_map", {})

    def _on_toggle(i=idx):
        st.session_state["apply_map"][i] = st.session_state[f"apply_{i}"]

    st.checkbox(
        "套用替換",
        value=apply_map.get(idx, match.default_apply),
        key=f"apply_{idx}",
        disabled=(uimg is None),
        on_change=_on_toggle,
    )
    st.markdown("---")


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def _build_export() -> bytes | None:
    """Build the replacement DOCX bytes from approved matches. Returns None on error."""
    matches = st.session_state["matches"]
    docx_bytes = st.session_state["docx_bytes"]

    replacements = {}
    apply_map = st.session_state.get("apply_map", {})
    for i, m in enumerate(matches):
        if apply_map.get(i, False) and m.uploaded_image:
            replacements[m.docx_image.media_path] = m.uploaded_image.image_bytes

    if not replacements:
        return None

    with st.spinner("📦 正在產生替換文件…"):
        try:
            return export_docx(docx_bytes, replacements)
        except Exception as exc:
            st.error(f"❌ 匯出失敗：{exc}")
            return None


main()
