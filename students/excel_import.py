from typing import Any

from academics.models import Course, Department
from accounts.models import User
from core.excel import ExcelImport, ImportRow
from core.models import Status

from .forms import StudentDetailsForm, taken
from .models import Student
from .services import create_student


class StudentImport(ExcelImport):
    name = "Students"
    row_name = "student"
    columns = ("Roll Number", "Name", "Email", "Department", "Course", "Semester", "Section")
    name_columns = ("Roll Number", "Name")
    unique = {("roll_number",): "Roll Number {roll_number} is also in", ("email",): "Email {email} is also in"}
    code_columns = ("Roll Number",)

    def __init__(self, academic_year: str, admission_year: int):
        self.years = {"academic_year": academic_year, "admission_year": admission_year}

    def prepare(self, rows: list[ImportRow]) -> None:
        self.departments = {
            department.department_name.casefold(): department for department in Department.objects.all()
        }
        self.courses = {
            (course.department_id, course.course_name.casefold()): course
            for course in Course.objects.select_related("department")
        }
        users = User.objects.values_list("username", "email")
        self.usernames = {username.upper() for username, _ in users}
        self.emails = {email.lower() for _, email in users}

    def check_row(self, values: dict[str, str]) -> tuple[dict[str, Any], list[str]]:
        form = StudentDetailsForm({
            "roll_number": values["Roll Number"], "name": values["Name"], "email": values["Email"],
            "semester": values["Semester"], "section": values["Section"],
        })
        form.is_valid()
        data = form.cleaned_data
        reasons = [
            f"{form[field].label}: {error.messages[0]}"
            for field, errors in form.errors.as_data().items()
            for error in errors
            if error.code != "required"
        ]
        if data.get("roll_number") in self.usernames:
            reasons.append(taken(f"Roll number {data['roll_number']}"))
        if data.get("email") in self.emails:
            reasons.append(taken(data["email"]))

        course, problem = self.find_course(values["Department"], values["Course"])
        if problem:
            reasons.append(problem)
        elif course:
            data["course"] = course
            if data.get("semester") and course.semester_problem(data["semester"]):
                reasons.append(course.semester_problem(data["semester"]))
        return data, reasons

    def find_course(self, department_name: str, course_name: str) -> tuple[Course | None, str]:
        if not department_name:
            return None, ""
        department = self.departments.get(" ".join(department_name.split()).casefold())
        if not department:
            return None, f"Department {department_name} was not found."
        if department.status == Status.INACTIVE:
            return None, f"Department {department} is inactive."
        if not course_name:
            return None, ""
        course = self.courses.get((department.pk, " ".join(course_name.split()).casefold()))
        if not course:
            return None, f"Course {course_name} was not found in {department}."
        if course.status == Status.INACTIVE:
            return None, f"Course {course} is inactive."
        return course, ""

    def save(self, rows: list[ImportRow], by: User) -> list[tuple[Student, str]]:
        """Returns each new student with the temporary password."""
        return [create_student(**row.data, **self.years) for row in rows]
