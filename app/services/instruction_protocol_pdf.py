"""Генерация PDF «Unterweisungsprotokoll» (reportlab)."""

from __future__ import annotations

import io
from datetime import date, datetime
from typing import Sequence


def build_protocol_pdf(
    *,
    fahrer_name: str,
    fahrer_lastname: str,
    birth_date: date | None,
    signed_at: datetime,
    items: Sequence[dict],
    signature_png: bytes | None,
) -> bytes:
    """
    items: [{"instruction_name", "version", "viewed": bool}, ...]
    Возвращает PDF как bytes.
    """
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        Image,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title="Unterweisungsprotokoll",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ProtoTitle",
        parent=styles["Heading1"],
        alignment=TA_CENTER,
        fontSize=16,
        spaceAfter=8,
    )
    meta_style = ParagraphStyle(
        "ProtoMeta",
        parent=styles["Normal"],
        fontSize=11,
        leading=15,
        alignment=TA_LEFT,
        spaceAfter=4,
    )
    note_style = ParagraphStyle(
        "ProtoNote",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#444444"),
        spaceBefore=10,
        spaceAfter=8,
    )

    story = []
    story.append(Paragraph("Unterweisungsprotokoll", title_style))
    story.append(Paragraph("Nachweis der Kenntnisnahme von Fahrer-Anweisungen", meta_style))
    story.append(Spacer(1, 8))

    birth_str = birth_date.strftime("%d.%m.%Y") if birth_date else "—"
    signed_str = signed_at.strftime("%d.%m.%Y, %H:%M")
    story.append(Paragraph(f"<b>Fahrer:</b> {fahrer_lastname}, {fahrer_name}", meta_style))
    story.append(Paragraph(f"<b>Geburtsdatum:</b> {birth_str}", meta_style))
    story.append(Paragraph(f"<b>Unterschrieben am:</b> {signed_str}", meta_style))
    story.append(Spacer(1, 12))

    story.append(
        Paragraph(
            "Der Fahrer bestätigt mit seiner Unterschrift, dass die unten aufgeführten "
            "Anweisungen wie angegeben gesehen oder nicht gesehen wurden.",
            note_style,
        )
    )

    header = ["Nr.", "Anweisung", "Version", "Status"]
    rows = [header]
    for i, item in enumerate(items, start=1):
        status = "gesehen" if item.get("viewed") else "nicht gesehen"
        name = str(item.get("instruction_name") or "")
        version = str(item.get("version") or "")
        rows.append([str(i), name, version, status])

    table = Table(rows, colWidths=[12 * mm, 95 * mm, 25 * mm, 35 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a5f")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cccccc")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f7fa")]),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 20))

    story.append(Paragraph("<b>Unterschrift des Fahrers:</b>", meta_style))
    story.append(Spacer(1, 6))

    if signature_png:
        try:
            img = Image(io.BytesIO(signature_png))
            # Сохраняем пропорции в рамках ~70×28 mm
            max_w, max_h = 70 * mm, 28 * mm
            iw, ih = float(img.imageWidth), float(img.imageHeight)
            scale = min(max_w / iw, max_h / ih) if iw and ih else 1.0
            img.drawWidth = iw * scale
            img.drawHeight = ih * scale
            story.append(img)
        except Exception:
            story.append(Paragraph("(Unterschrift konnte nicht eingebettet werden)", note_style))
    else:
        story.append(Paragraph("(keine Unterschrift)", note_style))

    story.append(Spacer(1, 16))
    story.append(
        Paragraph(
            "Dieses Protokoll wurde digital im Portus Dashboard erstellt und gespeichert.",
            note_style,
        )
    )

    doc.build(story)
    return buffer.getvalue()
