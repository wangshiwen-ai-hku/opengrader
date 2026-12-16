from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
import pymupdf

# Fonts ship with PyMuPDF (china-ss), so stamping does not depend on the OS.
# Drop an OFL font such as NotoSansSC-Regular.otf into ./fonts to override it.
FONT_DIR = Path(__file__).resolve().parent / "fonts"
# Drawn as vectors. These dingbats are missing or ugly in the built-in fonts.
_MARK_CHARS = {
    "\u2713": "check",  # ✓
    "\u2714": "check",  # ✔
    "\u2717": "cross",  # ✗
    "\u2718": "cross",  # ✘
}

_FONTS = None


def _bundled_font_files() -> List[Path]:
    if not FONT_DIR.is_dir():
        return []
    files = []
    for pattern in ("*.otf", "*.ttf", "*.ttc", "*.otc"):
        files.extend(sorted(FONT_DIR.glob(pattern)))
    return files


def annotation_fonts():
    """Return (latin_font, cjk_font, cjk_file, symbol_font, symbol_file).

    English and other Latin letters use the built-in Helvetica face. The CJK
    fallback face draws those letters almost full-width. Chinese still uses
    china-ss, or a font file placed in ./fonts.
    """
    global _FONTS
    if _FONTS is not None:
        return _FONTS

    loaded = []
    for path in _bundled_font_files():
        try:
            loaded.append((pymupdf.Font(fontfile=str(path)), str(path)))
        except Exception:
            continue

    cjk_font, cjk_file = None, None
    symbol_font, symbol_file = None, None
    for font, path in loaded:
        if font.has_glyph(ord("中")):
            cjk_font, cjk_file = font, path
            break
    for font, path in loaded:
        if path == cjk_file:
            continue
        if font.has_glyph(ord("\u2717")):
            symbol_font, symbol_file = font, path
            break
    if cjk_font is None and loaded:
        cjk_font, cjk_file = loaded[0]
    if cjk_font is None:
        cjk_font = pymupdf.Font("china-ss")
        cjk_file = None
    latin_font = pymupdf.Font("helv")
    _FONTS = (latin_font, cjk_font, cjk_file, symbol_font, symbol_file)
    return _FONTS


def _font_for(role: str, latin_font, cjk_font, symbol_font):
    if role == "latin":
        return latin_font
    if role == "sym" and symbol_font is not None:
        return symbol_font
    return cjk_font


def _resolve_char(ch: str, latin_font, cjk_font, symbol_font):
    if ch == "\t":
        ch = " "
    if ch in _MARK_CHARS:
        return (_MARK_CHARS[ch], ch)
    if ord(ch) < 32:
        return None
    # Keep ASCII and Latin-1 on Helvetica so English stays proportional.
    if ord(ch) < 0x250 and latin_font.has_glyph(ord(ch)):
        return ("latin", ch)
    if cjk_font.has_glyph(ord(ch)):
        return ("cjk", ch)
    if symbol_font is not None and symbol_font.has_glyph(ord(ch)):
        return ("sym", ch)
    if latin_font.has_glyph(ord("?")):
        return ("latin", "?")
    return ("cjk", "?")


def _mark_advance(fontsize: float) -> float:
    return fontsize * 1.15


def _char_width(role: str, ch: str, fontsize: float, latin_font, cjk_font, symbol_font) -> float:
    if role in ("check", "cross"):
        return _mark_advance(fontsize)
    font = _font_for(role, latin_font, cjk_font, symbol_font)
    return font.text_length(ch, fontsize=fontsize)


def _wrap_lines(text: str, max_width: float, fontsize: float, latin_font, cjk_font, symbol_font):
    """Wrap text into lines of (role, char) without dropping characters."""
    lines = []
    for para in text.split("\n"):
        current = []
        width = 0.0
        last_break = None
        for ch in para:
            resolved = _resolve_char(ch, latin_font, cjk_font, symbol_font)
            if resolved is None:
                continue
            role, draw_ch = resolved
            w = _char_width(role, draw_ch, fontsize, latin_font, cjk_font, symbol_font)
            if current and width + w > max_width:
                if last_break:
                    lines.append(current[:last_break])
                    current = current[last_break:]
                    while current and current[0][1] == " ":
                        current.pop(0)
                    width = sum(
                        _char_width(r, c, fontsize, latin_font, cjk_font, symbol_font) for r, c in current
                    )
                    last_break = None
                if current and width + w > max_width:
                    lines.append(current)
                    current = []
                    width = 0.0
            current.append((role, draw_ch))
            width += w
            if draw_ch == " ":
                last_break = len(current)
        if current:
            lines.append(current)
        elif para == "":
            lines.append([])
    return lines or [[]]


def _line_width(line, fontsize, latin_font, cjk_font, symbol_font) -> float:
    return sum(_char_width(role, ch, fontsize, latin_font, cjk_font, symbol_font) for role, ch in line)


def _group_runs(line) -> List[Tuple[str, str]]:
    runs: List[Tuple[str, str]] = []
    for role, ch in line:
        if role in ("check", "cross"):
            runs.append((role, ch))
            continue
        if runs and runs[-1][0] == role:
            runs[-1] = (role, runs[-1][1] + ch)
        else:
            runs.append((role, ch))
    return runs


def _draw_mark(page, kind: str, baseline_x: float, baseline_y: float, fontsize: float, color):
    """Stroke a check or cross in the text line. These are paths, not font glyphs."""
    size = fontsize * 0.82
    left = baseline_x + fontsize * 0.06
    top = baseline_y - size * 0.92
    stroke = max(1.25, fontsize * 0.145)
    shape = page.new_shape()
    if kind == "check":
        shape.draw_polyline([
            pymupdf.Point(left + 0.02 * size, top + 0.52 * size),
            pymupdf.Point(left + 0.36 * size, top + 0.86 * size),
            pymupdf.Point(left + 0.98 * size, top + 0.12 * size),
        ])
        shape.finish(color=color, width=stroke, lineCap=1, lineJoin=1, closePath=False)
    else:
        shape.draw_line(
            pymupdf.Point(left + 0.14 * size, top + 0.14 * size),
            pymupdf.Point(left + 0.86 * size, top + 0.86 * size),
        )
        shape.draw_line(
            pymupdf.Point(left + 0.86 * size, top + 0.14 * size),
            pymupdf.Point(left + 0.14 * size, top + 0.86 * size),
        )
        shape.finish(color=color, width=stroke, lineCap=1, lineJoin=1, closePath=False)
    shape.commit()


def _ensure_page_fonts(page, cjk_file, symbol_file, ready: set) -> dict:
    key = id(page)
    cjk_name = "anncjk" if cjk_file else "china-ss"
    sym_name = "annsym"
    if key not in ready:
        if cjk_file:
            page.insert_font(fontname=cjk_name, fontfile=cjk_file)
        if symbol_file:
            page.insert_font(fontname=sym_name, fontfile=symbol_file)
        ready.add(key)
    return {"latin": "helv", "cjk": cjk_name, "sym": sym_name}


def _layout(text: str, page_width: float, page_height: float, fontsize: float, latin_font, cjk_font, symbol_font):
    margin = 12
    pad_x, pad_y = 6, 5
    max_inner = max(40, min(280, page_width - 2 * margin - 2 * pad_x))
    chosen = fontsize
    lines = _wrap_lines(text, max_inner, chosen, latin_font, cjk_font, symbol_font)
    line_h = chosen * 1.35
    max_box_h = page_height - 2 * margin
    for size in (fontsize, 9, 8, 7):
        lines = _wrap_lines(text, max_inner, size, latin_font, cjk_font, symbol_font)
        line_h = size * 1.35
        height = pad_y * 2 + max(1, len(lines)) * line_h
        chosen = size
        if height <= max_box_h:
            break
    content_w = max((_line_width(line, chosen, latin_font, cjk_font, symbol_font) for line in lines), default=20)
    if len(lines) == 1:
        inner_w = min(max_inner, max(content_w, 20))
    else:
        inner_w = max_inner
    box_w = inner_w + 2 * pad_x
    return lines, chosen, line_h, box_w, pad_x, pad_y, margin


def _chunks_for_page(lines, line_h, pad_y, max_h):
    if not lines:
        return [[]]
    chunks = []
    current = []
    for line in lines:
        next_h = pad_y * 2 + (len(current) + 1) * line_h
        if current and next_h > max_h:
            chunks.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        chunks.append(current)
    return chunks


def _draw_chunk(page, chunk, x, y, box_w, fontsize, line_h, pad_x, pad_y, style, latin_font, cjk_font, symbol_font, fontnames):
    height = pad_y * 2 + max(1, len(chunk)) * line_h
    rect = pymupdf.Rect(x, y, x + box_w, y + height)
    shape = page.new_shape()
    shape.draw_rect(rect)
    shape.finish(color=style["border"], fill=style["fill"], width=style["stroke"])
    shape.commit()

    ascender = max(latin_font.ascender or 0.8, cjk_font.ascender or 0.8)
    for i, line in enumerate(chunk):
        if not line:
            continue
        tx = x + pad_x
        ty = y + pad_y + ascender * fontsize + i * line_h
        for role, part in _group_runs(line):
            if role in ("check", "cross"):
                _draw_mark(page, role, tx, ty, fontsize, style["color"])
                tx += _mark_advance(fontsize)
                continue
            font = _font_for(role, latin_font, cjk_font, symbol_font)
            page.insert_text(
                (tx, ty),
                part,
                fontname=fontnames.get(role, fontnames["cjk"]),
                fontsize=fontsize,
                color=style["color"],
            )
            tx += font.text_length(part, fontsize=fontsize)
    return rect


def format_text_for_stamp(text: str) -> str:
    """
    Cleans up LaTeX math notation and Markdown formatting for clean,
    readable stamping on the PDF.
    """
    if not text:
        return ""
    import re
    s = text
    # Clean Markdown formatting
    s = re.sub(r'\*\*(.*?)\*\*', r'\1', s)
    s = re.sub(r'\*(.*?)\*', r'\1', s)
    s = re.sub(r'`([^`]+)`', r'\1', s)

    # Fractions & Roots
    s = re.sub(r'\\frac\{([^{}]+)\}\{([^{}]+)\}', r'\1/\2', s)
    s = re.sub(r'\\sqrt\{([^{}]+)\}', r'√(\1)', s)

    # Math symbols
    replacements = [
        (r'\\pm(?![a-zA-Z])', '±'), (r'\\mp(?![a-zA-Z])', '∓'),
        (r'\\times(?![a-zA-Z])', '×'), (r'\\div(?![a-zA-Z])', '÷'),
        (r'\\cdot(?![a-zA-Z])', '·'), (r'\\leq?(?![a-zA-Z])', '≤'),
        (r'\\geq?(?![a-zA-Z])', '≥'), (r'\\neq(?![a-zA-Z])', '≠'),
        (r'\\approx(?![a-zA-Z])', '≈'), (r'\\equiv(?![a-zA-Z])', '≡'),
        (r'\\infty(?![a-zA-Z])', '∞'), (r'\\to(?![a-zA-Z])', '→'),
        (r'\\rightarrow(?![a-zA-Z])', '→'), (r'\\leftarrow(?![a-zA-Z])', '←'),
        (r'\\in(?![a-zA-Z])', '∈'), (r'\\notin(?![a-zA-Z])', '∉'),
        (r'\\subset(?![a-zA-Z])', '⊂'), (r'\\cup(?![a-zA-Z])', '∪'),
        (r'\\cap(?![a-zA-Z])', '∩'), (r'\\forall(?![a-zA-Z])', '∀'),
        (r'\\exists(?![a-zA-Z])', '∃'), (r'\\alpha(?![a-zA-Z])', 'α'),
        (r'\\beta(?![a-zA-Z])', 'β'), (r'\\gamma(?![a-zA-Z])', 'γ'),
        (r'\\delta(?![a-zA-Z])', 'δ'), (r'\\theta(?![a-zA-Z])', 'θ'),
        (r'\\lambda(?![a-zA-Z])', 'λ'), (r'\\mu(?![a-zA-Z])', 'μ'),
        (r'\\pi(?![a-zA-Z])', 'π'), (r'\\sigma(?![a-zA-Z])', 'σ'),
        (r'\\omega(?![a-zA-Z])', 'ω'), (r'\\dots(?![a-zA-Z])', '…'),
        (r'\\cdots(?![a-zA-Z])', '…'), (r'\\quad(?![a-zA-Z])', ' '),
        (r'\\qquad(?![a-zA-Z])', '  '), (r'\\text\{([^{}]+)\}', r'\1')
    ]
    for pattern, repl in replacements:
        s = re.sub(pattern, repl, s)

    # Superscripts
    sup_map = {'0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹', '+': '⁺', '-': '⁻', 'n': 'ⁿ', 'x': 'ˣ'}
    for k, v in sup_map.items():
        s = s.replace('^' + k, v).replace('^{' + k + '}', v)

    # Subscripts
    sub_map = {'0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄', '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉', 'i': 'ᵢ', 'j': 'ⱼ', 'k': 'ₖ'}
    for k, v in sub_map.items():
        s = s.replace('_' + k, v).replace('_{' + k + '}', v)

    # Strip surrounding $ and $$
    s = re.sub(r'\$\$([^\$]+)\$\$', r'\1', s)
    s = re.sub(r'\$([^\$]+)\$', r'\1', s)
    return re.sub(r'  +', ' ', s).strip()


def _stamp_text_block(doc, page_index: int, cx: float, cy: float, text: str, style: dict, ready: set):
    latin_font, cjk_font, cjk_file, symbol_font, symbol_file = annotation_fonts()
    text = format_text_for_stamp(text or "")
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        text = " "
    page = doc[page_index]
    lines, fontsize, line_h, box_w, pad_x, pad_y, margin = _layout(
        text, page.rect.width, page.rect.height, style["size"], latin_font, cjk_font, symbol_font
    )
    max_h = page.rect.height - 2 * margin
    chunks = _chunks_for_page(lines, line_h, pad_y, max_h)

    x, y = cx, cy
    for chunk in chunks:
        while page_index >= len(doc):
            doc.new_page(width=page.rect.width, height=page.rect.height)
        page = doc[page_index]
        pw, ph = page.rect.width, page.rect.height
        height = pad_y * 2 + max(1, len(chunk)) * line_h
        if y + height > ph - margin and y > margin + 1:
            page_index += 1
            y = margin
            x = margin
            continue
        if y + height > ph - margin:
            y = margin
        if x + box_w > pw - margin:
            x = max(margin, pw - margin - box_w)
        if x < margin:
            x = margin
        if y < margin:
            y = margin
        fontnames = _ensure_page_fonts(page, cjk_file, symbol_file, ready)
        _draw_chunk(
            page, chunk, x, y, box_w, fontsize, line_h, pad_x, pad_y,
            style, latin_font, cjk_font, symbol_font, fontnames,
        )
        y = y + height + 6
        if y > ph - margin:
            page_index += 1
            y = margin
            x = margin


def _annotation_style(ann_type: str) -> dict:
    if ann_type in ("correct", "check"):
        return {
            "border": (0.1, 0.65, 0.3),
            "fill": (0.94, 1.0, 0.94),
            "color": (0.05, 0.45, 0.18),
            "stroke": 1.5,
            "size": 11,
        }
    if ann_type in ("error", "incorrect", "partial"):
        return {
            "border": (0.85, 0.15, 0.15),
            "fill": (1.0, 0.94, 0.94),
            "color": (0.7, 0.08, 0.08),
            "stroke": 1.5,
            "size": 10,
        }
    return {
        "border": (0.2, 0.5, 0.8),
        "fill": (0.94, 0.97, 1.0),
        "color": (0.08, 0.32, 0.6),
        "stroke": 1.2,
        "size": 10,
    }


def _annotation_display(ann: dict) -> str:
    ann_type = ann.get("type", "error")
    text = str(ann.get("text") or "").strip()
    q_label = str(ann.get("q") or "").strip()
    if ann_type in ("correct", "check"):
        label = text or q_label or "Correct"
        return f"\u2713 {label}"
    if ann_type in ("error", "incorrect", "partial"):
        if q_label and text:
            clean_text = text.strip()
            if clean_text.startswith(f"[{q_label}]") or clean_text.startswith(f"[{q_label}]:"):
                return f"\u2717 {clean_text}"
            return f"\u2717 [{q_label}]: {clean_text}"
        if q_label:
            return f"\u2717 [{q_label}]"
        return f"\u2717 {text}" if text else "\u2717"
    return text or q_label


def _anchor(ann: dict, page) -> Tuple[float, float]:
    pw, ph = page.rect.width, page.rect.height
    if "x_pct" in ann and "y_pct" in ann:
        return float(ann["x_pct"]) * pw, float(ann["y_pct"]) * ph
    if "x" in ann and "y" in ann:
        x, y = float(ann["x"]), float(ann["y"])
        if 0 <= x <= 1 and 0 <= y <= 1:
            return x * pw, y * ph
        return x, y
    return 30.0, 30.0


def stamp_grade_on_pdf(
    pdf_path: Path,
    grade: str,
    output_path: Optional[Path] = None,
    annotations: Optional[List[Dict[str, Any]]] = None
) -> Path:
    """
    Stamps the grade on the top-right corner of the first page of the student's PDF,
    and optionally stamps visual feedback markers / annotations on cited pages.
    Rule: Only the grade is disclosed to the student, but not the score.
    Saves a graded copy directly to output_path (default: graded_<original_name>.pdf in the same folder).
    """
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    if output_path is None:
        clean_name = pdf_path.name
        while clean_name.startswith("graded_"):
            clean_name = clean_name[7:]
        output_path = pdf_path.parent / f"graded_{clean_name}"

    doc = pymupdf.open(str(pdf_path))
    if not getattr(doc, "is_pdf", True):
        fmt = ""
        try:
            fmt = ((doc.metadata or {}).get("format") or "").strip()
        except Exception:
            fmt = ""
        doc.close()
        kind = {"image": "图片"}.get(fmt.lower(), fmt)
        if kind:
            raise ValueError(f"提交文件不是 PDF，实际是{kind}，无法盖章")
        raise ValueError("提交文件不是 PDF，无法盖章")
    if len(doc) == 0:
        doc.close()
        raise ValueError("提交文件没有页面，无法盖章")

    ready_fonts = set()

    # 1. Stamp Grade Badge on Page 1 (Top-Right)
    page0 = doc[0]
    p_rect = page0.rect
    width = p_rect.width

    box_w = 150
    box_h = 55
    margin_right = 25
    margin_top = 25

    x1 = width - margin_right
    x0 = x1 - box_w
    y0 = margin_top
    y1 = y0 + box_h

    badge_rect = pymupdf.Rect(x0, y0, x1, y1)

    shape = page0.new_shape()
    shape.draw_rect(badge_rect)
    shape.finish(
        color=(0.78, 0.12, 0.12),
        fill=(1.0, 0.96, 0.96),
        width=2.0
    )
    shape.commit()

    grade_text = f"GRADE: {grade}"
    try:
        from . import config
        sub_text = f"{getattr(config, 'COURSE_NAME', 'MATH1009')} \u00b7 {getattr(config, 'ASSIGNMENT_NAME', 'Assignment 1')}"
    except Exception:
        sub_text = "OFFICIAL GRADE"

    tb1_rect = pymupdf.Rect(x0 + 5, y0 + 6, x1 - 5, y0 + 34)
    page0.insert_textbox(
        tb1_rect,
        grade_text,
        fontsize=16,
        fontname="helv",
        color=(0.78, 0.12, 0.12),
        align=pymupdf.TEXT_ALIGN_CENTER
    )

    tb2_rect = pymupdf.Rect(x0 + 5, y0 + 32, x1 - 5, y1 - 4)
    page0.insert_textbox(
        tb2_rect,
        sub_text,
        fontsize=9,
        fontname="helv",
        color=(0.4, 0.4, 0.4),
        align=pymupdf.TEXT_ALIGN_CENTER
    )

    # 2. Stamp annotations. The box grows with the text, and glyphs missing from
    # the CJK font are taken from a symbol font instead of being dropped.
    if annotations:
        for ann in annotations:
            p_num = int(ann.get("page", 1)) - 1
            if p_num < 0:
                continue
            while p_num >= len(doc):
                doc.new_page(width=doc[0].rect.width, height=doc[0].rect.height)
            page = doc[p_num]
            cx, cy = _anchor(ann, page)
            _stamp_text_block(
                doc,
                p_num,
                cx,
                cy,
                _annotation_display(ann),
                _annotation_style(ann.get("type", "error")),
                ready_fonts,
            )

    if hasattr(doc, "subset_fonts"):
        try:
            doc.subset_fonts()
        except Exception:
            pass
    doc.save(str(output_path))
    doc.close()
    return output_path
