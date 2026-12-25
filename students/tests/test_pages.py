import re

import pytest
from django.urls import reverse

from academics.models import Course, Department
from accounts.models import User
from core.models import AuditLog
from students.models import Student
from students.services import create_student, set_student_status

pytestmark = pytest.mark.django_db


@pytest.fixture
def office(client, admin):
    client.force_login(admin)
    return client


@pytest.fixture
def details(course):
    return {
        "roll_number": " cs25001 ", "name": "Ravi  Rao", "email": "Ravi@Example.com", "mobile": "98765 43210",
        "course": course.pk, "semester": "3", "section": "b", "academic_year": "2026-27", "admission_year": "2025",
    }


def add(course, roll_number, name, **changes):
    fields = {
        "roll_number": roll_number, "name": name, "email": f"{roll_number}@example.com".lower(), "course": course,
        "semester": 3, "section": "A", "academic_year": "2026-27", "admission_year": 2025,
    }
    return create_student(**fields | changes)[0]


def test_add_student_tidies_the_text_and_shows_the_password_once(office, details):
    response = office.post(reverse("student_add"), details)
    student = Student.objects.select_related("user").get()
    assert (student.roll_number, student.section, student.department) == ("CS25001", "B", student.course.department)
    assert (student.user.name, student.user.email, student.user.mobile) == ("Ravi Rao", "ravi@example.com", "9876543210")
    temporary = response.context["temporary_password"]
    assert student.user.check_password(temporary)
    assert temporary in response.content.decode()
    assert "no-store" in response["Cache-Control"]
    assert temporary not in office.get(reverse("student_detail", args=[student.pk])).content.decode()


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"roll_number": ""}, "Enter the roll number."),
        ({"roll_number": "CS 25"}, "Use only letters, numbers"),
        ({"roll_number": "0012"}, "Roll number 0012 is already used."),
        ({"roll_number": "OFFICE"}, "Roll number OFFICE is already used."),
        ({"name": ""}, "Enter the name."),
        ({"email": "ravi@"}, "Enter a full email address"),
        ({"email": "ASHA@example.com"}, "asha@example.com is already used."),
        ({"mobile": "12345"}, "Enter a 10-digit mobile number"),
        ({"course": ""}, "Choose the course."),
        ({"semester": "9"}, "B.Tech CSE has only 8 semesters."),
        ({"semester": "0"}, "Enter 1 or more."),
        ({"section": ""}, "Enter the section."),
        ({"academic_year": "2026-28"}, "Write the academic year like 2026-27."),
        ({"admission_year": "2027"}, "after the academic year"),
    ],
)
def test_add_student_explains_each_mistake(office, student, details, changes, message):
    response = office.post(reverse("student_add"), details | changes)
    assert message in response.content.decode()
    assert Student.objects.count() == 1


def test_an_inactive_course_or_department_takes_no_new_students(office, course, details):
    course.status = "Inactive"
    course.save()
    assert "Choose the course." in office.post(reverse("student_add"), details).content.decode()
    Course.objects.update(status="Active")
    Department.objects.update(status="Inactive")
    assert "Choose the course." in office.post(reverse("student_add"), details).content.decode()


def test_edit_changes_the_student_and_keeps_the_password(office, student, details):
    before = student.user.password
    page = office.get(reverse("student_edit", args=[student.pk])).content.decode()
    assert 'value="0012"' in page and 'value="asha@example.com"' in page
    response = office.post(reverse("student_edit", args=[student.pk]), details)
    assert response.url == reverse("student_detail", args=[student.pk])
    saved = Student.objects.select_related("user").get()
    assert (saved.user.username, saved.user.name, saved.section) == ("CS25001", "Ravi Rao", "B")
    assert (saved.user.password, saved.user.is_active) == (before, True)


def test_edit_accepts_its_own_roll_number_email_and_inactive_course(office, student, details):
    Course.objects.update(status="Inactive")
    own = details | {"roll_number": "0012", "email": "asha@example.com"}
    assert office.post(reverse("student_edit", args=[student.pk]), own).status_code == 302


def test_search_by_name_roll_number_and_course(office, course):
    commerce = Course.objects.create(
        department=Department.objects.create(department_name="Commerce"), course_name="B.Com General", duration=3,
        total_semesters=6,
    )
    add(course, "CS25001", "Asha Verma")
    add(course, "CS25002", "Ravi Rao", semester=1)
    third = add(commerce, "BC25001", "Meera Nair")

    def found(**filters):
        page = office.get(reverse("student_list"), filters)
        return [student.roll_number for student in page.context["page_obj"]]

    assert found() == ["BC25001", "CS25001", "CS25002"]
    assert found(q="verma") == ["CS25001"]
    assert found(q=" cs25 ") == ["CS25001", "CS25002"]
    assert found(q="b.com") == ["BC25001"]
    assert found(course=commerce.pk) == ["BC25001"]
    assert found(q="cs25", semester=1) == ["CS25002"]
    set_student_status(third, active=False, by=User.objects.get(username="office"))
    assert found(status="Inactive") == ["BC25001"]
    assert found(q="nobody") == []
    assert len(found(course="abc", semester="x", status="zz")) == 3  # a broken link shows everyone


def test_search_stays_in_sight_and_the_other_filters_are_counted(office, student, course):
    def filter_bar(**filters):
        html = office.get(reverse("student_list"), filters).content.decode()
        bar = html.split('class="filter-bar"')[1].split("</form>")[0]
        search, others = bar.split('class="filter-more"')
        in_use = re.search(r'class="filter-count">(\d+)<', search)
        return search, others, int(in_use[1]) if in_use else 0

    search, others, in_use = filter_bar()
    assert 'name="q"' in search and 'name="q"' not in others and in_use == 0
    assert all(f'name="{name}"' in others for name in ("course", "semester", "status"))
    assert filter_bar(q="asha")[2] == 0
    assert filter_bar(q="asha", course=course.pk, status="Active")[2] == 2
    assert filter_bar(status="zz")[2] == 0  # left out of the search, so not in use


def test_list_shows_25_and_the_queries_do_not_grow(office, course, django_assert_max_num_queries):
    for number in range(30):
        add(course, f"CS25{number:03}", "Asha Verma")
    with django_assert_max_num_queries(8):
        response = office.get(reverse("student_list"), {"q": "cs25"})
    assert len(response.context["page_obj"]) == 25
    assert "q=cs25&amp;page=2" in response.content.decode()


def test_deactivate_and_activate_from_the_page(office, student):
    url = reverse("student_status", args=[student.pk])
    office.post(url, {"status": "Inactive"})
    assert not User.objects.get(pk=student.user_id).is_active
    office.post(url, {"status": "Active"})
    assert User.objects.get(pk=student.user_id).is_active
    assert office.post(url, {"status": "Gone"}).status_code == 400
    assert AuditLog.objects.count() == 2


def test_reset_password_from_the_page(office, student):
    url = reverse("student_password", args=[student.pk])
    assert office.get(url).url == reverse("student_detail", args=[student.pk])  # opening the link resets nothing
    assert not AuditLog.objects.exists()
    response = office.post(url)
    temporary = response.context["temporary_password"]
    assert User.objects.get(pk=student.user_id).check_password(temporary)
    assert temporary in response.content.decode() and "no-store" in response["Cache-Control"]


def test_profile_shows_the_student_their_own_details(client, student, course):
    add(course, "CS25002", "Ravi Rao")
    client.force_login(student.user)
    page = client.get(reverse("profile")).content.decode()
    for text in ("Asha Verma", "0012", "B.Tech CSE", "Computer Science", "2026-27", "asha@example.com"):
        assert text in page
    assert "Ravi Rao" not in page


def test_student_can_change_only_mobile_and_email(client, student):
    client.force_login(student.user)
    client.post(reverse("profile"), {
        "mobile": "+91 98765 43210", "email": "New@Example.com",
        "name": "Someone Else", "roll_number": "9999", "semester": "8", "user_type": "Admin", "username": "x",
    })
    saved = Student.objects.select_related("user").get()
    assert (saved.user.mobile, saved.user.email) == ("+919876543210", "new@example.com")
    assert (saved.user.name, saved.roll_number, saved.semester, saved.user.user_type, saved.user.username) == (
        "Asha Verma", "0012", 3, "Student", "0012"
    )


def test_contact_form_refuses_an_email_that_is_taken(client, student, admin):
    client.force_login(student.user)
    response = client.post(reverse("profile"), {"mobile": "", "email": "OFFICE@example.com"})
    assert "office@example.com is already used." in response.content.decode()


@pytest.mark.parametrize("name", ["आशा वर्मा", "Asha वर्मा", "આશા", "আশা", "ਆਸ਼ਾ", "ஆஷா", "ఆశా"])
def test_a_name_that_would_print_wrongly_is_refused(office, details, name):
    text = office.post(reverse("student_add"), details | {"name": name}).content.decode()
    assert "Use English letters, because this name is printed on receipts and reports." in text
    assert not Student.objects.exists()


@pytest.mark.parametrize("name", ["José Núñez", "Zoë D'Souza-O’Neil", "Renu K. (Sr.)", "Łukasz Şahin"])
def test_accents_stay_allowed_in_names(office, details, name):
    office.post(reverse("student_add"), details | {"name": name})
    assert User.objects.filter(name=name, user_type="Student").exists()


def test_a_name_from_before_the_rule_stays_when_something_else_is_edited(office, student, details):
    User.objects.filter(pk=student.user_id).update(name="आशा वर्मा")
    office.post(reverse("student_edit", args=[student.pk]), details | {"name": "आशा वर्मा", "section": "C"})
    student.refresh_from_db()
    assert (student.user.name, student.section) == ("आशा वर्मा", "C")


def test_a_new_roll_number_or_course_is_logged(office, admin, student, details):
    mca = Course.objects.create(department=student.course.department, course_name="MCA", duration=2, total_semesters=4)
    url, same = reverse("student_edit", args=[student.pk]), details | {"roll_number": "0012"}
    office.post(url, same | {"name": "Asha V", "section": "C"})
    assert not AuditLog.objects.exists()
    office.post(url, same | {"roll_number": "CS25099"})
    office.post(url, same | {"roll_number": "CS25100", "course": mca.pk})
    rows = AuditLog.objects.order_by("pk")
    assert [(row.user, row.action, row.target_id, row.old_value, row.new_value) for row in rows] == [
        (admin, "Student record changed", str(student.pk), {"roll_number": "0012"}, {"roll_number": "CS25099"}),
        (admin, "Student record changed", str(student.pk), {"roll_number": "CS25099", "course": "B.Tech CSE"},
         {"roll_number": "CS25100", "course": "MCA"}),
    ]
    page = office.get(reverse("audit_log")).content.decode()
    assert "Roll number:" in page and "Course:" in page and "B.Tech CSE" in page


# ---------- The same student in two tabs ----------


def seen_on(page):
    return re.search(r'name="seen" value="(\w+)"', page.content.decode())[1]


def test_an_old_tab_does_not_undo_what_was_saved_meanwhile(office, student, details):
    url, fields = reverse("student_edit", args=[student.pk]), details | {"roll_number": "0012"}
    old_tab = seen_on(office.get(url))
    User.objects.filter(pk=student.user_id).update(mobile="9000000009")  # the student saves a new number
    response = office.post(url, fields | {"section": "C", "seen": old_tab})
    message = "This student was changed while this page was open."
    assert message in response.content.decode()
    # The same page sent again is still the old one.
    assert seen_on(response) == old_tab and message in office.post(url, fields | {"seen": old_tab}).content.decode()
    student.refresh_from_db()
    assert (student.section, student.user.mobile) == ("A", "9000000009")

    assert office.post(url, fields | {"section": "C", "seen": seen_on(office.get(url))}).status_code == 302
    student.refresh_from_db()
    assert student.section == "C"


def test_a_mistake_in_the_form_does_not_count_as_a_change(office, student, details):
    url, fields = reverse("student_edit", args=[student.pk]), details | {"roll_number": "0012"}
    response = office.post(url, fields | {"section": "", "seen": seen_on(office.get(url))})
    assert "Enter the section." in response.content.decode() and "while this page was open" not in response.content.decode()
    assert office.post(url, fields | {"seen": seen_on(response)}).status_code == 302
