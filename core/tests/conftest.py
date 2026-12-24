import datetime

import pytest
from django.db import connection
from reportlab.pdfgen.textobject import PDFTextObject

from .made_up_college import build_college

TODAY = datetime.date(2026, 12, 24)


@pytest.fixture
def today(monkeypatch):
    """Everything that asks for the date gets this one, so due dates don't move."""
    from django.utils import timezone

    monkeypatch.setattr(timezone, "localdate", lambda value=None: TODAY if value is None else value.date())
    return TODAY


@pytest.fixture
def college(admin, today):
    build_college(admin, 60)


@pytest.fixture
def sql(db):
    """The rows of one plain SQL query, so a figure is compared with the tables and not with our own code."""

    def sql(query, *values):
        with connection.cursor() as cursor:
            cursor.execute(query, values)
            return cursor.fetchall()

    return sql


@pytest.fixture
def paise(sql):
    """An amount in whole paise, because SQLite would add up rupees as floats."""
    return lambda column, rest: sql(f"SELECT COALESCE(SUM(CAST(ROUND({column} * 100) AS INTEGER)), 0) FROM {rest}")[0][0]


@pytest.fixture
def office(client, admin):
    client.force_login(admin)
    return client


@pytest.fixture
def me(client, student):
    client.force_login(student.user)
    return client


@pytest.fixture
def printed(monkeypatch):
    """The words of each page while a PDF is made. The file itself only holds glyph numbers."""
    pages = {}
    write = PDFTextObject._formatText

    def remember(self, text):
        pages.setdefault(self._canvas.getPageNumber(), []).append(text if isinstance(text, str) else text.decode())
        return write(self, text)

    monkeypatch.setattr(PDFTextObject, "_formatText", remember)
    return pages
