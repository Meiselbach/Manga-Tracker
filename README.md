# MangaShelf

Tu colección de manga, organizada tomo a tomo: qué tienes, qué te falta, cuánto llevas invertido y cuánto cuesta terminar cada serie. Con modo oscuro, comentarios por tomo y amigos que pueden ver tu estantería.

Stack: **Django 6** · **HTMX** · CSS propio (sin build) · SQLite en local / PostgreSQL en producción.

## Arrancar en local

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt   # en macOS/Linux: .venv/bin/python
.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py runserver
```

Abre http://127.0.0.1:8000, crea una cuenta y usa **Importar Excel** desde el menú de usuario.

### Datos de prueba

```bash
.venv/Scripts/python manage.py seed_demo --excel "ruta/a/tu/Mangas.xlsx"
```

Crea los usuarios `demo` y `amigo` (ya amigos entre sí; la contraseña está en `collection/management/commands/seed_demo.py`) e importa el Excel en `demo`. Solo para desarrollo local.

### Tests

```bash
.venv/Scripts/python -m pytest
```

Si existe `~/Downloads/Mangas (1).xlsx`, un test comprueba que la importación da los mismos totales que el Excel (314 tomos, 3.183,71 €, 27 faltantes, 285,90 € para acabar).

## Estructura

| App | Qué hace |
|---|---|
| `accounts` | Usuario, perfil y privacidad (pública / solo amigos / privada, mostrar precios, mostrar comentarios) |
| `collection` | Catálogo compartido (`Series`, `Publisher`), colección del usuario (`UserSeries`), tomos (`Volume`), estadísticas e importador de Excel |
| `social` | Solicitudes de amistad, perfiles y reglas de quién puede ver qué |

- `collection/stats.py` — las cuentas del Excel: tomos, valor, media €/V, faltan, faltan en series activas, dinero para acabar, leídos.
- `collection/importer.py` — lee el Excel, interpreta comentarios como «falta 11 y 14» o «tengo el 4» y avisa de lo que no cuadra.
- En la ficha de una serie, tocar un tomo lo cicla: *lo tengo → leído → quitar*. El lápiz abre comentario, precio pagado y fecha.

## Producción

Variables de entorno: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DATABASE_URL` (PostgreSQL, p. ej. Supabase).

```bash
python manage.py collectstatic --noinput
python manage.py migrate
gunicorn config.wsgi
```
