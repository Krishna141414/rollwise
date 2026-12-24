import json
import re

import pytest
from django.test import Client
from django.urls import reverse

from attendance import camera, face_engine
from attendance.models import Attendance, AttendanceSession, FaceConsent, StudentFace
from attendance.services import close_session, give_consent, mark_by_face, withdraw_consent
from core.models import AuditLog
from students.services import set_student_status

from .made_up import as_jpeg, draw_face

pytestmark = pytest.mark.django_db

JPEG = as_jpeg(draw_face())


@pytest.fixture
def office(client, admin):
    client.force_login(admin)
    return client


def send(client, name, pk, content=JPEG, content_type="image/jpeg", **extra):
    return client.post(reverse(name, args=[pk]), content, content_type=content_type, **extra)


# ---------- Sessions ----------


def start(client, for_subject, **changes):
    return client.post(reverse("session_start"), {"subject": for_subject.pk, "section": "A", "mode": "one"} | changes)


def test_starting_a_session_opens_the_camera_page(office, subject, student):
    response = start(office, subject)
    session = AttendanceSession.objects.get()
    assert response.url == reverse("session_live", args=[session.pk])
    assert session.require_liveness
    html = office.get(response.url).content.decode()
    assert "Data Structures" in html and "data-camera" in html

    assert start(office, subject, mode="group").url == response.url  # still the same open session
    assert AttendanceSession.objects.count() == 1


def test_the_choices_of_the_start_form_are_plain_radio_buttons(office, subject, student):
    html = office.get(reverse("session_start")).content.decode()
    assert html.count("form-check-input") == html.count('type="radio"') == 2


def test_group_mode_is_named_as_not_checked(office, subject, student):
    html = office.get(start(office, subject, mode="group").url).content.decode()
    assert not AttendanceSession.objects.get().require_liveness
    assert "Liveness not checked" in html


@pytest.mark.parametrize(
    ("changes", "message"),
    [({"subject": ""}, "Choose the subject."), ({"section": ""}, "Choose the section."), ({"section": "Q"}, "Choose the section."),
     ({"section": "B"}, "no active students in section B")],
)
def test_the_start_form_explains_mistakes(office, subject, student, add_student, changes, message):
    add_student("CS2", section="B", semester=1)
    assert message in start(office, subject, **changes).content.decode()
    assert not AttendanceSession.objects.exists()


def test_the_mode_can_change_while_the_session_is_open(office, session):
    url = reverse("session_mode", args=[session.pk])
    office.post(url, {"mode": "group"})
    session.refresh_from_db()
    assert not session.require_liveness
    assert office.post(url, {"mode": "other"}).status_code == 400
    close_session(session)
    office.post(url, {"mode": "one"})
    session.refresh_from_db()
    assert not session.require_liveness


def test_the_list_shows_open_sessions_and_counts(office, session, student, add_student, django_assert_max_num_queries):
    add_student("CS2")
    mark_by_face(session, student.pk, 0.9, "Yes")
    close_session(session)
    with django_assert_max_num_queries(8):
        html = office.get(reverse("attendance")).content.decode()
    assert "Data Structures" in html and "1 of 2" in re.sub(r"\s+", " ", html)
    assert '<span class="cell-note d-lg-none">Semester 3, section A</span>' in html  # a phone hides those columns


def test_closing_from_the_page(office, session, student):
    response = office.post(reverse("session_close", args=[session.pk]), follow=True)
    assert "1 student marked absent" in response.content.decode()
    assert Attendance.objects.get().attendance_status == "Absent"
    again = office.post(reverse("session_close", args=[session.pk]), follow=True)
    assert "This session is closed." in again.content.decode()


@pytest.mark.parametrize("demo", [True, False])
def test_refused_checks_have_a_list_in_demo_mode_only(office, session, settings, demo):
    settings.DEMO_MODE = demo
    html = office.get(reverse("session_live", args=[session.pk])).content.decode()
    assert ("Refused checks" in html) == demo


def test_a_closed_session_has_no_camera_page(office, session):
    close_session(session)
    assert office.get(reverse("session_live", args=[session.pk])).url == reverse("session_detail", args=[session.pk])


def test_correcting_a_mark_from_the_page(office, session, student):
    close_session(session)
    url = reverse("session_mark", args=[session.pk])
    page = office.post(url, {"student": student.pk, "status": "Present", "reason": ""}, follow=True).content.decode()
    assert "Enter the reason." in page and Attendance.objects.get().attendance_status == "Absent"
    page = office.post(url, {"student": student.pk, "status": "Present", "reason": "Came late"}, follow=True).content.decode()
    assert Attendance.objects.get().attendance_status == "Present"
    assert "Asha Verma marked present." in page
    assert AuditLog.objects.first().reason == "Came late"
    assert office.post(url, {"student": "x", "status": "Present", "reason": "y"}).status_code == 404


def test_marking_by_hand_without_leaving_the_camera_page(office, session, student):
    url = reverse("session_mark", args=[session.pk])
    data = {"student": student.pk, "status": "Present", "reason": "No registered face"}
    answer = office.post(url, data, headers={"accept": "application/json"}).json()
    assert answer["marked"][0]["name"] == "Asha Verma" and answer["counts"] == {"present": 1, "class": 1}
    answer = office.post(url, data, headers={"accept": "application/json"})
    assert answer.status_code == 409 and "already marked present" in answer.json()["error"]


# ---------- Who can be recognised in this class ----------


def words(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_the_camera_page_says_which_class_it_is_and_who_can_be_recognised(office, session, student, add_student, enrol):
    enrol(student, 1)
    enrol(add_student("CS2", name="Meera Nair"), 2)
    add_student("CS3", name="Kabir Shah")
    enrol(add_student("CS4", name="Zoya Khan", section="B"), 3)

    html = office.get(reverse("session_live", args=[session.pk])).content.decode()
    part = re.search(r'<section class="live-class".*?</section>', html, re.S).group()

    assert "B.Tech CSE, semester 3, section A" in words(part)
    assert "2 of 3 students have a registered face" in words(part)
    assert "Asha Verma" in part and "Meera Nair" in part
    assert "Kabir Shah" not in part and "Zoya Khan" not in html


def test_one_registered_face_is_counted_in_good_english(office, session, student, add_student, enrol):
    add_student("CS2")
    enrol(student, 1)
    assert "1 of 2 students has a registered face" in words(
        office.get(reverse("session_live", args=[session.pk])).content.decode()
    )


def test_an_unrecognised_face_comes_with_the_likely_reason(office, session, student):
    html = office.get(reverse("session_live", args=[session.pk])).content.decode()
    assert "This person may be in another class or not registered." in html


def test_a_face_from_another_class_is_never_named(office, session, student, add_student, enrol, engine, face):
    enrol(student, 1)
    enrol(add_student("CS4", name="Zoya Khan", section="B"), 2)
    engine.found = [face(2)]
    answers = [send(office, "session_picture", session.pk).json() for _ in range(5)]
    assert len(answers[-1]["strangers"]) == 1 and set(answers[-1]["strangers"][0]) == {"time", "score", "too_close"}
    assert not any(name in str(answers) for name in ("Zoya Khan", "CS4", "Asha Verma"))
    assert not Attendance.objects.exists()


def test_the_start_page_knows_the_registered_faces_of_each_class(
    office, admin, subject, student, add_student, enrol, django_assert_max_num_queries
):
    enrol(student, 1)
    add_student("CS2")
    enrol(add_student("CS3", section="B"), 2)
    withdrawn = add_student("CS4", section="B")
    enrol(withdrawn, 3)
    withdraw_consent(withdrawn, by=admin)
    set_student_status(add_student("CS5"), active=False, by=admin)
    add_student("CS6", section="C", semester=1)

    with django_assert_max_num_queries(10):
        html = office.get(reverse("session_start")).content.decode()

    faces = json.loads(re.search(r'<script id="class-faces" type="application/json">(.*?)</script>', html).group(1))
    assert faces == {str(subject.pk): {"A": [1, 2], "B": [1, 2]}}


def test_the_live_page_does_not_run_a_query_for_each_mark(office, session, student, add_student, django_assert_max_num_queries):
    for person in (student, *(add_student(f"CS{number}") for number in range(2, 12))):
        mark_by_face(session, person.pk, 0.9, Attendance.Liveness.PASSED)
    with django_assert_max_num_queries(12):
        html = office.get(reverse("session_live", args=[session.pk])).content.decode()
    assert "CS11" in html


# ---------- Camera pictures ----------


def test_a_picture_gets_an_answer(office, session, student, enrol, engine, face):
    enrol(student, 1)
    engine.found = [face(1)]
    response = send(office, "session_picture", session.pk)
    assert response.json()["message"] == "Hold still" and "no-store" in response["Cache-Control"]


@pytest.mark.parametrize("name", ["session_picture", "face_sample"])
def test_only_small_jpegs_are_accepted(office, session, student, admin, engine, name, monkeypatch):
    monkeypatch.setattr(camera, "PICTURES_PER_SECOND", 100)
    give_consent(student, by=admin)
    pk = session.pk if name == "session_picture" else student.pk
    assert send(office, name, pk, b"hello").status_code == 400
    assert send(office, name, pk, b"0" * (1024 * 1024 + 1)).status_code == 413
    assert send(office, name, pk, content_type="image/png").status_code == 415
    assert send(office, name, pk).status_code == 200


def test_too_many_pictures_per_second(office, session, student, engine, monkeypatch):
    monkeypatch.setattr(camera.time, "time", lambda: 1000.0)
    codes = [send(office, "session_picture", session.pk).status_code for _ in range(9)]
    assert codes == [200] * 8 + [429]


def test_pictures_for_a_closed_session_stop_the_camera(office, session, engine):
    close_session(session)
    response = send(office, "session_picture", session.pk)
    assert response.status_code == 409 and response.json() == {"error": "This session is closed.", "stop": True}


def test_pictures_need_the_form_token(admin, session, student):
    client = Client(enforce_csrf_checks=True)
    client.force_login(admin)
    assert send(client, "session_picture", session.pk).status_code == 403
    page = client.get(reverse("session_live", args=[session.pk])).content.decode()
    token = re.search(r'data-token="([^"]+)"', page)[1]
    assert send(client, "session_picture", session.pk, headers={"X-CSRFToken": token}).status_code in (200, 503)


def test_a_student_cannot_send_pictures_or_mark_anyone(client, session, student, admin):
    give_consent(student, by=admin)
    client.force_login(student.user)
    assert send(client, "session_picture", session.pk).status_code == 403
    assert send(client, "face_sample", student.pk).status_code == 403
    for name, pk in [("session_mark", session.pk), ("session_close", session.pk), ("session_mode", session.pk),
                     ("consent_give", student.pk), ("consent_withdraw", student.pk), ("face_save", student.pk)]:
        assert client.post(reverse(name, args=[pk])).status_code == 403
    assert not Attendance.objects.exists()


def test_a_crash_never_puts_the_picture_in_the_answer_or_the_log(office, session, student, monkeypatch, caplog, settings):
    settings.DEBUG = True

    def crash():
        raise RuntimeError("model broke")

    monkeypatch.setattr(face_engine, "get_engine", crash)
    response = send(office, "session_picture", session.pk)
    assert response.status_code == 500 and response["Content-Type"] == "application/json"
    assert set(response.json()) == {"error", "stop"}
    assert "model broke" in caplog.text and "JFIF" not in caplog.text


def test_missing_models_are_explained(office, session, student):
    face_engine.get_engine.cache_clear()
    response = send(office, "session_picture", session.pk)
    assert response.status_code == 503 and "download_models" in response.json()["error"]


def test_no_picture_is_written_anywhere(office, session, student, admin, engine, face, private_folder, monkeypatch):
    monkeypatch.setattr(camera, "PICTURES_PER_SECOND", 100)
    give_consent(student, by=admin)
    engine.found = [face(1)]
    send(office, "session_picture", session.pk)
    send(office, "face_sample", student.pk)
    assert list(private_folder.rglob("*")) == []


# ---------- Registered faces ----------


def test_the_camera_only_exists_after_consent(office, student):
    url = reverse("face_register", args=[student.pk])
    html = office.get(url).content.decode()
    assert "data-camera" not in html and "camera.js" not in html
    assert send(office, "face_sample", student.pk).status_code == 409

    office.post(reverse("consent_give", args=[student.pk]))
    assert not FaceConsent.objects.exists()  # the box has to be ticked
    office.post(reverse("consent_give", args=[student.pk]), {"agreed": "on"})
    assert FaceConsent.objects.get().student == student
    assert "data-camera" in office.get(url).content.decode()


def test_the_steps_are_done_once_a_face_is_registered(office, student, enrol, admin):
    url = reverse("face_register", args=[student.pk])
    give_consent(student, by=admin)
    html = office.get(url).content.decode()
    assert html.count('class="is-done"') == 0 and html.count('aria-current="step"') == 1
    enrol(student, 1)
    html = office.get(url).content.decode()
    assert html.count('class="is-done"') == html.count('<span class="visually-hidden"> (done)') == 5 and 'aria-current="step"' not in html


def test_withdrawing_from_the_page(office, student, enrol, private_folder):
    enrol(student, 1)
    page = office.post(reverse("consent_withdraw", args=[student.pk]), follow=True).content.decode()
    assert "Consent withdrawn" in page and "data-camera" not in page
    assert not StudentFace.objects.filter(status="Active").exists()


def test_the_face_list_shows_dates_and_status_but_never_numbers(office, student, enrol, add_student):
    other = add_student("CS2", name="Ravi Rao")
    face = enrol(student, 1)

    def names(**filters):
        response = office.get(reverse("face_list"), filters)
        assert face.face_embedding_path not in response.content.decode()
        return [row.user.name for row in response.context["page_obj"]]

    assert names() == ["Asha Verma", "Ravi Rao"]
    assert names(status="yes") == ["Asha Verma"]
    assert names(status="no") == ["Ravi Rao"] == names(q="ravi")
    html = office.get(reverse("face_list")).content.decode()
    assert "Registered" in html and "Not registered" in html
    assert other.faces.count() == 0


def test_the_student_page_links_to_the_face(office, student):
    html = office.get(reverse("student_detail", args=[student.pk])).content.decode()
    assert reverse("face_register", args=[student.pk]) in html and "Not registered" in html


def test_an_inactive_student_cannot_register(office, student, admin):
    from students.services import set_student_status

    give_consent(student, by=admin)
    set_student_status(student, active=False, by=admin)
    assert "data-camera" not in office.get(reverse("face_register", args=[student.pk])).content.decode()
