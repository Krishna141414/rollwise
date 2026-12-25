"""What every PDF shares: the fonts, the colours and the text styles."""
import re
import unicodedata

from django.conf import settings
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# ReportLab's own fonts have no rupee sign.
REGULAR, BOLD = "NotoSans", "NotoSans-Bold"
# Only for signs that Noto Sans doesn't have, such as ≤ and ∈.
MATHS = "NotoSansMath"
FONT_FILES = {
    REGULAR: "NotoSans_400Regular.ttf", BOLD: "NotoSans_700Bold.ttf", MATHS: "NotoSansMath_400Regular.ttf",
}

# The light theme of static/css/tokens.css. Paper has no dark mode.
BRAND, TEXT, MUTED = HexColor("#4E2A4F"), HexColor("#2A1F2B"), HexColor("#6B5F6C")
LINE, SUNKEN = HexColor("#DDD6CF"), HexColor("#EFEBE6")

BODY = ParagraphStyle("body", fontName=REGULAR, fontSize=10, leading=14.5, textColor=TEXT, splitLongWords=True)
BODY_RIGHT = ParagraphStyle("body right", BODY, alignment=TA_RIGHT)
STRONG = ParagraphStyle("strong", BODY, fontName=BOLD)
STRONG_RIGHT = ParagraphStyle("strong right", STRONG, alignment=TA_RIGHT)
LABEL = ParagraphStyle("label", BODY, fontSize=8.5, leading=12, textColor=MUTED)


def register_fonts() -> None:
    """Once per process. Registering again would only read the files again."""
    if REGULAR in pdfmetrics.getRegisteredFontNames():
        return
    folder = settings.BASE_DIR / "static" / "fonts-pdf"
    for name, file_name in FONT_FILES.items():
        pdfmetrics.registerFont(TTFont(name, folder / file_name))


def has_letter(font: str, letter: str) -> bool:
    register_fonts()
    return ord(letter) in pdfmetrics.getFont(font).face.charToGlyph


def unprintable(text: str) -> list[str]:
    """The characters that would come out as an empty box or in the wrong shape, each one once."""
    return [
        letter for letter in dict.fromkeys(text)
        if not letter.isspace() and (is_hindi(letter) or not has_letter(REGULAR, letter) and not has_letter(MATHS, letter))
    ]


def is_hindi(letter: str) -> bool:
    """Noto Sans has these letters, but ReportLab doesn't join them or change their order."""
    return unicodedata.name(letter, "").startswith("DEVANAGARI")


def is_english(text: str) -> bool:
    """For names. Accents like é are fine, and so is every other sign that Noto Sans has."""
    return all(
        letter.isspace() or has_letter(REGULAR, letter) and (
            letter.isascii() or unicodedata.name(letter, "").startswith("LATIN")
            or not (letter.isalnum() or unicodedata.combining(letter)) and not is_hindi(letter)
        )
        for letter in text
    )


def with_maths(markup: str) -> str:
    """Markup for a Paragraph, in which the maths font draws what Noto Sans can't."""
    return re.sub(
        r"[^\x00-\x7f]",
        lambda found: f'<font name="{MATHS}">{found[0]}</font>'
        if not has_letter(REGULAR, found[0]) and has_letter(MATHS, found[0]) else found[0],
        markup,
    )


def draw_mark(canvas, x: float, y: float, size: float) -> None:
    """The bracket mark from static/img/mark.svg, with its lower left corner at x, y."""
    canvas.saveState()
    canvas.translate(x, y + size)
    canvas.scale(size / 32, -size / 32)  # the drawing is 32 wide and SVG counts downwards
    canvas.setStrokeColor(BRAND)
    canvas.setLineWidth(3)
    canvas.setLineCap(1)
    canvas.setLineJoin(1)
    path = canvas.beginPath()
    for turn in range(4):
        # One corner bracket, turned by 90 degrees each time around the middle.
        def at(px, py, turn=turn):
            for _ in range(turn):
                px, py = 32 - py, px
            return px, py

        path.moveTo(*at(4, 11))
        path.lineTo(*at(4, 7))
        path.curveTo(*at(4, 5.34), *at(5.34, 4), *at(7, 4))
        path.lineTo(*at(11, 4))
    path.moveTo(10.5, 16.5)
    path.lineTo(14.5, 20.5)
    path.lineTo(22, 12)
    canvas.drawPath(path)
    canvas.restoreState()
