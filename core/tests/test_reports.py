"""The four reports: figures against SQL, the same rows and totals on screen, in Excel and in the PDF, and the audit log."""
import datetime
import io
import re
from decimal import Decimal

import openpyxl
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from attendance.models import Attendance, AttendanceSession
from core.models import AuditLog
from core.money import rupees
from core.services import record_audit
from fees.models import FeePayment, FeeStructure
from fees.services import assign_fee, record_payment
from students.services import create_student

from .test_dashboard import hold, words

pytestmark = pytest.mark.django_db

REPORTS = {
    "reports": "Attendance report", "report_collection": "Fee collection report",
    "report_pending": "Pending fees report", "report_results": "Exam results report",
}


def show(office, name, **filters):
    response = office.get(reverse(name), filters)
    assert response.status_code == 200
    return response


def excel(office, name, **filters):
    response = office.get(reverse(f"{name}_excel"), filters)
    assert response.status_code == 200 and "attachment" in response["Content-Disposition"], response
    return openpyxl.load_workbook(io.BytesIO(response.getvalue())).active


def table(sheet):
    """The headings, the rows under them, and the totals row if there is one."""
    rows = list(sheet.iter_rows(values_only=True))
    top = sheet.freeze_panes and int(sheet.freeze_panes[1:]) - 1
    rows, total = rows[top - 1:], None
    if rows[-1][0] == "Total":
        *rows, total = rows
    return list(rows[0]), [list(row) for row in rows[1:]], total


def figure(report, label):
    return next(figure.value for figure in report.figures if figure.label == label)


@pytest.fixture
def pdf_text(printed, office):
    def pdf_text(name, **filters):
        printed.clear()
        response = office.get(reverse(f"{name}_pdf"), filters)
        assert response.status_code == 200 and response["Content-Type"] == "application/pdf", response
        content = response.getvalue()
        assert content.startswith(b"%PDF") and len(re.findall(rb"/Type /Page\b", content)) == len(printed)
        return [" ".join(" ".join(printed[number]).split()) for number in sorted(printed)]

    return pdf_text


# ---------- The figures against SQL ----------


def test_the_attendance_report_matches_sql(college, office, sql):
    report = show(office, "reports").context["report"]
    rows = sql(
        "SELECT p.roll_number, SUM(a.attendance_status = 'Present'), COUNT(*) FROM attendance a "
        "JOIN attendance_sessions s ON s.id = a.session_id JOIN subjects j ON j.id = s.subject_id "
        "JOIN students p ON p.id = a.student_id WHERE s.status = 'Closed' AND p.status = 'Active' "
        "AND s.semester = p.semester AND j.course_id = p.course_id GROUP BY p.id ORDER BY p.roll_number"
    )
    places = [[column.title for column in report.columns].index(name) for name in ("Roll number", "Present", "Classes")]
    assert [tuple(row[place] for place in places) for row in report.rows] == rows
    assert figure(report, "Present") == sum(row[1] for row in rows)
    assert figure(report, "Absent") == sum(row[2] - row[1] for row in rows)


def test_the_attendance_report_of_a_period(college, office, sql):
    report = show(office, "reports", date_from="2026-12-16", date_to="2026-12-17").context["report"]
    present, marks = sql(
        "SELECT SUM(a.attendance_status = 'Present'), COUNT(*) FROM attendance a "
        "JOIN attendance_sessions s ON s.id = a.session_id JOIN students p ON p.id = a.student_id WHERE s.status = 'Closed' "
        "AND p.status = 'Active' AND s.semester = 3 AND s.session_date BETWEEN '2026-12-16' AND '2026-12-17'"
    )[0]
    assert (figure(report, "Present"), figure(report, "Absent")) == (present, marks - present)


def test_the_collection_report_matches_sql(college, office, paise):
    report = show(office, "report_collection").context["report"]
    assert figure(report, "Collected") * 100 == paise("amount_paid", "fee_payments")
    assert len(report.rows) == FeePayment.objects.count()
    for mode in ("Cash", "UPI", "Bank"):
        assert figure(report, mode) * 100 == paise("amount_paid", f"fee_payments WHERE payment_mode = '{mode}'")
    days = {"date_from": "2026-12-01", "date_to": "2026-12-10", "mode": "UPI"}
    report = show(office, "report_collection", **days).context["report"]
    assert figure(report, "Collected") * 100 == paise(
        "amount_paid", "fee_payments WHERE payment_mode = 'UPI' AND payment_date BETWEEN '2026-12-01' AND '2026-12-10'"
    )


def test_the_pending_report_matches_sql_and_the_dashboard(college, office, paise, sql):
    report = show(office, "report_pending").context["report"]
    pending = paise("net_amount", "student_fees") - paise("amount_paid", "fee_payments")
    assert figure(report, "Pending") * 100 == pending
    assert len(report.rows) == sql("SELECT COUNT(*) FROM student_fees WHERE status <> 'Paid'")[0][0]
    fees = office.get(reverse("admin_dashboard")).context["fees"]
    assert (figure(report, "Pending"), figure(report, "Overdue")) == (fees.pending, fees.overdue)


def test_rows_of_one_student_can_be_told_apart_on_a_phone(college, office):
    """A phone shows the student and one figure, so the fee or the subject stands under the name."""
    for name, column in (("report_pending", "fee"), ("report_results", "subject")):
        response = office.get(reverse(name))
        first = response.context["table"][0]
        assert first[1].column.title.lower() == column and not first[1].column.on_phone
        assert f'<span class="d-lg-none">, {first[1].text}</span>' in response.content.decode()


def test_the_first_and_last_day_belong_to_the_period(awkward, office):
    for start, end, rows in (("24", "24", 1), ("23", "23", 0), ("25", "25", 0), ("23", "24", 1), ("24", "25", 1)):
        response = show(office, "report_collection", date_from=f"2026-12-{start}", date_to=f"2026-12-{end}")
        assert len(response.context["report"].rows) == rows, (start, end)


def test_the_overdue_filter_splits_the_pending_fees(college, office):
    everything, overdue, coming = (
        show(office, "report_pending", show=chosen).context["report"] for chosen in ("", "overdue", "coming")
    )
    place = [column.title for column in overdue.columns].index("Overdue")
    assert overdue.rows and all(row[place] > 0 for row in overdue.rows)
    assert coming.rows and all(row[place] == 0 for row in coming.rows)
    assert len(everything.rows) == len(overdue.rows) + len(coming.rows)
    assert figure(everything, "Overdue") == figure(overdue, "Overdue")


def test_the_results_report_matches_sql(college, office, sql):
    for filters, where in (({}, "1 = 1"), ({"semester": 2, "outcome": "Fail"}, "semester = 2 AND result = 'Fail'")):
        report = show(office, "report_results", **filters).context["report"]
        results, passed, failed = sql(
            f"SELECT COUNT(*), COALESCE(SUM(result = 'Pass'), 0), SUM(result = 'Fail') FROM exam_results WHERE {where}"
        )[0]
        assert [figure(report, name) for name in ("Results", "Passed", "Failed")] == [results, passed, failed]
        assert len(report.rows) == results
        rate = next(each for each in report.figures if each.label == "Pass rate")
        assert float(rate.value) == 1000 * passed // results / 10 and rate.text == f"{float(rate.value):.1f}%"


# ---------- Screen, Excel and PDF say the same ----------


@pytest.mark.parametrize(("name", "filters"), [
    ("reports", {}), ("reports", {"date_from": "2026-12-16", "show": "low"}),
    ("report_collection", {}), ("report_collection", {"mode": "UPI"}),
    ("report_pending", {}), ("report_pending", {"show": "overdue"}),
    ("report_results", {}), ("report_results", {"outcome": "Fail", "semester": "1"}),
])
def test_the_downloads_have_every_row_and_the_same_totals(college, office, name, filters, pdf_text):
    response = show(office, name, **filters)
    report = response.context["report"]
    assert len(report.rows) > 10
    if not filters:
        assert len(response.context["page_obj"].object_list) == 25 < len(report.rows)
    headings, rows, total = table(excel(office, name, **filters))
    assert headings == [column.title for column in report.columns]
    assert len(rows) == len(report.rows)
    first = [str(row[1]) for row in rows]
    assert first == [str(row[1]) for row in report.rows]
    assert (total is None) == (report.totals is None)
    text = " ".join(pdf_text(name, **filters))
    screen = words(response.content.decode().split("<main")[1])
    assert REPORTS[name] in screen and report.note in screen
    for each in report.figures:
        assert each.text in screen and each.text in text, each
        if each.kind == "money" and report.totals and each.label in headings:
            assert total[headings.index(each.label)] == pytest.approx(float(each.value))
    assert all(roll in text for roll in first)


def test_the_download_links_keep_the_filters_but_not_the_page(college, office):
    html = show(office, "report_collection", mode="UPI", page="2").content.decode()
    for kind in ("excel", "pdf"):
        assert f'href="{reverse(f"report_collection_{kind}")}?mode=UPI"' in html


def test_a_page_number_does_not_shorten_a_download(college, office):
    assert len(table(excel(office, "report_collection", page="2"))[1]) == FeePayment.objects.count()


# ---------- Excel ----------


@pytest.fixture
def awkward(admin, course, today):
    """A roll number with zeros, a name that looks like a formula, and amounts that a float can't hold."""
    student = create_student(
        roll_number="0046", name="=1+1", email="x@example.com", course=course, semester=3, section="A",
        academic_year="2026-27", admission_year=2025,
    )[0]
    structure = FeeStructure.objects.create(
        course=course, academic_year="2026-27", semester=3, fee_type="-Lab fee", amount=Decimal("125000.10")
    )
    fee = assign_fee(structure, [student], due_date=datetime.date(2027, 1, 31), by=admin)[0]
    record_payment(fee, amount=Decimal("25000.35"), mode="UPI", reference="@SUM(A1)", payment_date=today, by=admin)
    return student


def test_money_marks_and_dates_are_real_in_excel(college, awkward, office):
    headings, rows, _ = table(excel(office, "report_collection", q="0046"))
    row = dict(zip(headings, rows[0]))
    assert row["Amount"] == 25000.35 and isinstance(row["Amount"], float)
    assert row["Date"] == datetime.datetime(2026, 12, 24)
    headings, rows, _ = table(excel(office, "report_results"))
    for name in ("Internal", "External", "Total", "Maximum", "Credits"):
        assert all(isinstance(row[headings.index(name)], (int, float)) for row in rows), name
    head = {row[0]: row[1] for row in excel(office, "report_results").iter_rows(max_row=9, max_col=2, values_only=True)}
    assert isinstance(head["Pass rate"], (int, float))
    headings, rows, _ = table(excel(office, "reports"))
    assert all(isinstance(row[headings.index("Attendance %")], (int, float)) for row in rows)


def test_roll_numbers_stay_text_in_excel(awkward, office):
    sheet = excel(office, "report_collection")
    cell = next(cell for row in sheet for cell in row if cell.value == "0046")
    assert (cell.data_type, cell.number_format) == ("s", "@")


def test_typed_text_cannot_become_a_formula(awkward, office):
    for name in ("report_collection", "report_pending"):
        cells = [cell for row in excel(office, name) for cell in row]
        assert all(cell.data_type != "f" for cell in cells)
        typed = [cell.value for cell in cells if isinstance(cell.value, str)]
        assert not [value for value in typed if value.startswith(("=", "+", "-", "@"))]
        assert "'=1+1" in typed and "'-Lab fee" in typed
    assert "'@SUM(A1)" in [cell.value for row in excel(office, "report_collection") for cell in row]


def test_a_filter_that_looks_like_a_formula_is_text_too(awkward, office):
    sheet = excel(office, "report_collection", q="=1+1")
    assert all(cell.data_type != "f" for row in sheet for cell in row)


# ---------- PDF ----------


def test_every_pdf_page_has_the_headings_and_its_number(college, office, settings, pdf_text):
    pages = pdf_text("report_results")
    assert len(pages) > 3
    for number, text in enumerate(pages, start=1):
        assert f"Page {number} of {len(pages)}" in text
        assert "Roll number" in text and "Maximum" in text
    assert settings.BRAND_NAME in pages[0] and "Exam results report" in pages[0] and "24 Dec 2026" in pages[0]


def test_the_pdf_names_its_filters(college, office, pdf_text):
    text = pdf_text("report_collection", date_from="2026-12-01", date_to="2026-12-10", mode="UPI")[0]
    assert "From: 1 Dec 2026" in text and "To: 10 Dec 2026" in text and "Paid by: UPI" in text
    assert "All records" in pdf_text("report_collection")[0]


def test_long_names_are_whole_in_the_pdf(office, admin, course, awkward, pdf_text):
    name = "Venkata Subrahmanya Satyanarayana Chandrasekhara Lakshminarasimha Krishnamurthy <b>Rao</b> " + "W" * 40
    awkward.user.name = name
    awkward.user.save()
    text = pdf_text("report_collection")[0]
    assert name.replace(" ", "") in text.replace(" ", "")
    assert "₹25,000.35" in text and "0046" in text


# ---------- Nothing to show, and wrong filters ----------


@pytest.mark.parametrize("name", REPORTS)
def test_no_matching_rows_gives_a_message_and_no_file(college, office, name):
    response = show(office, name, q="nobody has this name")
    text = words(response.content.decode())
    assert "Nothing matches these filters" in text and "Download" not in text
    for kind in ("excel", "pdf"):
        response = office.get(reverse(f"{name}_{kind}"), {"q": "nobody has this name"}, follow=True)
        assert response["Content-Type"].startswith("text/html")
        assert "Nothing matches these filters" in words(response.content.decode())


@pytest.mark.parametrize("name", REPORTS)
def test_an_empty_college_has_no_empty_report(office, name):
    text = words(show(office, name).content.decode().split("<main")[1])
    assert "Nothing matches" not in text and "Download" not in text and " yet" in text


@pytest.mark.parametrize("name", ["reports", "report_collection", "audit_log"])
def test_a_wrong_date_range_is_explained(college, office, name):
    for filters, message in (
        ({"date_from": "2026-12-10", "date_to": "2026-12-01"}, "This is before the From date, 10 December 2026"),
        ({"date_from": "2026-13-45"}, "Enter a date like 24/12/2026"),
    ):
        text = words(show(office, name, **filters).content.decode())
        assert message in text and "Download" not in text and "Nothing matches" not in text
        if name != "audit_log":
            response = office.get(reverse(f"{name}_pdf"), filters, follow=True)
            assert message in words(response.content.decode())


def test_a_wrong_choice_shows_no_figures(college, office):
    """A filter that is left out in silence would show the totals of the whole college under the wrong name."""
    for filters in ({"course": "999"}, {"semester": "x"}, {"mode": "Card"}):
        response = show(office, "report_collection", **filters)
        assert response.context["report"] is None and "Download" not in words(response.content.decode())


def test_a_wrong_person_in_the_audit_log_is_explained(college, office):
    text = words(show(office, "audit_log", user="999").content.decode())
    assert "Choose a person from the list." in text and "Choose the done by" not in text


# ---------- Who may open them ----------


def test_a_student_gets_403_on_every_report_and_download(client, college, student):
    client.force_login(student.user)
    names = [*REPORTS, *(f"{name}_{kind}" for name in REPORTS for kind in ("excel", "pdf")), "audit_log"]
    for name in names:
        assert client.get(reverse(name)).status_code == 403, name
        assert client.post(reverse(name)).status_code == 403, name


def test_the_tabs_lead_to_every_report(office):
    html = show(office, "reports").content.decode()
    for name in (*REPORTS, "audit_log"):
        assert f'href="{reverse(name)}"' in html, name


# ---------- Audit log ----------


@pytest.fixture
def log(admin, student, subject):
    session = hold(admin, subject, {student: "Absent"}, day=datetime.date(2026, 12, 18))
    mark = Attendance.objects.get(session=session)
    record_audit(
        admin, AuditLog.Action.ATTENDANCE_CORRECTED, mark, old={"status": "Absent", "method": "Face", "score": 0.6177},
        new={"status": "Present", "method": "Manual"}, reason="Came late",
    )
    record_audit(admin, AuditLog.Action.PASSWORD_RESET, student)
    return mark


def test_the_audit_log_explains_each_row(log, office):
    text = words(show(office, "audit_log").content.decode())
    for part in ("Attendance corrected", "Came late", "Asha Verma", "CS301", "Status", "Absent", "Present", "Office Admin", "Password reset"):
        assert part in text, part


def test_the_audit_log_filters(log, office, admin, sql):
    text = words(show(office, "audit_log", action="Password reset").content.decode().split("<tbody>")[1])
    assert "Password reset" in text and "Attendance corrected" not in text
    assert "Came late" in words(show(office, "audit_log", user=admin.pk).content.decode())
    assert "Nothing matches these filters" in words(show(office, "audit_log", date_to="2020-01-01").content.decode())


def test_audit_dates_are_days_in_india(admin, office, monkeypatch):
    """20:00 in London on the 1st is already the 2nd in India."""
    from django.utils import timezone

    monkeypatch.setattr(timezone, "now", lambda: datetime.datetime(2026, 12, 1, 20, 0, tzinfo=datetime.UTC))
    record_audit(admin, AuditLog.Action.EXCEL_IMPORTED, "Students", new={"file": "class.xlsx", "added": 3, "left_out": 0})
    monkeypatch.undo()
    found = show(office, "audit_log", date_from="2026-12-02", date_to="2026-12-02").content.decode()
    assert "class.xlsx" in found and "2 Dec 2026" in words(found)
    assert "class.xlsx" not in show(office, "audit_log", date_from="2026-12-01", date_to="2026-12-01").content.decode()


def test_the_audit_log_never_shows_passwords_or_face_data(log, office, admin, student):
    record_audit(admin, AuditLog.Action.FACE_ENROLLED, student, new={
        "samples": 5, "looks_like": "ZZ999", "embedding": [0.123456], "face_embedding_path": "private/faces/abc.bin",
        "temporary_password": "Secret-99",
    })
    html = show(office, "audit_log").content.decode()
    for secret in ("0.6177", "ZZ999", "0.123456", "abc.bin", "Secret-99"):
        assert secret not in html, secret
    assert "not shown" in words(html)


def test_a_full_page_of_the_audit_log_needs_no_more_queries_than_one_row(admin, student, office):
    def queries():
        with CaptureQueriesContext(connection) as found:
            show(office, "audit_log")
        return len(found)

    record_audit(admin, AuditLog.Action.PASSWORD_RESET, student)
    one = queries()
    for _ in range(20):
        record_audit(admin, AuditLog.Action.PASSWORD_RESET, student)
    assert queries() == one


def test_every_detail_we_record_has_a_name(college, log, awkward):
    """A new key in record_audit needs a label, or a decision to hide it."""
    from core import audit_log

    assert audit_log.HIDDEN.isdisjoint(audit_log.LABELS)
    keys = {key for row in AuditLog.objects.all() for value in (row.old_value, row.new_value) for key in value or {}}
    assert keys and keys <= set(audit_log.LABELS) | set(audit_log.HIDDEN)


def test_nobody_can_change_the_audit_log(log, office):
    rows = list(AuditLog.objects.values())
    for method in (office.post, office.put, office.patch, office.delete):
        assert method(reverse("audit_log")).status_code == 405
        assert method(reverse("audit_log") + "1/").status_code == 404
    html = show(office, "audit_log").content.decode()
    assert 'method="post"' not in html.split("<main")[1].split("</main>")[0]
    assert list(AuditLog.objects.values()) == rows


def test_a_paper_that_was_deleted_still_has_a_row(office, admin):
    AuditLog.objects.create(
        user=admin, action="Question paper deleted", target_type="QuestionPaper", target_id="77",
        old_value={"exam": "Class test", "subject": "CS301 Data Structures", "marks": 20},
    )
    assert "Class test" in words(show(office, "audit_log").content.decode())


def test_attendance_in_an_open_session_is_not_in_the_report(office, admin, student, subject, today):
    hold(admin, subject, {student: "Present"}, day=today, status=AttendanceSession.State.OPEN)
    assert "No classes yet" in words(show(office, "reports").content.decode())


def test_rupees_in_the_report_use_indian_grouping(awkward, office):
    assert rupees(Decimal("99999.75")) in words(show(office, "report_pending").content.decode())
