import re

import pytest
from django.urls import reverse
from django.utils import timezone

from feedback.models import CollegeFeedback
from feedback.services import rating_summary
from students.services import create_student

pytestmark = pytest.mark.django_db


@pytest.fixture
def make_student(course):
    def make(number):
        return create_student(
            roll_number=f"T{number}", name=f"Test Person {number}", email=f"t{number}@example.com", course=course,
            semester=3, section="A", academic_year="2026-27", admission_year=2025,
        )[0]

    return make


def rate(student, rating, text=""):
    return CollegeFeedback.objects.create(student=student, rating=rating, feedback_text=text)


def text_of(response):
    return " ".join(re.sub(r"<[^>]+>", " ", response.content.decode()).replace("&#x27;", "'").split())


# ---------- The average ----------


def test_without_feedback_there_is_no_average():
    summary = rating_summary()
    assert (summary.average, summary.students) == (None, 0)


def test_fifty_posts_from_one_student_count_once(client, student, make_student):
    client.force_login(student.user)
    for _ in range(50):
        assert client.post(reverse("my_feedback"), {"rating": 1, "feedback_text": "Again"}).status_code == 302
    rate(make_student(1), 5), rate(make_student(2), 5)
    assert CollegeFeedback.objects.count() == 52
    summary = rating_summary()
    assert (summary.average, summary.students) == (3.6, 3)  # (1 + 5 + 5) / 3, cut and not rounded up
    assert summary.counts == {5: 2, 4: 0, 3: 0, 2: 0, 1: 1}


def test_the_latest_rating_counts_even_within_one_moment(student):
    first, second = rate(student, 1), rate(student, 4)
    CollegeFeedback.objects.update(submitted_date=timezone.now())
    assert rating_summary().average == 4
    CollegeFeedback.objects.filter(pk=first.pk).update(submitted_date=timezone.now() + timezone.timedelta(days=1))
    assert rating_summary().average == 1


# ---------- The student's page ----------


@pytest.mark.parametrize("rating", ["", "0", "6", "-1", "4.5", "NaN", "five"])
def test_only_one_to_five_stars(client, student, rating):
    client.force_login(student.user)
    response = client.post(reverse("my_feedback"), {"rating": rating, "feedback_text": "x"})
    assert response.status_code == 200 and "Choose 1 to 5 stars." in text_of(response)
    assert not CollegeFeedback.objects.exists()


def test_a_comment_has_a_limit_and_may_be_empty(client, student):
    client.force_login(student.user)
    assert "at most 1000 characters" in text_of(client.post(reverse("my_feedback"), {"rating": 3, "feedback_text": "x" * 1001}))
    client.post(reverse("my_feedback"), {"rating": 3, "feedback_text": "  "})
    assert CollegeFeedback.objects.get().feedback_text == ""


def test_feedback_belongs_to_the_logged_in_student(client, student, make_student):
    other = make_student(1)
    rate(other, 2, "Someone else's words")
    client.force_login(student.user)
    response = client.post(
        reverse("my_feedback"), {"rating": 5, "feedback_text": "Good labs", "student": other.pk}, follow=True
    )
    assert CollegeFeedback.objects.get(rating=5).student == student
    assert "Good labs" in text_of(response) and "Someone else" not in text_of(response)


# ---------- The Admin's page ----------


def test_the_admin_sees_ratings_and_comments(client, admin, student, make_student):
    rate(student, 2, "Old words"), rate(student, 4, "New words"), rate(make_student(1), 5)
    client.force_login(admin)
    page = client.get(reverse("feedback"))
    assert "4.5" in text_of(page) and "New words" in text_of(page) and "Asha Verma" in text_of(page)
    assert {entry.feedback_text: entry.is_latest for entry in page.context["page_obj"]} == {
        "Old words": False, "New words": True, "": True,
    }

    def found(**filters):
        return client.get(reverse("feedback"), filters).context["paginator"].count

    assert found(rating=4) == 1 and found(q="words") == 2 and found(q="0012") == 2 and found(comment="yes") == 2
    assert found(rating="nonsense") == 3


def test_comments_are_shown_as_text(client, admin, student):
    nasty = "<script>alert(1)</script> <b>bold</b>\n<img src=x onerror=alert(2)>"
    rate(student, 1, nasty)
    for user, name in ((admin, "feedback"), (student.user, "my_feedback")):
        client.force_login(user)
        page = client.get(reverse(name)).content.decode()
        assert "<script>alert(1)" not in page and "<b>bold" not in page and "<img src=x" not in page
        assert "&lt;b&gt;bold&lt;/b&gt;<br>" in page


def test_the_admin_page_only_reads(client, admin, student):
    client.force_login(admin)
    assert client.post(reverse("feedback"), {"rating": 5}).status_code == 405
    client.force_login(student.user)
    assert client.post(reverse("feedback"), {"rating": 5}).status_code == 403
    assert not CollegeFeedback.objects.exists()
