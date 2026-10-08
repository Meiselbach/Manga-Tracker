"""Import a collection from the original Excel sheet (MANGA / MANGAKA / EDITORIAL / ESTADO / TOMOS / TOTAL / ...)."""

import csv
import io
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation

from django.db import transaction
from openpyxl import load_workbook

from .models import Language, Publisher, Series, UserSeries, Volume

HEADERS = {
    "title": ("MANGA", "TITULO", "TÍTULO", "SERIE"),
    "author": ("MANGAKA", "AUTOR"),
    "publisher": ("EDITORIAL",),
    "status": ("ESTADO",),
    "owned": ("TOMOS",),
    "total": ("TOTAL",),
    "price": ("€/V", "PRECIO", "€/TOMO"),
    "comment": ("COMENTARIOS", "COMENTARIO", "NOTAS"),
    "read": ("LEIDOS", "LEÍDOS"),
    "owned_spec": ("TOMOS QUE TENGO",),  # our own CSV/Excel export: exact volume list
}

STATUS_MAP = {
    "COMPLETADO": UserSeries.Status.COMPLETED,
    "EMISION": UserSeries.Status.ONGOING,
    "EMISIÓN": UserSeries.Status.ONGOING,
    "EN PROCESO": UserSeries.Status.IN_PROGRESS,
    "DROPEADO": UserSeries.Status.DROPPED,
    "ABANDONADO": UserSeries.Status.DROPPED,
}

LANG_SUFFIX = re.compile(r"\s*\((DE|JP|JA|EN|FR|IT|CAT|CA)\)\s*$", re.IGNORECASE)
LANG_MAP = {
    "DE": Language.DE,
    "JP": Language.JA,
    "JA": Language.JA,
    "EN": Language.EN,
    "FR": Language.FR,
    "IT": Language.IT,
    "CAT": Language.CA,
    "CA": Language.CA,
}
MISSING_RE = re.compile(r"\bfalta(?:n)?\b(.*)", re.IGNORECASE)
HAVE_RE = re.compile(r"\btengo\b(.*)", re.IGNORECASE)


class WorkbookError(Exception):
    pass


@dataclass
class ImportRow:
    title: str
    author: str = ""
    publisher: str = ""
    language: str = Language.ES
    status: str = UserSeries.Status.IN_PROGRESS
    total: int | None = None
    price: str = "0.00"
    comment: str = ""
    owned_spec: str = ""
    read_spec: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


# --- volume range specs: "1-7, 9, 11-17" -------------------------------------------------


def parse_spec(spec: str, limit: int = 999) -> list[int]:
    numbers = set()
    for part in re.split(r"[,;\s]+", spec.replace(" - ", "-").strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)-(\d+)|(\d+)", part)
        if not m:
            raise ValueError(f"No entiendo «{part}»")
        if m.group(3):
            numbers.add(int(m.group(3)))
        else:
            a, b = sorted((int(m.group(1)), int(m.group(2))))
            numbers.update(range(a, b + 1))
    if any(n < 1 or n > limit for n in numbers):
        raise ValueError(f"Los tomos deben estar entre 1 y {limit}")
    return sorted(numbers)


def format_spec(numbers) -> str:
    nums = sorted(set(numbers))
    parts, i = [], 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        parts.append(str(nums[i]) if i == j else f"{nums[i]}-{nums[j]}")
        i = j + 1
    return ", ".join(parts)


# --- parsing -------------------------------------------------------------------------------


def _clean(value) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _int(value) -> int | None:
    try:
        return int(float(value)) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _price(value) -> str:
    try:
        return str(Decimal(str(value)).quantize(Decimal("0.01"))) if value not in (None, "") else "0.00"
    except InvalidOperation:
        return "0.00"


def _numbers(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", text)]


def guess_volumes(owned_count: int, total: int | None, comment: str, read_count: int):
    """Turn Excel counts (+ free-text comments like «falta 11 y 14») into exact volume numbers."""
    warnings = []
    owned = list(range(1, owned_count + 1))

    have = HAVE_RE.search(comment)
    missing = MISSING_RE.search(comment)
    if have and _numbers(have.group(1)):
        owned = sorted(set(_numbers(have.group(1))))
        if len(owned) != owned_count:
            warnings.append(
                f"El comentario dice que tienes {format_spec(owned)} pero la columna TOMOS dice {owned_count}."
            )
    elif missing and _numbers(missing.group(1)):
        gaps = set(_numbers(missing.group(1)))
        upper = total or (owned_count + len(gaps))
        candidates = [n for n in range(1, upper + 1) if n not in gaps]
        if len(candidates) < owned_count:
            # The counts can't be right if those volumes were missing: trust the numbers, flag the note.
            warnings.append(
                f"El comentario dice que falta {format_spec(gaps)}, pero la fila dice {owned_count} de {total}. "
                f"He marcado del 1 al {owned_count}; revísalo."
            )
        else:
            owned = candidates[:owned_count]
            if total and owned_count + len(gaps) != total:
                warnings.append(
                    f"Falta {format_spec(gaps)}, pero con {owned_count} de {total} deberían faltar "
                    f"{total - owned_count}. He supuesto los primeros disponibles, revísalo."
                )

    if total and owned and max(owned) > total:
        warnings.append(f"Hay tomos por encima del total ({total}).")

    read = owned[:read_count]
    if read_count > len(owned):
        warnings.append(f"Pone {read_count} leídos pero solo {len(owned)} tomos; he marcado leídos los que tienes.")
    return format_spec(owned), format_spec(read), warnings


def _header_map(row) -> dict[str, int]:
    found = {}
    for idx, cell in enumerate(row):
        label = _clean(cell).upper()
        for key, names in HEADERS.items():
            if key not in found and label in names:
                found[key] = idx
    return found


def parse_workbook(file) -> list[ImportRow]:
    """Read an uploaded .xlsx or .csv (Excel «Guardar como CSV» with ; or , and our own CSV export)."""
    name = (getattr(file, "name", "") or "").lower()
    if name.endswith(".csv"):
        return _parse_rows(_csv_rows(file))
    try:
        wb = load_workbook(file, data_only=True, read_only=True)
    except Exception as exc:  # openpyxl raises many exception types for bad files
        raise WorkbookError("No he podido abrir el archivo. ¿Es un .xlsx o un .csv?") from exc
    try:
        return _parse_rows(wb.worksheets[0].iter_rows(values_only=True))
    finally:
        wb.close()


def _csv_rows(file):
    raw = file.read()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise WorkbookError("No entiendo la codificación del CSV. Guárdalo como «CSV UTF-8».")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,	")
    except csv.Error:
        dialect = csv.excel
    return iter([tuple(row) for row in csv.reader(io.StringIO(text), dialect)])


def _parse_rows(rows) -> list[ImportRow]:
    cols = {}
    for row in rows:
        cols = _header_map(row)
        if "title" in cols:
            break
    if "title" not in cols:
        raise WorkbookError("No encuentro la fila de cabecera (una columna llamada MANGA).")

    def get(row, key):
        idx = cols.get(key)
        return row[idx] if idx is not None and idx < len(row) else None

    result = []
    for row in rows:
        title = _clean(get(row, "title"))
        if not title:
            continue
        language = Language.ES
        if m := LANG_SUFFIX.search(title):
            language = LANG_MAP[m.group(1).upper()]
            title = LANG_SUFFIX.sub("", title)

        status_raw = _clean(get(row, "status")).upper()
        owned_count = _int(get(row, "owned")) or 0
        total = _int(get(row, "total")) or None
        comment = _clean(get(row, "comment"))
        owned_spec, read_spec, warnings = guess_volumes(owned_count, total, comment, _int(get(row, "read")) or 0)
        if exact := _clean(get(row, "owned_spec")):
            try:
                owned = parse_spec(exact)
            except ValueError:
                warnings.append(f"No entiendo «{exact}» en TOMOS QUE TENGO; uso el número de tomos.")
            else:
                owned_spec, read_spec = format_spec(owned), format_spec(owned[: _int(get(row, "read")) or 0])
        status = STATUS_MAP.get(status_raw, UserSeries.Status.IN_PROGRESS)
        if status_raw and status_raw not in STATUS_MAP:
            warnings.append(f"Estado desconocido «{status_raw}», lo pongo En proceso.")

        result.append(
            ImportRow(
                title=title,
                author=_clean(get(row, "author")),
                publisher=_clean(get(row, "publisher")),
                language=language,
                status=status,
                total=total,
                price=_price(get(row, "price")),
                comment=comment,
                owned_spec=owned_spec,
                read_spec=read_spec,
                warnings=warnings,
            )
        )

    if not result:
        raise WorkbookError("El archivo no tiene ninguna serie.")
    return result


# --- saving --------------------------------------------------------------------------------


def find_or_create_series(user, *, title, author, publisher_name, language, total):
    publisher = None
    if publisher_name:
        publisher = Publisher.objects.filter(name__iexact=publisher_name).first()
        if publisher is None:
            publisher = Publisher.objects.create(name=publisher_name)
    series = Series.objects.filter(title__iexact=title, publisher=publisher, language=language).first()
    if series is None:
        series = Series.objects.create(
            title=title, author=author, publisher=publisher, language=language, total_volumes=total, created_by=user
        )
    elif total and not series.total_volumes:
        series.total_volumes = total
        series.save(update_fields=["total_volumes"])
    return series


@transaction.atomic
def apply_import(user, rows: list[dict]) -> tuple[int, int]:
    """Create/update entries from ImportRow dicts (possibly edited by the user). Returns (created, updated)."""
    created = updated = 0
    for row in rows:
        series = find_or_create_series(
            user,
            title=row["title"],
            author=row["author"],
            publisher_name=row["publisher"],
            language=row["language"],
            total=row["total"],
        )
        entry, was_created = UserSeries.objects.update_or_create(
            user=user,
            series=series,
            defaults={"status": row["status"], "price_per_volume": Decimal(row["price"]), "notes": row["comment"]},
        )
        created += was_created
        updated += not was_created

        owned = set(parse_spec(row["owned_spec"]))
        read = set(parse_spec(row["read_spec"]))
        entry.volumes.all().delete()
        Volume.objects.bulk_create(
            Volume(user_series=entry, number=n, owned=n in owned, read=n in read) for n in sorted(owned | read)
        )
    return created, updated
