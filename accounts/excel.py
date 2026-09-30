"""Export a user's collection as a real .xlsx, laid out like the spreadsheet collectors already use."""

from io import BytesIO

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from collection.models import UserSeries
from collection.stats import summarize, user_collection

HEADER_FILL = PatternFill("solid", fgColor="1D1B17")
HEADER_FONT = Font(bold=True, color="FFFAF3")
ACCENT = "D23C24"
EURO = '#,##0.00 "€"'
WANTED = [label for value, label in UserSeries.Status.choices if value in UserSeries.WANTED_STATUSES]


def _header(ws, labels, widths):
    ws.append(labels)
    for i, width in enumerate(widths, 1):
        cell = ws.cell(row=1, column=i)
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.row_dimensions[1].height = 22
    ws.freeze_panes = "A2"


def build_workbook(user) -> bytes:
    entries = list(user_collection(user).order_by("series__title"))
    wb = Workbook()

    # --- Sheet 1: one row per series, same columns as the original Excel ---------------------
    ws = wb.active
    ws.title = "Colección"
    _header(
        ws,
        ["MANGA", "MANGAKA", "EDITORIAL", "ESTADO", "TOMOS", "TOTAL", "FALTAN", "€/V", "€T", "LEIDOS", "DINERO PARA ACABAR", "TOMOS QUE TENGO", "NOTAS"],
        [40, 28, 22, 14, 8, 8, 8, 10, 11, 8, 18, 28, 40],
    )
    wanted = ",".join(f'D{{r}}="{label}"' for label in WANTED)
    for r, entry in enumerate(entries, start=2):
        s = summarize(entry)
        ws.append(
            [
                entry.series.title,
                entry.series.author,
                entry.series.publisher.name if entry.series.publisher else "",
                entry.get_status_display(),
                s.owned_count,
                s.total,
                f"=IF(F{r}=\"\",\"\",MAX(F{r}-E{r},0))",
                float(entry.price_per_volume),
                f"=E{r}*H{r}",
                s.read_count,
                f"=IF(AND(F{r}<>\"\",OR({wanted.format(r=r)})),G{r}*H{r},0)",
                ", ".join(map(str, s.owned_numbers)),
                entry.notes,
            ]
        )
        for col in ("H", "I", "K"):
            ws[f"{col}{r}"].number_format = EURO
    last = max(len(entries) + 1, 2)
    ws.auto_filter.ref = f"A1:M{last}"
    # Highlight missing volumes in series the user is still collecting.
    ws.conditional_formatting.add(
        f"G2:G{last}", FormulaRule(formula=[f"AND(G2>0,OR({','.join(f'$D2=\"{w}\"' for w in WANTED)}))"], font=Font(color=ACCENT, bold=True))
    )

    # --- Sheet 2: the same totals the original sheet had, as live formulas -------------------
    summary = wb.create_sheet("Resumen")
    rows = [
        ("TOTAL MANGAS", f"=SUM(Colección!E2:E{last})", None),
        ("TOTAL DINERO", f"=SUM(Colección!I2:I{last})", EURO),
        ("AVG €/V", "=IF(B1=0,0,B2/B1)", EURO),
        ("FALTAN TOTAL", f"=SUM(Colección!G2:G{last})", None),
        ("FALTAN QUIERO", "=" + "+".join(f'SUMIFS(Colección!G2:G{last},Colección!D2:D{last},"{w}")' for w in WANTED), None),
        ("DINERO PARA ACABAR", f"=SUM(Colección!K2:K{last})", EURO),
        ("LEÍDOS", f"=SUM(Colección!J2:J{last})", None),
        ("% LEÍDO", "=IF(B1=0,0,B7/B1)", "0%"),
        ("SERIES", f"=COUNTA(Colección!A2:A{last})", None),
    ]
    for i, (label, formula, fmt) in enumerate(rows, start=1):
        summary.cell(row=i, column=1, value=label).font = Font(bold=True)
        cell = summary.cell(row=i, column=2, value=formula)
        if fmt:
            cell.number_format = fmt
    summary.column_dimensions["A"].width = 24
    summary.column_dimensions["B"].width = 16
    summary.cell(row=len(rows) + 2, column=1, value=f"Exportado de MangaShelf el {timezone.localdate():%d/%m/%Y}").font = Font(italic=True, color="8F887B")

    # --- Sheet 3: one row per volume with its details and comment --------------------------------
    vols = wb.create_sheet("Tomos")
    _header(vols, ["MANGA", "TOMO", "LO TENGO", "LEÍDO", "PRECIO PAGADO", "FECHA DE COMPRA", "COMENTARIO"], [40, 8, 10, 8, 14, 16, 60])
    for entry in entries:
        for v in entry.volumes.all():
            vols.append(
                [
                    entry.series.title,
                    v.number,
                    "Sí" if v.owned else "",
                    "Sí" if v.read else "",
                    float(v.price_paid) if v.price_paid is not None else None,
                    v.acquired_on,
                    v.comment,
                ]
            )
            vols.cell(row=vols.max_row, column=5).number_format = EURO
            vols.cell(row=vols.max_row, column=6).number_format = "DD/MM/YYYY"

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
