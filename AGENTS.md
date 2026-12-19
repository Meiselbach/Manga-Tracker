# Instrucciones para asistentes de IA y colaboradores

Antes de cambiar nada, lee **[docs/GUIA_DEL_PROYECTO.md](docs/GUIA_DEL_PROYECTO.md)**: explica qué es MangaShelf, cómo está construido, por qué, y qué falta por hacer.

Resumen rápido:

- Django 6.1 + HTMX + CSS propio. Python 3.12+. Sin Node.
- Arrancar: `python -m venv .venv`, `pip install -r requirements-dev.txt`, `manage.py migrate`, `manage.py runserver`.
- Tests y lint: `python -m pytest` y `ruff check .` (deben pasar antes y después de cada cambio).
- Estructura: una funcionalidad = un módulo en `collection/views/` (o `social/`) + su `tests/test_<módulo>.py`. Si cambias algo importante, actualiza `docs/GUIA_DEL_PROYECTO.md`.
- Catálogo de editoriales: `python manage.py import_catalog <fuente|all>` — código en `collection/catalog/`.
- Reglas: respetar `robots.txt` y pausas en los importadores, nunca esquivar protecciones anti-bots, toda vista con datos de otro usuario pasa por `social.models.can_view_collection`, y los cambios en parsers llevan test con HTML de ejemplo.
