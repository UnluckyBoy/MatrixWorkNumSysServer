"""工号申请表 PDF 归档生成。"""

import os
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from configs.config import PREFERRED_FONT_PATH

_FONT_NAME = None
_PREFERRED_FONT_NAME = "HarmonyOS-SC"

# 表格布局：(左侧标签, 左侧字段, 右侧标签, 右侧字段)
FIELDS = [
    ("姓名", "name", "性别", "gender"),
    ("身份证号", "id_card", "联系电话", "phone"),
    ("申请科室", "department", "岗位/职务", "position"),
    ("职称", "title", "学历", "education"),
    ("执业证书编号", "license_no", "电子邮箱", "email"),
    ("申请编号", "app_no", "签署日期", "sign_date"),
]


def _register_chinese_font() -> str:
    global _FONT_NAME
    if _FONT_NAME:
        return _FONT_NAME

    # 1. 首选项目自带的 HarmonyOS Sans SC 字体
    if PREFERRED_FONT_PATH.is_file():
        try:
            pdfmetrics.registerFont(TTFont(_PREFERRED_FONT_NAME, str(PREFERRED_FONT_PATH)))
            _FONT_NAME = _PREFERRED_FONT_NAME
            return _FONT_NAME
        except Exception:
            pass

    # 2. 回退到系统自带中文字体
    candidates = [
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for index, candidate in enumerate(candidates):
        if not os.path.exists(candidate):
            continue
        try:
            font_name = f"CJK-{index}"
            pdfmetrics.registerFont(TTFont(font_name, candidate))
            _FONT_NAME = font_name
            return _FONT_NAME
        except Exception:
            continue

    # 3. 最后使用 ReportLab 内置中文字体兜底
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        _FONT_NAME = "STSong-Light"
        return _FONT_NAME
    except Exception:
        pass

    raise RuntimeError("未找到可用的中文字体，无法生成 PDF 归档文件")


def _build_styles(font: str):
    return {
        "title": ParagraphStyle(
            "title", fontName=font, fontSize=18, leading=26,
            alignment=1, textColor=colors.HexColor("#1F3B63"), spaceAfter=2,
        ),
        "subtitle": ParagraphStyle(
            "subtitle", fontName=font, fontSize=9, leading=14,
            alignment=1, textColor=colors.HexColor("#8494A6"), spaceAfter=2,
        ),
        "label": ParagraphStyle(
            "label", fontName=font, fontSize=9.5, leading=14,
            textColor=colors.HexColor("#334155"),
        ),
        "value": ParagraphStyle(
            "value", fontName=font, fontSize=9.5, leading=14,
            textColor=colors.HexColor("#111827"),
        ),
        "section": ParagraphStyle(
            "section", fontName=font, fontSize=11, leading=18,
            textColor=colors.HexColor("#1F3B63"), spaceAfter=3,
        ),
        "body": ParagraphStyle(
            "body", fontName=font, fontSize=9.5, leading=17,
            textColor=colors.HexColor("#374151"), firstLineIndent=19,
        ),
        "sign": ParagraphStyle(
            "sign", fontName=font, fontSize=10, leading=22,
            textColor=colors.HexColor("#374151"),
        ),
        "sign_label": ParagraphStyle(
            "sign_label", fontName=font, fontSize=9.5, leading=14,
            textColor=colors.HexColor("#374151"),
        ),
    }


def _display(value) -> str:
    if value is None or value == "":
        return "—"
    return escape(str(value))


def _signature_block(label: str, image_path: str, styles) -> object:
    """生成单个签名栏：有签名图片则嵌入图片，否则保留下划线占位。"""
    if image_path and os.path.isfile(image_path):
        try:
            image = Image(image_path)
            max_width, max_height = 48 * mm, 18 * mm
            scale = min(max_width / image.imageWidth, max_height / image.imageHeight)
            image.drawWidth = image.imageWidth * scale
            image.drawHeight = image.imageHeight * scale

            block = Table(
                [[Paragraph(escape(label) + "：", styles["sign_label"]), image]],
                colWidths=[30 * mm, max_width],
                hAlign="LEFT",
            )
            block.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ]))
            return block
        except Exception:
            pass

    return Paragraph(f"{label}：________________________", styles["sign"])


def _date_line(sign_date: str) -> str:
    parts = (sign_date or "").split("-")
    if len(parts) == 3 and all(parts):
        return f"日　　期：{parts[0]} 年 {parts[1]} 月 {parts[2]} 日"
    return "日　　期：________ 年 ______ 月 ______ 日"


def generate_pdf(record: dict, output_path: Path) -> Path:
    """根据申请记录生成 PDF，返回生成的文件路径。"""
    font = _register_chinese_font()
    styles = _build_styles(font)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    app_no = record.get("app_no", "")
    created_at = record.get("created_at", "")

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=22 * mm, rightMargin=22 * mm,
        topMargin=18 * mm, bottomMargin=20 * mm,
        title=f"医疗机构工号申请表 {app_no}",
        author="医疗机构人事管理",
        subject="工号申请归档",
    )

    rows = []
    for left_label, left_key, right_label, right_key in FIELDS:
        rows.append([
            Paragraph(escape(left_label), styles["label"]),
            Paragraph(_display(record.get(left_key)), styles["value"]),
            Paragraph(escape(right_label), styles["label"]),
            Paragraph(_display(record.get(right_key)), styles["value"]),
        ])

    table = Table(
        rows,
        colWidths=[28 * mm, 55 * mm, 28 * mm, 55 * mm],
        hAlign="LEFT",
    )
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B9C6D4")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EEF3F8")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#EEF3F8")),
        ("BACKGROUND", (1, 0), (1, -1), colors.white),
        ("BACKGROUND", (3, 0), (3, -1), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))

    signature_row = Table(
        [[
            _signature_block("申请人签名", record.get("applicant_signature_path", ""), styles),
            _signature_block("科室负责人签名", record.get("dept_signature_path", ""), styles),
        ]],
        colWidths=[83 * mm, 83 * mm],
        hAlign="LEFT",
    )
    signature_row.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    story = [
        Paragraph("医疗机构工号申请表", styles["title"]),
        Paragraph("STAFF ID APPLICATION FORM · 系统自动生成并归档", styles["subtitle"]),
        Spacer(1, 6 * mm),
        table,
        Spacer(1, 7 * mm),
        Paragraph("申请人声明", styles["section"]),
        Paragraph(
            "本人郑重声明：以上填写信息真实、准确、完整。如有隐瞒或虚假，"
            "本人愿承担由此产生的一切责任，并接受医疗机构相关管理规定。",
            styles["body"],
        ),
        Spacer(1, 12 * mm),
        signature_row,
        Spacer(1, 6 * mm),
        Paragraph(_date_line(record.get("sign_date", "")), styles["sign"]),
    ]

    def draw_footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont(font, 8)
        canvas.setFillColor(colors.HexColor("#7A8899"))
        canvas.setStrokeColor(colors.HexColor("#D9E2EC"))
        canvas.line(22 * mm, 15 * mm, A4[0] - 22 * mm, 15 * mm)
        canvas.drawString(22 * mm, 10 * mm, f"申请编号：{app_no}    生成时间：{created_at}")
        canvas.drawRightString(A4[0] - 22 * mm, 10 * mm, "第 1 页 / 共 1 页")
        canvas.restoreState()

    doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return output_path


def generate_event_pdf(record: dict, output_path: Path) -> Path:
    """根据事件单记录生成 PDF，返回生成的文件路径。"""
    font = _register_chinese_font()
    styles = _build_styles(font)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    event_no = record.get("event_no", "")
    created_at = record.get("created_at", "")
    remark = _display(record.get("remark")).replace("\n", "<br/>")

    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=22 * mm, rightMargin=22 * mm,
        topMargin=18 * mm, bottomMargin=20 * mm,
        title=f"医疗机构事件单申请表 {event_no}",
        author="医疗机构人事管理",
        subject="事件单归档",
    )

    rows = [
        [
            Paragraph("事件单编号", styles["label"]),
            Paragraph(_display(event_no), styles["value"]),
            Paragraph("申请日期", styles["label"]),
            Paragraph(_display(record.get("apply_date")), styles["value"]),
        ],
        [
            Paragraph("申请人姓名", styles["label"]),
            Paragraph(_display(record.get("name")), styles["value"]),
            Paragraph("联系电话", styles["label"]),
            Paragraph(_display(record.get("phone")), styles["value"]),
        ],
        [
            Paragraph("申请科室", styles["label"]),
            Paragraph(_display(record.get("department")), styles["value"]),
            Paragraph("状态", styles["label"]),
            Paragraph(_display(record.get("status")), styles["value"]),
        ],
        [
            Paragraph("备注说明", styles["label"]),
            Paragraph(remark, styles["value"]),
            Paragraph("", styles["value"]),
            Paragraph("", styles["value"]),
        ],
    ]

    table = Table(
        rows,
        colWidths=[28 * mm, 55 * mm, 28 * mm, 55 * mm],
        hAlign="LEFT",
    )
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#B9C6D4")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#EEF3F8")),
        ("BACKGROUND", (2, 0), (2, 2), colors.HexColor("#EEF3F8")),
        ("BACKGROUND", (1, 0), (1, -1), colors.white),
        ("BACKGROUND", (3, 0), (3, 2), colors.white),
        ("SPAN", (1, 3), (3, 3)),
        ("BACKGROUND", (1, 3), (3, 3), colors.white),
        ("VALIGN", (0, 0), (-1, 2), "MIDDLE"),
        ("VALIGN", (0, 3), (-1, 3), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))

    signature_row = Table(
        [[
            _signature_block("申请人签名", record.get("applicant_signature_path", ""), styles),
            _signature_block("科室负责人签名", record.get("dept_signature_path", ""), styles),
        ]],
        colWidths=[83 * mm, 83 * mm],
        hAlign="LEFT",
    )
    signature_row.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))

    story = [
        Paragraph("医疗机构事件单申请表", styles["title"]),
        Paragraph("EVENT APPLICATION FORM · 系统自动生成并归档", styles["subtitle"]),
        Spacer(1, 6 * mm),
        table,
        Spacer(1, 7 * mm),
        Paragraph("申请人声明", styles["section"]),
        Paragraph(
            "本人确认以上信息及备注说明真实、准确、完整，并同意按医疗机构相关规定处理本次申请。",
            styles["body"],
        ),
        Spacer(1, 12 * mm),
        signature_row,
        Spacer(1, 6 * mm),
        Paragraph(_date_line(record.get("apply_date", "")), styles["sign"]),
    ]

    def draw_footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont(font, 8)
        canvas.setFillColor(colors.HexColor("#7A8899"))
        canvas.setStrokeColor(colors.HexColor("#D9E2EC"))
        canvas.line(22 * mm, 15 * mm, A4[0] - 22 * mm, 15 * mm)
        canvas.drawString(22 * mm, 10 * mm, f"事件单编号：{event_no}    生成时间：{created_at}")
        canvas.drawRightString(A4[0] - 22 * mm, 10 * mm, "第 1 页 / 共 1 页")
        canvas.restoreState()

    doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return output_path
