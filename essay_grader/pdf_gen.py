# -*- coding: utf-8 -*-
"""使用 ReportLab 直接生成批改报告 PDF。

不依赖浏览器或 playwright：Markdown 子集（标题、段落、列表、表格、加粗、
代码块）被解析成 ReportLab flowable，中文字体自动从系统中查找并嵌入。
"""
from __future__ import annotations

import copy
import datetime as _dt
import os
import re
import tempfile
import threading

from .config import APP_NAME, OUTPUT_DIR
from .text_utils import ensure_dir, safe_filename, truncate

try:  # reportlab 是 PDF 生成的硬依赖，缺失时由 render_pdf 抛出友好错误
    from reportlab.platypus import Flowable as _Flowable
except Exception:  # noqa: BLE001
    _Flowable = object  # type: ignore[assignment]

_CJK_FONT_NAME = "EssayCJK"
_CJK_FONT_BOLD = "EssayCJKBold"
_FONT_READY = False
_FONT_IS_CID = False
_BOLD_NAME = _CJK_FONT_BOLD

# 批改可并发多路，字体注册是进程级全局状态，必须串行化：
# 否则两个线程会同时 registerFont，轻则重复注册，重则一个线程读到半初始化状态。
_FONT_LOCK = threading.Lock()

# 页脚品牌行：所有导出的 PDF（批改报告 / 教师学案）共用
CREDIT_LINE = "powered by HJX & Anthea (Minimax Rebuild)"


class PDFError(RuntimeError):
    pass


def _font_candidates() -> list[tuple[str, int | None]]:
    windows = os.environ.get("WINDIR", r"C:\Windows")
    fonts = os.path.join(windows, "Fonts")
    return [
        (os.path.join(fonts, "msyh.ttc"), 0),
        (os.path.join(fonts, "msyhbd.ttc"), 0),
        (os.path.join(fonts, "simsun.ttc"), 0),
        (os.path.join(fonts, "simhei.ttf"), None),
        (os.path.join(fonts, "Deng.ttf"), None),
        ("/System/Library/Fonts/PingFang.ttc", 0),
        ("/System/Library/Fonts/STHeiti Light.ttc", 0),
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
        ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", None),
    ]


def _register_fonts() -> None:
    """线程安全地注册中文字体（双重检查加锁，只注册一次）。"""
    if _FONT_READY:
        return
    with _FONT_LOCK:
        if _FONT_READY:
            return
        _do_register_fonts()


def _do_register_fonts() -> None:
    global _FONT_READY, _FONT_IS_CID, _BOLD_NAME
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    bold_candidate = next(
        (
            (path, index)
            for path, index in _font_candidates()
            if any(token in os.path.basename(path).lower() for token in ("bd", "bold"))
        ),
        None,
    )

    for path, index in _font_candidates():
        if not os.path.exists(path):
            continue
        try:
            if index is None:
                pdfmetrics.registerFont(TTFont(_CJK_FONT_NAME, path))
            else:
                pdfmetrics.registerFont(TTFont(_CJK_FONT_NAME, path, subfontIndex=index))
        except Exception:  # noqa: BLE001
            continue

        _BOLD_NAME = _CJK_FONT_NAME
        if bold_candidate and os.path.exists(bold_candidate[0]):
            bold_path, bold_index = bold_candidate
            try:
                if bold_index is None:
                    pdfmetrics.registerFont(TTFont(_CJK_FONT_BOLD, bold_path))
                else:
                    pdfmetrics.registerFont(
                        TTFont(_CJK_FONT_BOLD, bold_path, subfontIndex=bold_index)
                    )
                _BOLD_NAME = _CJK_FONT_BOLD
            except Exception:  # noqa: BLE001
                _BOLD_NAME = _CJK_FONT_NAME

        pdfmetrics.registerFontFamily(
            _CJK_FONT_NAME,
            normal=_CJK_FONT_NAME,
            bold=_BOLD_NAME,
            italic=_CJK_FONT_NAME,
            boldItalic=_BOLD_NAME,
        )
        _FONT_READY = True
        return

    # 最终兜底：CID 字体（无需嵌入，但保证中文可显示）
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    pdfmetrics.registerFontFamily(
        "STSong-Light",
        normal="STSong-Light",
        bold="STSong-Light",
        italic="STSong-Light",
        boldItalic="STSong-Light",
    )
    _BOLD_NAME = "STSong-Light"
    _FONT_IS_CID = True
    _FONT_READY = True


def _font(name: str = "") -> str:
    _register_fonts()
    if _FONT_IS_CID:
        return "STSong-Light"
    return _BOLD_NAME if name == "bold" else _CJK_FONT_NAME


_SERIF_BOLD_NAME = "EssaySerifBold"
_SERIF_BOLD: str | None = None


def _serif_bold() -> str:
    """小标题编号用的衬线粗体（Georgia Bold），缺失时回退到中文粗体。"""
    global _SERIF_BOLD
    if _SERIF_BOLD:
        return _SERIF_BOLD
    with _FONT_LOCK:
        if _SERIF_BOLD:
            return _SERIF_BOLD
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        windows = os.environ.get("WINDIR", r"C:\Windows")
        candidates = [
            os.path.join(windows, "Fonts", "georgiab.ttf"),
            os.path.join(windows, "Fonts", "timesbd.ttf"),
            "/Library/Fonts/Georgia Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        ]
        for path in candidates:
            if not os.path.exists(path):
                continue
            try:
                pdfmetrics.registerFont(TTFont(_SERIF_BOLD_NAME, path))
                _SERIF_BOLD = _SERIF_BOLD_NAME
                return _SERIF_BOLD
            except Exception:  # noqa: BLE001
                continue
    # 回退放在锁外：_font() 内部会再次获取 _FONT_LOCK，不能在锁内调用
    _SERIF_BOLD = _font("bold")
    return _SERIF_BOLD


def _soft_shadow(c, x: float, y: float, width: float, height: float, radius: float, strength: float = 0.07) -> None:
    """用几层半透明圆角矩形叠出柔和投影。"""
    from reportlab.lib.colors import Color

    for offset, grow, alpha in ((0.8, 0.6, strength), (1.6, 1.6, strength * 0.6), (2.6, 3.0, strength * 0.35)):
        c.setFillColor(Color(0.06, 0.09, 0.16, alpha=alpha))
        c.roundRect(
            x - grow / 2,
            y - offset - grow / 2,
            width + grow,
            height + grow,
            radius + grow / 2,
            stroke=0,
            fill=1,
        )


def _draw_pen_logo(c, x: float, y: float, size: float) -> None:
    """橙色渐变圆角方块 + 白色铅笔图案。"""
    from reportlab.lib.colors import HexColor

    c.saveState()
    path = c.beginPath()
    path.roundRect(x, y, size, size, size * 0.27)
    c.clipPath(path, stroke=0, fill=0)
    try:
        c.linearGradient(x, y + size, x + size, y, [HexColor("#f59e0b"), HexColor("#fbbf24")])
    except Exception:  # noqa: BLE001
        c.setFillColor(HexColor("#f59e0b"))
        c.rect(x, y, size, size, stroke=0, fill=1)
    c.restoreState()

    length = size * 0.74
    thick = size * 0.2
    cap_len = size * 0.22
    gap = size * 0.045
    tip_len = size * 0.14

    c.saveState()
    c.translate(x + size / 2, y + size / 2)
    c.rotate(-45)
    c.setFillColor(HexColor("#ffffff"))
    left = -length / 2
    c.roundRect(left, -thick / 2, cap_len, thick, thick * 0.36, stroke=0, fill=1)
    body_x = left + cap_len + gap
    body_len = length - cap_len - gap - tip_len - gap
    c.roundRect(body_x, -thick / 2, body_len, thick, thick * 0.18, stroke=0, fill=1)
    tip_x = body_x + body_len + gap
    tip = c.beginPath()
    tip.moveTo(tip_x, -thick / 2)
    tip.lineTo(tip_x, thick / 2)
    tip.lineTo(tip_x + tip_len, 0)
    tip.close()
    c.drawPath(tip, stroke=0, fill=1)
    c.restoreState()


# ---------------------------------------------------------------------------
# 极简 Markdown 解析
# ---------------------------------------------------------------------------

_INLINE_BOLD = re.compile(r"\*\*(.+?)\*\*")


def _escape_xml(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _inline(text: str) -> str:
    escaped = _escape_xml(text)
    escaped = _INLINE_BOLD.sub(r'<font color="#1e3a8a"><b>\1</b></font>', escaped)
    return escaped.replace("\\\\|", "|")


def _split_table_row(line: str) -> list[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|"):
        body = body[:-1]
    cells = re.split(r"(?<!\\)\|", body)
    return [cell.replace("\\|", "|").strip() for cell in cells]


def _is_table_separator(line: str) -> bool:
    stripped = line.strip()
    if not stripped.startswith("|"):
        return False
    return all(
        re.fullmatch(r":?-{2,}:?", cell.strip() or "-")
        for cell in _split_table_row(stripped)
    )


def _join_lines(lines: list[str]) -> str:
    result = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if result and re.match(r"[\u4e00-\u9fff]", line[0]):
            result += line
        elif result:
            result += " " + line
        else:
            result = line
    return result


class _Styles:
    def __init__(self, compact: bool = False):
        from reportlab.lib.styles import ParagraphStyle

        base = dict(fontName=_font(), wordWrap="CJK", textColor="#334155")
        # 紧凑版式给创新模式的精批单用：读后续写要求印进 1 页 A4
        if compact:
            spec = {
                "title": (17, 24), "h2": (12.5, 19), "body": (9.1, 14.4), "small": (8.2, 12.4),
                "cell": (8.2, 12.4), "tag": (8.2, 11.6), "quote": (9, 14.6), "code": (7.8, 11.6),
            }
        else:
            spec = {
                "title": (20, 28), "h2": (14, 22), "body": (10.5, 18.5), "small": (9, 14),
                "cell": (8.8, 13.6), "tag": (9, 13), "quote": (10, 17), "code": (8.5, 13),
            }
        self.title = ParagraphStyle(
            "EssayTitle", fontSize=spec["title"][0], leading=spec["title"][1], spaceAfter=10, alignment=1,
            fontName=_font("bold"), textColor="#1e3a8a",
        )
        self.h2 = ParagraphStyle(
            "EssayH2", fontSize=spec["h2"][0], leading=spec["h2"][1],
            spaceBefore=9 if compact else 14, spaceAfter=4,
            fontName=_font("bold"), textColor="#1e293b",
        )
        self.body = ParagraphStyle(
            "EssayBody", fontSize=spec["body"][0], leading=spec["body"][1],
            spaceAfter=2 if compact else 5, **base
        )
        self.small = ParagraphStyle(
            "EssaySmall", fontSize=spec["small"][0], leading=spec["small"][1],
            **{**base, "textColor": "#64748b"}
        )
        self.cell = ParagraphStyle("EssayCell", fontSize=spec["cell"][0], leading=spec["cell"][1], **base)
        self.cell_head = ParagraphStyle(
            "EssayCellHead", fontSize=spec["cell"][0] + 0.2, leading=spec["cell"][1],
            fontName=_font("bold"), wordWrap="CJK", textColor="#ffffff",
        )
        self.cell_phrase = ParagraphStyle(
            "EssayCellPhrase", fontSize=spec["cell"][0], leading=spec["cell"][1], wordWrap="CJK",
            fontName=_font(), textColor="#dc2626", backColor="#f1f5f9",
        )
        self.tag = ParagraphStyle(
            "EssayTag", fontSize=spec["tag"][0], leading=spec["tag"][1],
            fontName=_font("bold"), wordWrap="CJK", textColor="#ffffff",
        )
        self.quote = ParagraphStyle(
            "EssayQuote", fontSize=spec["quote"][0], leading=spec["quote"][1], leftIndent=12,
            textColor="#475569", fontName=_font(), wordWrap="CJK", backColor="#fffbeb", borderPadding=6,
        )
        self.code = ParagraphStyle(
            "EssayCode", fontSize=spec["code"][0], leading=spec["code"][1], fontName=_font(),
            wordWrap="CJK", textColor="#334155", leftIndent=8, backColor="#f1f5f9", borderPadding=6,
        )


class _ReportHeader(_Flowable):
    """报告抬头：深蓝渐变 + 橙色品牌标 + 标题/副标题 + 半透明信息条 + 橙色底边。"""

    LOGO = 34
    HEIGHT = 118
    BORDER = 2.25

    def __init__(self, title: str, subtitle: str = "", meta_items: list[tuple[str, str]] | None = None):
        super().__init__()
        self.title = title or ""
        self.subtitle = subtitle or ""
        self.meta_items = [item for item in (meta_items or []) if item[1]]
        self.height = self.HEIGHT

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return availWidth, self.height

    def draw(self):
        from reportlab.lib.colors import Color, HexColor
        from reportlab.pdfbase.pdfmetrics import stringWidth

        c = self.canv
        width = getattr(self, "width", 511) or 511
        top = self.height

        # 深蓝渐变底（135°）+ 右下角装饰圆
        c.saveState()
        path = c.beginPath()
        path.rect(0, 0, width, top)
        c.clipPath(path, stroke=0, fill=0)
        try:
            c.linearGradient(
                0, top, width, 0,
                [HexColor("#0f172a"), HexColor("#1e3a8a"), HexColor("#2563eb")],
                positions=[0, 0.45, 1],
            )
        except Exception:  # noqa: BLE001
            c.setFillColor(HexColor("#1e3a8a"))
            c.rect(0, 0, width, top, stroke=0, fill=1)
        c.setFillColor(Color(0.96, 0.62, 0.04, alpha=0.08))
        c.circle(width - 28, 6, 82, stroke=0, fill=1)
        c.restoreState()

        # 橙色底边
        c.setFillColor(HexColor("#f59e0b"))
        c.rect(0, 0, width, self.BORDER, stroke=0, fill=1)

        # 橙色品牌标（铅笔图案）
        logo_x = 20
        logo_y = top - 20 - self.LOGO
        _draw_pen_logo(c, logo_x, logo_y, self.LOGO)

        # 标题与副标题
        text_x = logo_x + self.LOGO + 14
        title_size = 18
        while title_size > 12 and stringWidth(self.title, _font("bold"), title_size) > width - text_x - 16:
            title_size -= 0.5
        c.setFillColor(HexColor("#ffffff"))
        c.setFont(_font("bold"), title_size)
        c.drawString(text_x, top - 42, self.title)

        if self.subtitle:
            c.setFillColor(Color(1, 1, 1, alpha=0.85))
            c.setFont(_font(), 8.5)
            c.drawString(text_x, top - 60, self.subtitle)

        # 半透明信息条
        if self.meta_items:
            bar_x, bar_y, bar_w, bar_h = 20, 14, width - 40, 30
            c.setFillColor(Color(1, 1, 1, alpha=0.10))
            c.roundRect(bar_x, bar_y, bar_w, bar_h, 6, stroke=0, fill=1)

            slot = bar_w / len(self.meta_items)
            for index, (label, value) in enumerate(self.meta_items):
                if index:
                    c.setFillColor(Color(1, 1, 1, alpha=0.25))
                    c.rect(bar_x + index * slot, bar_y + 6, 0.75, bar_h - 12, stroke=0, fill=1)
                x = bar_x + index * slot + 14
                c.setFillColor(Color(1, 1, 1, alpha=0.7))
                c.setFont(_font(), 7.5)
                c.drawString(x, bar_y + 11, label)
                label_width = stringWidth(label, _font(), 7.5)
                c.setFillColor(HexColor("#fde68a"))
                c.setFont(_font("bold"), 9)
                c.drawString(x + label_width + 6, bar_y + 10.5, value)


class _TitleBlock(_Flowable):
    """居中大标题 + 副标题 + 橙色短下划线。"""

    def __init__(self, title: str, subtitle: str = ""):
        super().__init__()
        self.title = title or ""
        self.subtitle = subtitle or ""

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return availWidth, 62

    def draw(self):
        from reportlab.lib.colors import HexColor
        from reportlab.pdfbase.pdfmetrics import stringWidth

        c = self.canv
        width = getattr(self, "width", 511) or 511

        size = 19
        while size > 13 and stringWidth(self.title, _font("bold"), size) > width - 20:
            size -= 0.5
        c.setFillColor(HexColor("#1e3a8a"))
        c.setFont(_font("bold"), size)
        c.drawCentredString(width / 2, 36, self.title)

        if self.subtitle:
            c.setFillColor(HexColor("#1e3a8a"))
            c.setFont(_font("bold"), 10)
            c.drawCentredString(width / 2, 17, self.subtitle)

        c.setFillColor(HexColor("#f59e0b"))
        c.rect(width / 2 - 22, 7, 44, 2.5, stroke=0, fill=1)


class _SectionHeading(_Flowable):
    """章节标题：浅灰渐变底条 + 蓝色衬线编号 + 橙色竖条 + 粗体标题。"""

    HEIGHT = 32
    SHADOW = 3

    def __init__(self, number: int, title: str):
        super().__init__()
        self.number = number
        self.title = title or ""

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return availWidth, self.HEIGHT + self.SHADOW

    def draw(self):
        from reportlab.lib.colors import HexColor
        from reportlab.pdfbase.pdfmetrics import stringWidth

        c = self.canv
        width = getattr(self, "width", 511) or 511
        height = self.HEIGHT
        y = self.SHADOW

        _soft_shadow(c, 0, y, width, height, 8)

        c.saveState()
        path = c.beginPath()
        path.roundRect(0, y, width, height, 8)
        c.clipPath(path, stroke=0, fill=0)
        try:
            c.linearGradient(0, y, width, y, [HexColor("#f1f5f9"), HexColor("#f8fafc")])
        except Exception:  # noqa: BLE001
            c.setFillColor(HexColor("#f1f5f9"))
            c.rect(0, y, width, height, stroke=0, fill=1)
        c.restoreState()

        number = f"{self.number:02d}"
        number_font = _serif_bold()
        c.setFillColor(HexColor("#2563eb"))
        c.setFont(number_font, 20)
        c.drawString(11, y + height / 2 - 7, number)

        bar_x = 11 + stringWidth(number, number_font, 20) + 5
        bar_y = y + (height - 18) / 2
        c.saveState()
        bar_path = c.beginPath()
        bar_path.rect(bar_x, bar_y, 1.6, 18)
        c.clipPath(bar_path, stroke=0, fill=0)
        try:
            c.linearGradient(0, bar_y + 18, 0, bar_y, [HexColor("#f59e0b"), HexColor("#fbbf24")])
        except Exception:  # noqa: BLE001
            c.setFillColor(HexColor("#f59e0b"))
            c.rect(bar_x, bar_y, 1.6, 18, stroke=0, fill=1)
        c.restoreState()

        text_x = bar_x + 9.6
        size = 14
        while size > 10 and stringWidth(self.title, _font("bold"), size) > width - text_x - 10:
            size -= 0.5
        c.setFillColor(HexColor("#1e293b"))
        c.setFont(_font("bold"), size)
        c.drawString(text_x, y + height / 2 - size * 0.35, self.title)


class _SubHeading(_Flowable):
    """小节标题：浅蓝底条 + 左侧蓝色竖条 + 蓝色粗体文字。"""

    HEIGHT = 26
    SHADOW = 3

    def __init__(self, text: str):
        super().__init__()
        self.text = text or ""

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return availWidth, self.HEIGHT + self.SHADOW

    def draw(self):
        from reportlab.lib.colors import HexColor
        from reportlab.pdfbase.pdfmetrics import stringWidth

        c = self.canv
        width = getattr(self, "width", 511) or 511
        height = self.HEIGHT
        y = self.SHADOW

        _soft_shadow(c, 0, y, width, height, 6)

        c.saveState()
        path = c.beginPath()
        path.roundRect(0, y, width, height, 6)
        c.clipPath(path, stroke=0, fill=0)
        c.setFillColor(HexColor("#eff6ff"))
        c.rect(0, y, width, height, stroke=0, fill=1)
        c.setFillColor(HexColor("#3b82f6"))
        c.rect(0, y, 3, height, stroke=0, fill=1)
        c.restoreState()

        size = 12
        while size > 9 and stringWidth(self.text, _font("bold"), size) > width - 26:
            size -= 0.5
        c.setFillColor(HexColor("#1e40af"))
        c.setFont(_font("bold"), size)
        c.drawString(14, y + height / 2 - size * 0.35, self.text)



_SECTION_PREFIX = re.compile(
    r"^\s*(?:[一二三四五六七八九十]+、|\([一二三四五六七八九十]+\)|（[一二三四五六七八九十]+）|\d+[.、])\s*"
)
_SUB_PREFIX = re.compile(
    r"^\s*(?:\([一二三四五六七八九十]+\)|（[一二三四五六七八九十]+）|\d+(?:\.\d+)?[.、]?)\s*"
)


def _strip_section_prefix(title: str) -> str:
    """去掉「一、」「（一）」「1.」这类前缀，编号由渲染层统一生成。"""
    return _SECTION_PREFIX.sub("", str(title or "")).strip() or str(title or "").strip()


def _strip_sub_prefix(title: str) -> str:
    return _SUB_PREFIX.sub("", str(title or "")).strip() or str(title or "").strip()


# 错误分组段落：**语法**（3 处等 3 处）：原句“…”，应改为“…”
_ERROR_GROUP = re.compile(r"^\*\*(.+?)\*\*\s*[（(]([^）)]*)[）)]\s*[：:]\s*(.*)$", re.S)
_ORIGINAL_QUOTE = re.compile(r"(原句\s*[“\"])([^”\"]+)([”\"])")
_CORRECTED_QUOTE = re.compile(r"((?:应)?改为\s*[“\"])([^”\"]+)([”\"])")


def _colorize(text: str) -> str:
    """把「原句“…”」「应改为“…”」渲染成红字浅底，与参考报告的短语样式一致。"""
    markup = _inline(text)
    markup = _ORIGINAL_QUOTE.sub(r'<span color="#dc2626" backcolor="#f1f5f9">\1\2\3</span>', markup)
    markup = _CORRECTED_QUOTE.sub(r'<span color="#dc2626" backcolor="#f1f5f9">\1\2\3</span>', markup)
    return markup


def _tag_flowable(text: str, styles, max_width: float = 500):
    """深蓝胶囊标签，用于错误类型小标题（宽度随文字自适应，左对齐）。"""
    from reportlab.lib import colors
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Paragraph, Table, TableStyle

    text_width = stringWidth(text, _font("bold"), 9)
    width = min(max_width, text_width + 18)
    table = Table([[Paragraph(_escape_xml(text), styles.tag)]], colWidths=[width])
    table.hAlign = "LEFT"
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#1e3a8a")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return table


def _cell_style(header: str, styles):
    """按表头语义给单元格配色：英文短语列红字浅底，说明列用正文灰。"""
    head = str(header or "")
    phrase_words = (
        "原句", "原文", "典型错句", "写错的词", "错词", "原表达",
        "改正", "精修", "润色后", "正确拼写", "修改建议", "正确",
    )
    if any(word in head for word in phrase_words):
        return styles.cell_phrase
    return styles.cell


def _gradient_header_table():
    """返回表头行带深蓝→亮蓝渐变背景的 Table 子类。"""
    from reportlab.platypus import Table

    class _GradientHeaderTable(Table):
        def draw(self):
            from reportlab.lib.colors import HexColor

            c = self.canv
            col_widths = getattr(self, "_colWidths", None)
            row_heights = getattr(self, "_rowHeights", None)
            if col_widths and row_heights:
                header_height = row_heights[0]
                y = sum(row_heights[1:])
                x = 0.0
                for col_width in col_widths:
                    c.saveState()
                    path = c.beginPath()
                    path.rect(x, y, col_width, header_height)
                    c.clipPath(path, stroke=0, fill=0)
                    try:
                        c.linearGradient(
                            x, y + header_height, x + col_width, y,
                            [HexColor("#1e3a8a"), HexColor("#2563eb")],
                        )
                    except Exception:  # noqa: BLE001
                        c.setFillColor(HexColor("#1e3a8a"))
                        c.rect(x, y, col_width, header_height, stroke=0, fill=1)
                    c.restoreState()
                    x += col_width
            super().draw()

    return _GradientHeaderTable


def _build_story(markdown_text: str, subtitle: str = "", compact: bool = False):
    from reportlab.platypus import HRFlowable, Paragraph, Preformatted, Spacer, TableStyle
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    styles = _Styles(compact=compact)
    tight = 0.65 if compact else 1.0
    story: list = []
    section_no = 0
    sub_no = 0
    lines = str(markdown_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    index = 0
    available_width = 210 * mm - 84

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if not stripped:
            index += 1
            continue

        if stripped.startswith("```"):
            index += 1
            code_lines = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code_lines.append(lines[index])
                index += 1
            index += 1
            story.append(Preformatted("\n".join(code_lines), styles.code, maxLineLength=110))
            story.append(Spacer(1, 6))
            continue

        heading_match = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            raw_title = heading_match.group(2).strip()
            if level == 1:
                story.append(_TitleBlock(_strip_section_prefix(raw_title), subtitle))
                story.append(Spacer(1, 12 * tight))
            elif level == 2:
                section_no += 1
                sub_no = 0
                story.append(_SectionHeading(section_no, _strip_section_prefix(raw_title)))
                story.append(Spacer(1, 9 * tight))
            else:
                sub_no += 1
                title = _strip_sub_prefix(raw_title)
                prefix = f"{section_no}.{sub_no} " if section_no else ""
                story.append(_SubHeading(_INLINE_BOLD.sub(r"\1", prefix + title)))
                story.append(Spacer(1, 6 * tight))
            index += 1
            continue

        if re.fullmatch(r"-{3,}|\*{3,}", stripped):
            story.append(Spacer(1, 4))
            story.append(HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#cbd5e1")))
            story.append(Spacer(1, 6))
            index += 1
            continue

        if stripped.startswith("|"):
            table_lines = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                table_lines.append(lines[index].strip())
                index += 1
            rows = []
            for row_line in table_lines:
                if _is_table_separator(row_line):
                    continue
                rows.append(_split_table_row(row_line))
            if rows:
                columns = max(len(row) for row in rows)
                rows = [row + [""] * (columns - len(row)) for row in rows]
                widths = _column_widths(columns, available_width, rows[0])
                headers = rows[0]
                data = []
                for row_index, row in enumerate(rows):
                    if row_index == 0:
                        data.append([Paragraph(_inline(cell), styles.cell_head) for cell in row])
                    else:
                        data.append(
                            [
                                Paragraph(
                                    _inline(cell),
                                    _cell_style(headers[col] if col < len(headers) else "", styles),
                                )
                                for col, cell in enumerate(row)
                            ]
                        )
                table = _gradient_header_table()(data, colWidths=widths, repeatRows=1, splitInRow=0)
                table.setStyle(
                    TableStyle(
                        [
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
                            ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor("#cbd5e1")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LEFTPADDING", (0, 0), (-1, -1), 5),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                            ("TOPPADDING", (0, 0), (-1, -1), 4),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                        ]
                    )
                )
                story.append(table)
                story.append(Spacer(1, 8))
            continue

        if stripped.startswith("- ") or stripped.startswith("* "):
            bullets = []
            while index < len(lines) and lines[index].strip().startswith(("- ", "* ")):
                bullets.append(lines[index].strip()[2:].strip())
                index += 1
            for bullet in bullets:
                story.append(
                    Paragraph(f'<font color="#2563eb">•</font> {_colorize(bullet)}', styles.body)
                )
            story.append(Spacer(1, 4))
            continue

        if re.match(r"^\d+[.、)]\s+", stripped):
            items = []
            while index < len(lines) and re.match(r"^\d+[.、)]\s+", lines[index].strip()):
                text = re.sub(r"^\d+[.、)]\s+", "", lines[index].strip())
                items.append(text)
                index += 1
            for number, item in enumerate(items, start=1):
                story.append(
                    Paragraph(
                        f'<font color="#f59e0b"><b>{number}.</b></font> {_colorize(item)}',
                        styles.body,
                    )
                )
            story.append(Spacer(1, 4))
            continue

        if stripped.startswith(">"):
            quote_lines = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote_lines.append(lines[index].strip().lstrip(">").strip())
                index += 1
            story.append(Paragraph(_inline(" ".join(quote_lines)), styles.quote))
            story.append(Spacer(1, 6))
            continue

        paragraph_lines = []
        while index < len(lines):
            candidate = lines[index].strip()
            if (
                not candidate
                or candidate.startswith(("#", "|", "```", ">"))
                or candidate.startswith(("- ", "* "))
                or re.match(r"^\d+[.、)]\s+", candidate)
                or re.fullmatch(r"-{3,}|\*{3,}", candidate)
            ):
                break
            paragraph_lines.append(candidate)
            index += 1
        text = _join_lines(paragraph_lines)
        if text:
            group = _ERROR_GROUP.match(text)
            if group and re.search(r"[处人]", group.group(2)):
                label = group.group(1).strip()
                count = group.group(2).strip()
                body = group.group(3).strip()
                story.append(_tag_flowable(f"{label} · {count}", styles, available_width))
                story.append(Spacer(1, 5))
                if body:
                    story.append(Paragraph(_colorize(body), styles.body))
                story.append(Spacer(1, 8))
            else:
                story.append(Paragraph(_colorize(text), styles.body))
                story.append(Spacer(1, 2))
        else:
            # 防御：任何未被识别的行都必须前进，避免死循环
            index += 1

    return story


def _column_widths(columns: int, available: float, headers=None) -> list[float]:
    """按表头语义分配列宽：评语/说明类列更宽，类型/得分类列更窄。"""
    heads = [str(h or "").strip() for h in (headers or [])]

    def has(*words):
        return any(word in "".join(heads) for word in words)

    if columns == 4 and has("学生姓名"):
        # 学案「典型错句」表：姓名窄，错句与修改建议要足够宽
        ratios = [0.13, 0.31, 0.31, 0.25]
    elif columns == 3 and has("写错的词", "正确拼写"):
        ratios = [0.16, 0.42, 0.42]
    elif columns == 3 and has("维度"):
        ratios = [0.17, 0.13, 0.70]
    elif columns == 3 and has("原句", "精修"):
        ratios = [0.27, 0.31, 0.42]
    elif columns == 4 and has("原文", "修改"):
        ratios = [0.26, 0.27, 0.11, 0.36]
    elif columns == 2 and has("得分"):
        ratios = [0.56, 0.44]
    else:
        ratios = {
            1: [1.0],
            2: [0.42, 0.58],
            3: [0.26, 0.34, 0.40],
            4: [0.26, 0.26, 0.14, 0.34],
            5: [0.22, 0.18, 0.18, 0.18, 0.24],
        }.get(columns) or [1.0 / columns] * columns
    total = sum(ratios)
    return [available * ratio / total for ratio in ratios]


# ---------------------------------------------------------------------------
# 创新模式精批单版式：信息卡 / 红框 / 追问 / 锦囊胶囊 / 重写任务 + 手写横线
# ---------------------------------------------------------------------------


class _SheetStyles:
    """精批单专用样式：比常规报告更轻、留白更多，学生向。

    ``tier`` 是排版收紧层级：0 常规、1 收紧、2/3 再收紧（配合 :func:`_trim_sheet` 压文案），
    用来在内容偏多时守住双面两页 A4。
    """

    def __init__(self, tier: int = 0):
        from reportlab.lib.styles import ParagraphStyle

        dense = tier >= 1
        ultra = tier >= 2
        base = dict(fontName=_font(), wordWrap="CJK", textColor="#334155")
        if ultra:
            body_size, body_leading = (7.7, 11.0)
            lead_size, lead_leading = (7.9, 11.2)
            small_size, small_leading = (7.1, 10.0)
        else:
            body_size, body_leading = (8.2, 12.0) if dense else (9.2, 14.2)
            lead_size, lead_leading = (8.4, 12.2) if dense else (9.4, 14.4)
            small_size, small_leading = (7.5, 10.8) if dense else (8.4, 12.6)
        self.body = ParagraphStyle("SheetBody", fontSize=body_size, leading=body_leading, **base)
        self.lead = ParagraphStyle(
            "SheetLead", fontSize=lead_size, leading=lead_leading, fontName=_font("bold"),
            wordWrap="CJK", textColor="#0f172a",
        )
        self.note = ParagraphStyle(
            "SheetNote", fontSize=small_size, leading=small_leading, **{**base, "textColor": "#64748b"}
        )
        self.num = ParagraphStyle(
            "SheetNum", fontSize=body_size, leading=body_leading, fontName=_font("bold"),
            wordWrap="CJK", textColor="#2563eb",
        )
        self.num_red = ParagraphStyle(
            "SheetNumRed", fontSize=body_size, leading=body_leading, fontName=_font("bold"),
            wordWrap="CJK", textColor="#dc2626",
        )
        self.num_amber = ParagraphStyle(
            "SheetNumAmber", fontSize=body_size, leading=body_leading, fontName=_font("bold"),
            wordWrap="CJK", textColor="#b45309",
        )
        self.cell = ParagraphStyle("SheetCell", fontSize=small_size, leading=small_leading, **base)
        self.cell_orig = ParagraphStyle(
            "SheetCellOrig", fontSize=small_size, leading=small_leading, fontName=_font(),
            wordWrap="CJK", textColor="#b91c1c",
        )
        self.cell_head = ParagraphStyle(
            "SheetCellHead", fontSize=small_size, leading=small_leading, fontName=_font("bold"),
            wordWrap="CJK", textColor="#1e3a8a",
        )
        self.dim_head = ParagraphStyle(
            "SheetDimHead", fontSize=small_size, leading=small_leading, fontName=_font("bold"),
            wordWrap="CJK", textColor="#0f172a",
        )
        self.dim_head_white = ParagraphStyle(
            "SheetDimHeadWhite", fontSize=small_size, leading=small_leading, fontName=_font("bold"),
            wordWrap="CJK", textColor="#ffffff",
        )
        self.sub_head = ParagraphStyle(
            "SheetSubHead", fontSize=body_size, leading=body_leading, fontName=_font("bold"),
            wordWrap="CJK", textColor="#1e3a8a", spaceBefore=2,
        )
        self.chip = ParagraphStyle("SheetChip", fontSize=small_size, leading=small_leading, **base)


class _SheetHeading(_Flowable):
    """精批单章节标题：蓝色编号方块 + 深色标题 + 细底线（不铺整条灰底）。"""

    def __init__(self, number: int, title: str, height: float = 18):
        super().__init__()
        self.number = number
        self.title = title or ""
        self.height = height

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return availWidth, self.height

    def draw(self):
        from reportlab.lib.colors import HexColor
        from reportlab.pdfbase.pdfmetrics import stringWidth

        c = self.canv
        width = getattr(self, "width", 511) or 511
        top = self.height

        c.setFillColor(HexColor("#2563eb"))
        c.roundRect(0, top - 15.5, 15, 15, 3.5, stroke=0, fill=1)
        c.setFillColor(HexColor("#ffffff"))
        c.setFont(_font("bold"), 8.5)
        c.drawCentredString(7.5, top - 10.9, str(self.number))

        size = 11.5 if self.height >= 18 else 11
        while size > 9 and stringWidth(self.title, _font("bold"), size) > width - 26:
            size -= 0.5
        c.setFillColor(HexColor("#0f172a"))
        c.setFont(_font("bold"), size)
        c.drawString(22, top - 12.0, self.title)

        c.setStrokeColor(HexColor("#e2e8f0"))
        c.setLineWidth(0.6)
        c.line(0, 0.8, width, 0.8)


_GUIDE_OFFSET = 2.5 * 72 / 25.4  # 衡水体辅助线：距底线 2.5mm ≈ 7.09pt


class _WriteLines(_Flowable):
    """手写区：每行一条实线底线 + 上方 2.5mm 虚线辅助线（1cm 行距时启用），可带灰色小标签。"""

    def __init__(self, lines: int = 4, gap: float = 16, label: str = "", guide: bool = True):
        super().__init__()
        self.lines = max(1, int(lines))
        self.gap = gap
        self.label = label or ""
        self.guide = bool(guide) and gap >= 20
        self.height = self.lines * gap

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return availWidth, self.height

    def draw(self):
        from reportlab.lib.colors import HexColor

        c = self.canv
        width = getattr(self, "width", 511) or 511
        for index in range(self.lines):
            base_y = self.height - (index + 1) * self.gap + 3
            c.setStrokeColor(HexColor("#cbd5e1"))
            c.setLineWidth(0.6)
            c.setDash()
            c.line(0, base_y, width, base_y)
            if self.guide:
                c.setStrokeColor(HexColor("#e2e8f0"))
                c.setDash(2, 2)
                c.line(0, base_y + _GUIDE_OFFSET, width, base_y + _GUIDE_OFFSET)
                c.setDash()
        if self.label:
            c.setFillColor(HexColor("#64748b"))
            c.setFont(_font(), 8)
            c.drawString(0, self.height - self.gap + (3 + _GUIDE_OFFSET if self.guide else 6), self.label)


_ASCII_RUN = re.compile(r"[A-Za-z][A-Za-z0-9'’\-\s,\.?!:;()]*[A-Za-z0-9\.\?!]|[A-Za-z]")


def _inline_en(text: str) -> str:
    """中文说明里的英文片段统一成深蓝色，层次更清楚（先切段再转义，不破坏 XML 实体）。"""
    source = str(text or "")
    parts: list[str] = []
    last = 0
    for match in _ASCII_RUN.finditer(source):
        parts.append(_escape_xml(source[last:match.start()]))
        parts.append(f'<font color="#1e3a8a">{_escape_xml(match.group())}</font>')
        last = match.end()
    parts.append(_escape_xml(source[last:]))
    return "".join(parts)


_FIX_MODE_LABELS = {"fill": "填空", "strike": "划掉错误项", "rewrite": "整句改写"}


def _fix_exercise_markup(item: dict) -> str:
    """硬伤「当场订正」的练习行：学生端只给练习，标准答案留给教师留存。"""
    mode = str(item.get("fix_mode") or "rewrite")
    label = _FIX_MODE_LABELS.get(mode, "整句改写")
    head = f'<font color="#64748b">当场订正（{label}）</font>'
    if mode == "fill" and item.get("fix_blank"):
        return head + _inline_en(item["fix_blank"])
    if mode == "strike" and item.get("original"):
        return head + f'<font color="#b91c1c">{_inline_en(item["original"])}</font>'
    return head


def _sheet_card(flowables: list, width: float, *, fill: str, border: str, bar: str = "",
                bar_width: float = 3, pad: tuple[float, float] = (11, 9)):
    """圆角感信息卡：浅底 + 细边框，可带一条左侧色条。"""
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle

    style = [
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(fill)),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor(border)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]
    if bar:
        table = Table([["", flowables]], colWidths=[bar_width, width - bar_width])
        style.append(("BACKGROUND", (0, 0), (0, -1), colors.HexColor(bar)))
        column = 1
    else:
        table = Table([[flowables]], colWidths=[width])
        column = 0
    style.extend(
        [
            ("LEFTPADDING", (column, 0), (column, -1), pad[0]),
            ("RIGHTPADDING", (column, 0), (column, -1), pad[0]),
            ("TOPPADDING", (column, 0), (column, -1), pad[1]),
            ("BOTTOMPADDING", (column, 0), (column, -1), pad[1]),
        ]
    )
    table.setStyle(TableStyle(style))
    return table


def _sheet_numbered(rows: list[tuple[str, str]], width: float, number_style, body_style,
                    number_width: float = 18, gap: float = 4):
    """「编号 + 正文」两列小表：编号列固定宽，行与行之间留一点空隙。

    正文一列传的是已渲染好的标记文本（见 :func:`_inline_en`），这里只转义编号。
    """
    from reportlab.platypus import Paragraph, Table, TableStyle

    data = [
        [Paragraph(_escape_xml(number), number_style), Paragraph(text, body_style)]
        for number, text in rows
    ]
    table = Table(data, colWidths=[number_width, width - number_width])
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), gap),
    ]
    table.setStyle(TableStyle(style))
    return table


def _sheet_chip(item: dict, width: float, styles, pad: float = 4) -> object:
    """语料锦囊胶囊：浅蓝底 + 英文词块深蓝加粗 + 灰色释义。"""
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    expression = _escape_xml(item.get("expression") or "")
    meaning = _escape_xml(item.get("meaning") or "")
    markup = f'<font color="#1e3a8a"><b>{expression}</b></font>'
    if meaning:
        markup += f'<font color="#64748b">（{meaning}）</font>'
    chip = Table([[Paragraph(markup, styles.chip)]], colWidths=[width])
    chip.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eff6ff")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#dbeafe")),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), pad),
                ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return chip


# 超长内容压缩：tier 2 起按字段限长，tier 3 再收紧一档并减少手写行数
_TRIM_LIMITS: dict[int, dict[str, int]] = {
    2: {
        "reason": 30, "quote": 56, "praise": 24, "original": 90, "hint": 36,
        "explain": 32, "fix": 60, "fix_blank": 60, "slot": 18, "option": 38,
        "stem": 60, "target": 56, "constraint": 20, "ai_boundary": 48,
        "teacher_tag": 12, "teacher_verdict": 56, "teacher_alert": 76, "review_target": 26,
    },
    3: {
        "reason": 22, "quote": 40, "praise": 18, "original": 64, "hint": 26,
        "explain": 24, "fix": 44, "fix_blank": 44, "slot": 14, "option": 28,
        "stem": 44, "target": 40, "constraint": 15, "ai_boundary": 36,
        "teacher_tag": 10, "teacher_verdict": 40, "teacher_alert": 56, "review_target": 20,
    },
}


def _trim_sheet(sheet: dict, tier: int) -> dict:
    """内容超长时压缩文案与手写行数。

    只影响 PDF 排版，不改 ``report["sheet"]`` 原始数据——前端预览与 Markdown 仍显示完整内容。
    """
    limits = _TRIM_LIMITS.get(tier)
    if not limits:
        return sheet

    def cut(value, key: str) -> str:
        text = str(value or "")
        limit = limits.get(key)
        return truncate(text, limit) if limit and len(text) > limit else text

    trimmed = copy.deepcopy(sheet)
    for item in trimmed.get("dimensions") or []:
        item["reason"] = cut(item.get("reason"), "reason")
    for item in trimmed.get("highlights") or []:
        item["quote"] = cut(item.get("quote"), "quote")
        item["praise"] = cut(item.get("praise"), "praise")
    for item in trimmed.get("fixes_a") or []:
        item["original"] = cut(item.get("original"), "original")
        item["hint"] = cut(item.get("hint"), "hint")
        for chunk in item.get("chunks") or []:
            chunk["slot"] = cut(chunk.get("slot"), "slot")
            for option in chunk.get("options") or []:
                option["text"] = cut(option.get("text"), "option")
    for item in trimmed.get("fixes_b") or []:
        item["original"] = cut(item.get("original"), "original")
        item["explain"] = cut(item.get("explain"), "explain")
        item["fix"] = cut(item.get("fix"), "fix")
        item["fix_blank"] = cut(item.get("fix_blank"), "fix_blank")
    drill = trimmed.get("drill") or {}
    drill["stem"] = cut(drill.get("stem"), "stem")
    trimmed["ai_boundary"] = cut(trimmed.get("ai_boundary"), "ai_boundary")
    task = trimmed.get("task") or {}
    task["target"] = cut(task.get("target"), "target")
    task["constraints"] = [cut(item, "constraint") for item in task.get("constraints") or []]
    trimmed["teacher_tags"] = [cut(item, "teacher_tag") for item in trimmed.get("teacher_tags") or []]
    trimmed["teacher_verdict"] = cut(trimmed.get("teacher_verdict"), "teacher_verdict")
    trimmed["teacher_alert"] = cut(trimmed.get("teacher_alert"), "teacher_alert")
    trimmed["review_targets"] = [cut(item, "review_target") for item in trimmed.get("review_targets") or []]
    if tier >= 3:
        drill["lines"] = 1
        trimmed["write_lines"] = min(int(trimmed.get("write_lines") or 3), 2)
    return trimmed


def _build_sheet_story(sheet: dict, width: float, tier: int = 0) -> list:
    """把结构化精批单排成双面两页 A4 版式；内容全部来自 ``report["sheet"]``。

    第 1 页：一、整体评价与亮点 → 二、高考评分对照表 → 三、A 本阶段重点修改；
    第 2 页：三、B 用词与语法硬伤（续）→ 四、2 分钟语境迁移小练 → 五、给 AI 挑刺与手写重写 → 教师留存。
    ``tier`` 是收紧层级：0 常规、1 收紧、2/3 再收紧并压缩文案，用来守住两页。
    """
    from reportlab.lib import colors
    from reportlab.platypus import CondPageBreak, KeepTogether, PageBreak, Paragraph, Spacer, Table, TableStyle

    sheet = _trim_sheet(sheet, tier)
    styles = _SheetStyles(tier=tier)
    if tier >= 2:
        card_pad, head_height, head_gap = (8, 4.5), 14, 2
        block_gap, table_pad, line_gap, write_gap = 3, 2.5, 12, 24
    elif tier == 1:
        card_pad, head_height, head_gap = (9, 5.5), 15, 2.5
        block_gap, table_pad, line_gap, write_gap = 3.5, 3, 13, 25.5
    else:
        card_pad, head_height, head_gap = (11, 9), 18, 4
        block_gap, table_pad, line_gap, write_gap = 6, 5, 16, 28.3  # 1cm 行距：衡水体辅助线
    chip_pad = 3 if tier >= 1 else 4
    story: list = []
    section = 0

    def heading_flowables(title: str, number: int | None = None) -> list:
        nonlocal section
        if number is None:
            section += 1
            number = section
        return [_SheetHeading(number, title, head_height), Spacer(1, head_gap)]

    def heading(title: str, number: int | None = None) -> None:
        story.extend(heading_flowables(title, number))

    def close(gap: float | None = None) -> None:
        story.append(Spacer(1, block_gap if gap is None else gap * (0.75 if tier >= 1 else 1)))

    # ---- 一、整体评价与亮点 ----
    score = sheet.get("score")
    heading("整体评价与亮点")
    inner: list = []
    if score is not None:
        head = (
            f'<font color="#64748b">档次与得分 </font><font color="#0f172a"><b>{_escape_xml(sheet.get("band") or "")}</b></font>'
            f'<font color="#64748b">（实考 {int(score)} / {int(sheet.get("max_score") or 0)} 分）</font>'
        )
        if sheet.get("level"):
            level_text = _escape_xml(sheet["level"])
            if sheet.get("level_note"):
                level_text += f' · {_escape_xml(sheet["level_note"])}'
            head += f'　<font color="#64748b">当前水平轨道 </font><font color="#b45309"><b>{level_text}</b></font>'
        inner.append(Paragraph(head, styles.lead))
        inner.append(Spacer(1, 2))
    review_targets = sheet.get("review_targets") or []
    review_text = f"复查记录：首次记录，已记下下次盯紧的 {len(review_targets)} 个点" if review_targets else "复查记录：首次记录"
    inner.append(Paragraph(f'<font color="#64748b">{_escape_xml(review_text)}</font>', styles.note))
    highlights = sheet.get("highlights") or []
    if highlights:
        inner.append(Spacer(1, 3))
        inner.append(Paragraph('<font color="#64748b">写得好的地方</font>', styles.note))
        for index, item in enumerate(highlights, start=1):
            quote = str(item.get("quote") or "").strip()
            praise = str(item.get("praise") or "").strip()
            text = f'<font color="#1e3a8a">{index}. </font>'
            if quote:
                text += f'<font color="#0f172a">“{_inline_en(quote)}”</font> '
            text += _inline_en(praise)
            inner.append(Paragraph(text, styles.body))
    if sheet.get("handwriting_tip"):
        inner.append(Spacer(1, 2))
        inner.append(Paragraph(f'<font color="#64748b">卷面提醒 </font>{_inline_en(sheet["handwriting_tip"])}', styles.body))
    handwriting = sheet.get("handwriting") or {}
    if handwriting:
        from .report import handwriting_line

        hw_line = handwriting_line(handwriting)
        if hw_line:
            inner.append(Spacer(1, 2))
            inner.append(
                Paragraph(f'<font color="#64748b">卷面评估（衡水体） </font>{_escape_xml(hw_line)}', styles.note)
            )
    story.append(_sheet_card(inner, width, fill="#f8fafc", border="#e2e8f0", bar="#2563eb", pad=card_pad))
    close()

    # ---- 二、高考评分对照表（黄底项为本阶段练习重点） ----
    dimensions = sheet.get("dimensions") or []
    if dimensions:
        heading("高考评分对照表（黄底项为本阶段练习重点）")
        data = [
            [
                Paragraph(_escape_xml(head), styles.dim_head_white)
                for head in ("高考评分项", "审题与写作要求", "参考分", "老师评语")
            ]
        ]
        focus_rows = []
        for index, item in enumerate(dimensions, start=1):
            name = f"{index}. {item.get('name') or ''}"
            if item.get("focus"):
                name += "（重点）"
                focus_rows.append(index)
            data.append(
                [
                    Paragraph(_escape_xml(name), styles.cell),
                    Paragraph(_escape_xml(item.get("requirement") or ""), styles.cell),
                    Paragraph(_escape_xml(f"{item.get('score')} / {item.get('max')} 分"), styles.cell),
                    Paragraph(_inline_en(item.get("reason") or ""), styles.cell),
                ]
            )
        widths = [width * ratio for ratio in (0.26, 0.20, 0.12, 0.42)]
        table = Table(data, colWidths=widths, repeatRows=1)
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), table_pad),
            ("BOTTOMPADDING", (0, 0), (-1, -1), table_pad),
        ]
        for row in focus_rows:
            style.append(("BACKGROUND", (0, row), (-1, row), colors.HexColor("#fef9c3")))
        table.setStyle(TableStyle(style))
        story.append(table)
        close()

    # ---- 三、重点修改清单（A 点拨与选择 / B 硬伤当场订正） ----
    fixes_a = sheet.get("fixes_a") or []
    fixes_b = sheet.get("fixes_b") or []
    if fixes_a or fixes_b:
        heading("重点修改清单（先自己判断，再动笔）")
        fixes_number = section
        if fixes_a:
            story.append(Paragraph(f"A. 本阶段重点修改（{len(fixes_a)} 处 · 点拨与选择）", styles.sub_head))
            story.append(Spacer(1, 3))
            for index, item in enumerate(fixes_a, start=1):
                rows = []
                head = f'<font color="#b91c1c">{_inline_en(item.get("original") or "")}</font>'
                if item.get("tag"):
                    head += f'　<font color="#b45309"><b>{_escape_xml(item["tag"])}</b></font>'
                rows.append((str(index), head))
                if item.get("hint"):
                    rows.append(("", f'<font color="#64748b">想一想 </font>{_inline_en(item["hint"])}'))
                for chunk in item.get("chunks") or []:
                    options = []
                    for position, option in enumerate(chunk.get("options") or []):
                        label_text = option.get("label") or ("进阶" if position else "")
                        label = f'（{_escape_xml(label_text)}）' if label_text else ""
                        options.append(f'<font color="#1e3a8a">{_inline_en(option.get("text") or "")}</font>{label}')
                    rows.append(
                        ("", f'<font color="#64748b">【替 {_escape_xml(chunk.get("slot") or "")}】</font>'
                             + "　或　".join(options))
                    )
                rows.append(
                    ("", '<font color="#334155">我的决定：□ 采纳　□ 改一改再用　□ 保留原句'
                         '（理由：________________________）</font>')
                )
                story.append(
                    _sheet_card(
                        [_sheet_numbered(rows, width - 3 - card_pad[0] * 2 - 18, styles.num, styles.body, number_width=18, gap=3)],
                        width,
                        fill="#eff6ff",
                        border="#bfdbfe",
                        bar="#2563eb",
                        pad=card_pad,
                    )
                )
                story.append(Spacer(1, 3 if tier >= 1 else 4))
        # B 部分固定排在第 2 页：学案按双面两页排版，第 1 页到 A 清单为止
        story.append(PageBreak())
        heading("重点修改清单（续）", number=fixes_number)
        if fixes_b:
            story.append(Paragraph(f"B. 用词与语法硬伤（{len(fixes_b)} 处 · 直接指出 + 当场订正）", styles.sub_head))
            story.append(Spacer(1, 3))
            for offset, item in enumerate(fixes_b):
                number = str(len(fixes_a) + offset + 1)
                rows = []
                head = f'<font color="#b91c1c">{_inline_en(item.get("original") or "")}</font>'
                if item.get("tag"):
                    head += f'　<font color="#b45309"><b>{_escape_xml(item["tag"])}</b></font>'
                rows.append((number, head))
                if item.get("explain"):
                    rows.append(("", f'<font color="#64748b">直接指出 </font>{_inline_en(item["explain"])}'))
                rows.append(("", _fix_exercise_markup(item)))
                card_items = [
                    _sheet_numbered(
                        rows, width - 3 - card_pad[0] * 2 - 18, styles.num_red, styles.body,
                        number_width=18, gap=3,
                    )
                ]
                # 最紧的一档不再单独给订正横线（练习行本身已留出书写空间）
                if tier < 3:
                    card_items.append(_WriteLines(1, gap=line_gap, label="订正"))
                story.append(
                    _sheet_card(
                        card_items,
                        width,
                        fill="#fef2f2",
                        border="#fecaca",
                        bar="#dc2626",
                        pad=card_pad,
                    )
                )
                story.append(Spacer(1, 3 if tier >= 1 else 4))
        else:
            story.append(Paragraph("B. 用词与语法硬伤：无明显硬伤。", styles.sub_head))
        close()

    # ---- 四、2 分钟语境迁移小练 ----
    drill = sheet.get("drill") or {}
    if drill.get("stem"):
        story.append(CondPageBreak(write_gap * 2 + 70))
        block = heading_flowables("2 分钟语境迁移小练")
        block.append(Paragraph(_inline_en(drill["stem"]), styles.body))
        block.append(Spacer(1, 2))
        block.append(_WriteLines(int(drill.get("lines") or 2), gap=write_gap, label="作答"))
        story.append(KeepTogether(block))
        close()

    # ---- 五、给 AI 挑刺 & 5 分钟无 AI 手写重写 ----
    task = sheet.get("task") or {}
    heading("给 AI 挑刺 & 5 分钟无 AI 手写重写")
    tail: list = []
    ai_boundary = sheet.get("ai_boundary") or ""
    boundary_text = _inline_en(ai_boundary) if ai_boundary else "本次无"
    tail.append(Paragraph(f'<font color="#1e3a8a">1. </font>拿不准的地方（请和老师、同桌商量）：{boundary_text}', styles.body))
    tail.append(Spacer(1, 2))
    tail.append(
        Paragraph(
            '<font color="#1e3a8a">2. </font>给 AI 挑刺：我觉得上面 AI 有 1 条修改意见不够准确，或者没理解我的原意，它是：',
            styles.body,
        )
    )
    tail.append(_WriteLines(1, gap=write_gap))
    tail.append(Spacer(1, 2))
    if task.get("target") or task.get("constraints"):
        tail.append(
            Paragraph(
                '<font color="#1e3a8a">3. </font>5 分钟无 AI 手写重写（行距 1cm，虚线为衡水体辅助线）：'
                + _inline_en(task.get("target") or ""),
                styles.body,
            )
        )
        for index, constraint in enumerate(task.get("constraints") or [], start=1):
            tail.append(Paragraph(f'　　<font color="#b45309">{index}</font> {_inline_en(constraint)}', styles.note))
        line_count = int(sheet.get("write_lines") or 3)
        tail.append(_WriteLines(line_count, gap=write_gap, label="重写区（手写）"))
    tail.append(_WriteLines(1, gap=write_gap, label="教师批注"))
    story.append(KeepTogether(tail))

    # ---- 教师留存（浅灰小框，发给学生时可沿虚线裁去） ----
    tags = sheet.get("teacher_tags") or []
    verdict = sheet.get("teacher_verdict") or ""
    alert = sheet.get("teacher_alert") or ""
    answer_key = [
        f"{index}. {_inline_en(item.get('fix') or '')}"
        for index, item in enumerate(fixes_b, start=len(fixes_a) + 1)
        if item.get("fix")
    ]
    if tags or verdict or alert or review_targets or answer_key:
        inner = [
            Paragraph(
                '<font color="#64748b">教师留存 · 下次批改复查提醒（发给学生时可沿虚线折叠或裁去）</font>', styles.body
            )
        ]
        if tags:
            inner.append(Paragraph("共性问题归类：" + "　".join(_inline_en(tag) for tag in tags), styles.body))
        if verdict:
            inner.append(Paragraph("判档核对：" + _inline_en(verdict), styles.body))
        if alert:
            inner.append(Paragraph("面批提醒：" + _inline_en(alert), styles.body))
        if review_targets:
            inner.append(Paragraph("下次复查要点：" + "；".join(_inline_en(item) for item in review_targets), styles.body))
        if answer_key:
            inner.append(
                Paragraph('<font color="#64748b">硬伤订正参考答案 </font>' + "　".join(answer_key), styles.note)
            )
        box = Table([[inner]], colWidths=[width])
        box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#94a3b8"), 0, (3, 3)),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), card_pad[0]),
                    ("RIGHTPADDING", (0, 0), (-1, -1), card_pad[0]),
                    ("TOPPADDING", (0, 0), (-1, -1), card_pad[1]),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), card_pad[1]),
                ]
            )
        )
        story.append(Spacer(1, 4 if tier >= 1 else 5))
        story.append(box)
    return story


def _has_h1(markdown_text: str) -> bool:
    return any(line.strip().startswith("# ") for line in str(markdown_text or "").split("\n"))


def _pdf_page_count(path: str) -> int:
    """数出已生成 PDF 的页数（用于「第 N 页 / 共 M 页」页脚）；失败时返回 0。"""
    try:
        from pypdf import PdfReader

        return len(PdfReader(path).pages)
    except Exception:  # noqa: BLE001 - 页脚总数只是锦上添花，失败就退回单页码
        return 0


def render_pdf(
    markdown_text: str,
    output_path: str,
    title: str = "",
    banner: dict | None = None,
    compact: bool = False,
    title_block: bool = True,
    sheet: dict | None = None,
) -> str:
    """把 Markdown 渲染为 PDF 文件，返回绝对路径。

    ``banner`` 支持：
    - ``title`` / ``subtitle``：抬头里的主标题与副标题；
    - ``meta_items``：信息条条目，形如 ``[("学生", "李莹"), ...]``；
    - ``title_subtitle``：居中大标题下方的小字（默认空）。
    Markdown 里的第一个一级标题会渲染成居中大标题块，不再被丢弃。
    ``compact`` 收紧字号与行距（创新模式精批单用），``title_block=False`` 时不再补居中标题块。
    ``sheet`` 给定时改用创新模式精批单版式，正文不再解析 Markdown。
    """
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Spacer
    except ImportError as exc:
        raise PDFError("缺少 reportlab 依赖，无法生成 PDF") from exc

    _register_fonts()
    target = os.path.abspath(output_path)
    directory = ensure_dir(os.path.dirname(target))
    # 先写同目录临时文件再原子替换：下载方永远读不到写了一半的 PDF
    handle, temp_path = tempfile.mkstemp(prefix=".essay-", suffix=".tmp", dir=directory)
    os.close(handle)

    def _make_story(tier: int = 0) -> list:
        if sheet:
            story = _build_sheet_story(sheet, A4[0] - 84, tier=tier)
        else:
            story = _build_story(
                markdown_text, subtitle=(banner or {}).get("title_subtitle", ""), compact=compact
            )
        if banner:
            meta_items = banner.get("meta_items")
            if not meta_items and banner.get("meta"):
                meta_items = [("", str(banner["meta"]))]
            story.insert(
                0,
                _ReportHeader(
                    banner.get("title") or title,
                    banner.get("subtitle", ""),
                    meta_items,
                ),
            )
            story.insert(1, Spacer(1, 6 if compact else 14))
            if title_block and not sheet and not _has_h1(markdown_text):
                # 学案正文通常没有一级标题，补一个居中标题块，保持与学生报告一致的版式
                story.insert(
                    2, _TitleBlock(banner.get("title") or title, banner.get("title_subtitle", ""))
                )
                story.insert(3, Spacer(1, 12))
        if not story:
            from reportlab.platypus import Paragraph

            story = [Paragraph(_inline(title or "批改报告"), _Styles().title)]
        return story

    def _make_footer(total_pages: int | None = None):
        def _footer(canvas, doc):
            from reportlab.lib.colors import HexColor
            from reportlab.pdfbase.pdfmetrics import stringWidth

            canvas.saveState()
            width = A4[0]
            canvas.setStrokeColor(HexColor("#f59e0b"))
            canvas.setLineWidth(1.5)
            canvas.line(42, 40, width - 42, 40)

            canvas.setFillColor(HexColor("#64748b"))
            canvas.setFont(_font(), 8)
            canvas.drawString(42, 25.5, APP_NAME)

            canvas.setFont(_font(), 7)
            canvas.drawString((width - stringWidth(CREDIT_LINE, _font(), 7)) / 2, 26, CREDIT_LINE)

            prefix, number = "第 ", str(doc.page)
            suffix = f" 页 / 共 {total_pages} 页" if total_pages else " 页"
            prefix_width = stringWidth(prefix, _font(), 8)
            number_width = stringWidth(number, _font("bold"), 8)
            suffix_width = stringWidth(suffix, _font(), 8)
            x = width - 42 - (prefix_width + number_width + suffix_width)
            canvas.setFont(_font(), 8)
            canvas.drawString(x, 25.5, prefix)
            canvas.setFillColor(HexColor("#f59e0b"))
            canvas.setFont(_font("bold"), 8)
            canvas.drawString(x + prefix_width, 25.5, number)
            canvas.setFillColor(HexColor("#64748b"))
            canvas.setFont(_font(), 8)
            canvas.drawString(x + prefix_width + number_width, 25.5, suffix)
            canvas.restoreState()

        return _footer

    def _build(path: str, total_pages: int | None = None, tier: int = 0) -> None:
        document = SimpleDocTemplate(
            path,
            pagesize=A4,
            leftMargin=42,
            rightMargin=42,
            topMargin=32 if compact else 44,
            bottomMargin=38 if compact else 46,
            title=title or "批改报告",
            author=APP_NAME,
        )
        footer = _make_footer(total_pages)
        document.build(_make_story(tier), onFirstPage=footer, onLaterPages=footer)

    try:
        if sheet:
            # 精批单是双面两页版式：从常规版开始逐级收紧（收紧排版 → 压缩文案 → 减少手写行），
            # 排到两页以内为止，最后带着「第 N 页 / 共 M 页」再排一次
            total, tier = 0, 0
            for tier in (0, 1, 2, 3):
                _build(temp_path, None, tier)
                total = _pdf_page_count(temp_path)
                if total and total <= 2:
                    break
            _build(temp_path, total or None, tier)
        else:
            _build(temp_path)
        os.replace(temp_path, target)
    except Exception as exc:  # noqa: BLE001
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise PDFError(f"PDF 生成失败：{exc}") from exc

    return target


def _month_day() -> str:
    return _dt.datetime.now().strftime("%m%d")


def today_str() -> str:
    """报告信息条里显示的日期（YYYY-MM-DD）。"""
    return _dt.datetime.now().strftime("%Y-%m-%d")


def _unique_path(directory: str, base: str, extension: str = ".pdf") -> str:
    """原子占位：并发批改撞到同名文件时自动让出 _2、_3…，互不覆盖。"""
    candidate = os.path.join(directory, f"{base}{extension}")
    counter = 2
    while True:
        try:
            with open(candidate, "x"):
                pass
            return candidate
        except FileExistsError:
            candidate = os.path.join(directory, f"{base}_{counter}{extension}")
            counter += 1


def _discard_reserved(path: str) -> None:
    """渲染失败时清掉占位留下的空文件，避免输出目录里留下 0 字节 PDF。"""
    try:
        if os.path.isfile(path) and os.path.getsize(path) == 0:
            os.remove(path)
    except OSError:
        pass


def save_report_pdf(
    markdown_text: str,
    student_name: str,
    essay_type: str,
    rubric_name: str = "",
    innovative: bool = False,
    sheet: dict | None = None,
) -> tuple[str, str]:
    """保存到 ``res/{MMDD 作文类型}/{姓名}_{MMDD}_{HHMMSS}.pdf``。

    返回 ``(绝对路径, 相对输出目录的路径)``；相对路径统一用 ``/``。
    创新模式（精批单）文件名带「精批单」，抬头换成 AfL 指导单，正文用 ``sheet`` 版式。
    """
    day = _month_day()
    folder_name = f"{day} {essay_type}"
    directory = ensure_dir(os.path.join(OUTPUT_DIR, folder_name))
    stamp = _dt.datetime.now().strftime("%H%M%S")
    name = safe_filename(student_name, "未命名")
    base = f"{name}_订正单_{day}_{stamp}" if innovative else f"{name}_{day}_{stamp}"
    absolute = _unique_path(directory, base)
    meta_items = [("学生", student_name or "未命名"), ("类型", essay_type)]
    if innovative:
        meta_items.append(("模式", "创新模式"))
    elif rubric_name:
        meta_items.append(("评分标准", rubric_name))
    meta_items.append(("日期", _dt.datetime.now().strftime("%Y-%m-%d")))
    if innovative:
        title = f"{student_name}的{essay_type}订正单"
        class_name = str(sheet.get("class_name") or "") if sheet else ""
        student_text = f"{student_name or '未命名'} · {class_name}" if class_name else (student_name or "未命名")
        meta_items = [("学生", student_text)]
        if sheet and sheet.get("score") is not None:
            meta_items.append(("实考得分", f"{int(sheet['score'])} / {int(sheet.get('max_score') or 0)} 分"))
        if sheet and sheet.get("focus"):
            meta_items.append(("本阶段练习重点", str(sheet["focus"])[:14]))
        exam_title = str(sheet.get("exam_title") or "") if sheet else ""
        score_scale = f"{int(sheet.get('max_score') or 0) if sheet else 15} 分制"
        subtitle = f"{exam_title[:26]} · {score_scale}" if exam_title else f"{score_scale} · AI 批改与订正"
        banner = {
            "title": f"{student_name} · {essay_type}订正单",
            "subtitle": subtitle,
            "title_subtitle": f"高中英语{'应用文' if essay_type == '小作文' else '读后续写'}写作批改与订正单",
            "meta_items": meta_items,
        }
    else:
        title = f"{student_name}的{essay_type}批改报告"
        banner = {
            "title": f"{student_name}作文批改报告",
            "subtitle": "英语作文 AI 智能批改 · Writing Grading",
            "title_subtitle": "英语作文批改报告",
            "meta_items": meta_items,
        }
    try:
        render_pdf(
            markdown_text,
            absolute,
            title=title,
            banner=banner,
            compact=innovative,
            title_block=not innovative,
            sheet=sheet if innovative else None,
        )
    except Exception:
        _discard_reserved(absolute)
        raise
    relative = os.path.relpath(absolute, OUTPUT_DIR).replace(os.sep, "/")
    return absolute, relative


def save_teacher_pdf(
    markdown_text: str,
    essay_type: str,
    banner: dict | None = None,
) -> tuple[str, str]:
    day = _month_day()
    folder_name = f"{day} 教师学案"
    directory = ensure_dir(os.path.join(OUTPUT_DIR, folder_name))
    stamp = _dt.datetime.now().strftime("%H%M%S")
    base = f"{essay_type}教师学案_{day}_{stamp}"
    absolute = _unique_path(directory, base)
    if banner is None:
        banner = {
            "title": f"{essay_type}教师学案",
            "subtitle": "英语作文 AI 智能批改 · Teacher Handout",
            "title_subtitle": "班级讲评学案",
            "meta_items": [
                ("类型", essay_type),
                ("日期", _dt.datetime.now().strftime("%Y-%m-%d")),
            ],
        }
    try:
        render_pdf(
            markdown_text,
            absolute,
            title=f"{essay_type}教师学案",
            banner=banner,
        )
    except Exception:
        _discard_reserved(absolute)
        raise
    relative = os.path.relpath(absolute, OUTPUT_DIR).replace(os.sep, "/")
    return absolute, relative
