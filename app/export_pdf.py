"""Schreibt das Dokumentmodell aus summary.py als PDF (reportlab)."""
import os
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
_fonts = None


def _register_fonts():
    """Arial aus Windows (Umlaute, Sonderzeichen); ohne die Dateien Helvetica."""
    global _fonts
    if _fonts:
        return _fonts
    try:
        for name, file in (("Doc", "arial.ttf"), ("Doc-Bold", "arialbd.ttf"), ("Doc-Italic", "ariali.ttf")):
            pdfmetrics.registerFont(TTFont(name, str(_FONT_DIR / file)))
        _fonts = ("Doc", "Doc-Bold", "Doc-Italic")
    except Exception:
        _fonts = ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique")
    return _fonts


class _NumberedCanvas(canvas.Canvas):
    """Zeichnet 'Seite x von n', dafuer wird die Seitenzahl erst am Ende bekannt."""

    footer_text = ""
    font = "Helvetica"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self.setFont(self.font, 8)
            self.setFillColor(colors.HexColor("#666666"))
            self.drawString(2 * cm, 1.2 * cm, self.footer_text)
            self.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Seite {self._pageNumber} von {total}")
            super().showPage()
        super().save()


def _text(value):
    return escape(str(value or "")).replace("\n", "<br/>")


def render(model, path):
    regular, bold, italic = _register_fonts()
    style = lambda name, **kw: ParagraphStyle(name, fontName=kw.pop("fontName", regular), **kw)
    title = style("title", fontName=bold, fontSize=18, leading=22, spaceAfter=4)
    meta = style("meta", fontSize=10, leading=13, textColor=colors.HexColor("#444444"))
    h1 = style("h1", fontName=bold, fontSize=13, leading=16, spaceBefore=14, spaceAfter=5, keepWithNext=1)
    h2 = style("h2", fontName=bold, fontSize=10.5, leading=13, spaceBefore=8, spaceAfter=3, keepWithNext=1)
    body = style("body", fontSize=10, leading=14, alignment=TA_LEFT, spaceAfter=4)
    cell = style("cell", fontSize=8.5, leading=10.5)
    head = style("head", fontName=bold, fontSize=8.5, leading=10.5, textColor=colors.white)
    note = style("note", fontName=italic, fontSize=8, leading=10, textColor=colors.HexColor("#666666"), spaceBefore=10)

    width = A4[0] - 4 * cm

    def cell_paragraph(value):
        if isinstance(value, dict):
            return Paragraph(f'<a href="{escape(value["link"], {chr(34): "&quot;"})}" color="#1a56b0"><u>{_text(value["text"])}</u></a>', cell)
        return Paragraph(_text(value), cell)

    story = [Paragraph(_text(model["titel"]), title)]
    if model.get("patient"):
        story.append(Paragraph(_text(f"Patient: {model['patient']}"), meta))
    story.append(Paragraph(_text(f"Erstellt am {model['erstellt']}"), meta))

    for block in model["bloecke"]:
        kind = block["typ"]
        if kind == "ueberschrift":
            story.append(Paragraph(_text(block["text"]), h1))
        elif kind == "unterueberschrift":
            story.append(Paragraph(_text(block["text"]), h2))
        elif kind == "absatz":
            story.append(Paragraph(_text(block["text"]), body))
        elif kind == "tabelle":
            data = [[Paragraph(_text(c), head) for c in block["spalten"]]]
            data += [[cell_paragraph(c) for c in row] for row in block["zeilen"]]
            table = Table(data, colWidths=[width * w for w in block["breiten"]], repeatRows=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2f5d8a")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b5bdc7")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f6f9")]),
                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]))
            story.append(table)
            story.append(Spacer(1, 4))
    story.append(Paragraph(_text(model["hinweis"]), note))

    class Canvas(_NumberedCanvas):
        footer_text = f"{model['titel']} – {model['patient']}" if model.get("patient") else model["titel"]
        font = regular

    SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=2 * cm,
        title=model["titel"], author="MedDocSum",
    ).build(story, canvasmaker=Canvas)
