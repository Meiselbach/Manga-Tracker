"""Import a collection from an Excel or CSV file, with a review step before saving."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from ..forms import ImportUploadForm
from ..importer import WorkbookError, apply_import, parse_spec, parse_workbook
from ..models import Language, UserSeries

SESSION_KEY = "import_rows"


@login_required
def import_upload(request):
    form = ImportUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            rows = parse_workbook(form.cleaned_data["file"])
        except WorkbookError as exc:
            form.add_error("file", str(exc))
        else:
            request.session[SESSION_KEY] = [r.to_dict() for r in rows]
            return redirect("import_review")
    return render(request, "collection/import_upload.html", {"form": form})


@login_required
def import_review(request):
    rows = request.session.get(SESSION_KEY)
    if not rows:
        return redirect("import_upload")

    errors = {}
    if request.method == "POST":
        selected = []
        for i, row in enumerate(rows):
            row = dict(row)
            row["include"] = bool(request.POST.get(f"include-{i}"))
            row["owned_spec"] = request.POST.get(f"owned-{i}", row["owned_spec"])
            row["read_spec"] = request.POST.get(f"read-{i}", row["read_spec"])
            if (status := request.POST.get(f"status-{i}")) in UserSeries.Status.values:
                row["status"] = status
            rows[i] = row
            if not row["include"]:
                continue
            try:
                owned = parse_spec(row["owned_spec"])
                parse_spec(row["read_spec"])
            except ValueError as exc:
                errors[i] = str(exc)
                continue
            if row["total"] and owned and max(owned) > row["total"]:
                row["total"] = max(owned)
            selected.append(row)
        request.session[SESSION_KEY] = rows
        if not errors:
            created, updated = apply_import(request.user, selected)
            del request.session[SESSION_KEY]
            messages.success(request, f"Importación hecha: {created} series nuevas, {updated} actualizadas.")
            return redirect("dashboard")

    languages = dict(Language.choices)
    return render(
        request,
        "collection/import_review.html",
        {
            "rows": [
                {**r, "i": i, "error": errors.get(i), "language_label": languages.get(r["language"])}
                for i, r in enumerate(rows)
            ],
            "statuses": UserSeries.Status.choices,
            "warning_count": sum(1 for r in rows if r["warnings"]),
            "has_errors": bool(errors),
        },
    )


@login_required
@require_POST
def import_cancel(request):
    request.session.pop(SESSION_KEY, None)
    return redirect("import_upload")
