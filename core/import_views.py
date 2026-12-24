"""The pages around core/excel.py: upload, look at the result, then confirm or cancel."""
import time
import uuid
from base64 import b64encode
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache

from accounts.mixins import AdminRequiredMixin

from .excel import ExcelImport, ImportFileError, build_workbook, check_file, read_rows
from .forms import ExcelUploadForm
from .models import AuditLog
from .services import record_audit

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
KEEP_SECONDS = 24 * 60 * 60
BAD_ROWS_SHOWN = 100  # the download has all of them
GOOD_ROWS_SHOWN = 10
STEPS = ["Choose a file", "Check the rows", "Done"]


def workbook_link(columns: tuple[str, ...], rows: list[list]) -> str:
    """A link that carries the whole file, so passwords never have to be stored for a later download."""
    return f"data:{XLSX_TYPE};base64,{b64encode(build_workbook(columns, rows)).decode()}"


def uploads_folder() -> Path:
    folder = settings.PRIVATE_DIR / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


class TemplateDownloadView(AdminRequiredMixin, View):
    definition: type[ExcelImport]

    def get(self, request):
        response = HttpResponse(build_workbook(self.definition.columns, []), content_type=XLSX_TYPE)
        file_name = f"{self.definition.name.lower()}-template.xlsx"
        response["Content-Disposition"] = f'attachment; filename="{file_name}"'
        return response


@method_decorator(never_cache, name="dispatch")
class ExcelImportView(AdminRequiredMixin, View):
    """Form fields other than the file are passed on to the definition as its options."""

    definition: type[ExcelImport]
    form_class = ExcelUploadForm
    upload_template = "core/import_upload.html"
    preview_template = "core/import_preview.html"
    done_template = "core/import_done.html"

    @property
    def session_key(self) -> str:
        return f"import_{self.definition.name.lower()}"

    def get(self, request):
        pending = self.find_pending()
        if not pending:
            return self.show_upload(self.form_class())
        result = self.check(pending)
        context = {
            "steps": STEPS,
            "result": result,
            "file_name": pending["name"],
            "row_name": self.definition.row_name,
            "columns": self.definition.columns,
            **self.preview_context(result),
            "bad": [
                {"number": row.number, "cells": self.cells(row, self.definition.name_columns), "reasons": row.reasons}
                for row in result.bad[:BAD_ROWS_SHOWN]
            ],
            "name_columns": self.definition.name_columns,
            "good": [
                {"number": row.number, "cells": self.cells(row, self.definition.columns)}
                for row in result.good[:GOOD_ROWS_SHOWN]
            ],
        }
        return render(request, self.preview_template, context | self.bad_rows(result))

    @staticmethod
    def cells(row, columns: tuple[str, ...]) -> list[str]:
        return [row.values[column] for column in columns]

    def post(self, request):
        actions = {"check": self.keep_upload, "import": self.confirm, "cancel": self.cancel}
        action = actions.get(request.POST.get("action"))
        return action() if action else HttpResponseBadRequest("Unknown action.")

    def keep_upload(self):
        form = self.form_class(self.request.POST, self.request.FILES)
        if not form.is_valid():
            return self.show_upload(form)
        options = form.cleaned_data
        file = options.pop("file")
        try:
            read_rows(file, self.definition.columns)
        except ImportFileError as error:
            form.add_error("file", str(error))
            return self.show_upload(form)
        self.forget_pending()
        remove_old_uploads()
        stored_name = f"{uuid.uuid4()}.xlsx"
        file.seek(0)
        (uploads_folder() / stored_name).write_bytes(file.read())
        self.request.session[self.session_key] = {"file": stored_name, "name": file.name, "options": options}
        return redirect(self.request.path)

    def confirm(self):
        pending = self.find_pending()
        if not pending:
            return redirect(self.request.path)
        with transaction.atomic():
            # Checked again, because the records may have changed since the preview.
            result = self.check(pending)
            if result.good:
                saved = self.definition(**pending["options"]).save(result.good, by=self.request.user)
                counts = {"file": pending["name"], "added": len(result.good), "left_out": len(result.bad)}
                record_audit(self.request.user, AuditLog.Action.EXCEL_IMPORTED, self.definition.name, new=counts)
                # Inside the transaction, so a page that can't be shown doesn't leave saved rows behind.
                context = {"steps": STEPS, "result": result, "row_name": self.definition.row_name}
                response = render(self.request, self.done_template, context | self.done_context(saved) | self.bad_rows(result))
        if not result.good:
            return redirect(self.request.path)
        self.forget_pending()
        return response

    def cancel(self):
        self.forget_pending()
        return redirect(self.request.path)

    def show_upload(self, form):
        return render(self.request, self.upload_template, {"form": form, "columns": self.definition.columns, "steps": STEPS})

    def preview_context(self, result) -> dict:
        return {}

    def done_context(self, saved) -> dict:
        return {}

    def check(self, pending: dict):
        with (uploads_folder() / pending["file"]).open("rb") as file:
            return check_file(file, self.definition(**pending["options"]))

    def bad_rows(self, result) -> dict:
        """The same columns with the reasons at the end, so the file can be fixed and uploaded again."""
        if not result.bad:
            return {}
        columns = self.definition.columns
        rows = [[*(row.values[column] for column in columns), row.number, " ".join(row.reasons)] for row in result.bad]
        return {"bad_rows_link": workbook_link((*columns, "Excel Row", "Reason"), rows)}

    def find_pending(self) -> dict | None:
        pending = self.request.session.get(self.session_key)
        return pending if pending and (uploads_folder() / pending["file"]).exists() else None

    def forget_pending(self) -> None:
        pending = self.request.session.pop(self.session_key, None)
        if pending:
            (uploads_folder() / pending["file"]).unlink(missing_ok=True)


def remove_old_uploads() -> None:
    """For files whose Admin neither confirmed nor cancelled."""
    for path in uploads_folder().glob("*.xlsx"):
        if time.time() - path.stat().st_mtime > KEEP_SECONDS:
            path.unlink(missing_ok=True)
