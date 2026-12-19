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

### Tests y lint

```bash
.venv/Scripts/python -m pytest
.venv/Scripts/ruff check .
```

Si existe `~/Downloads/Mangas (1).xlsx`, un test comprueba que la importación da los mismos totales que el Excel (314 tomos, 3.183,71 €, 27 faltantes, 285,90 € para acabar).

## Catálogo de manga publicado en España

`import_catalog` descarga el catálogo de las editoriales (tomos físicos con portada, enlace a su tienda y, cuando la hay, ISBN/precio/fecha) y lo enlaza con las series que los usuarios ya tenían.

```bash
.venv/Scripts/python manage.py import_catalog all          # todas
.venv/Scripts/python manage.py import_catalog milkyway     # una
.venv/Scripts/python manage.py import_catalog norma --limit 50 --dry-run
```

| Fuente | Cómo | Datos | Tiempo aprox. |
|---|---|---|---|
| `milkyway` | Shopify `products.json` | ISBN, precio, portada, tienda | segundos |
| `kibook` | PrestaShop (JSON + ficha) | ISBN (a veces), precio, autores, total | 2 min |
| `norma` | listado + JSON-LD de cada ficha | ISBN, precio, fecha, autores; compra en Norma Comics por ISBN | ~80 min la 1.ª vez, luego solo novedades |
| `ivrea` | página de cada serie | portadas de cada tomo, autor, estado y total | ~25 min |
| `ecc` | páginas de serie | precio, fecha, autores, portada | ~5 min |

Se respetan `robots.txt` y pausas entre peticiones. Solo se guardan datos factuales y se enlaza a la tienda de cada editorial; las portadas se muestran desde sus servidores. **Panini** está detrás de una sala de espera anti-bots (Queue-it) y no se importa. **Planeta** solo tiene su catálogo en un portal con login para librerías.

## Estructura

| App | Qué hace |
|---|---|
| `accounts` | Usuario, perfil y privacidad (pública / solo amigos / privada, mostrar precios, mostrar comentarios) |
| `collection` | Catálogo compartido (`Series`, `Publisher`), colección del usuario (`UserSeries`), tomos (`Volume`), estadísticas e importador de Excel |
| `social` | Amistades, perfiles, afinidad, club de lectura, fotos de compras, estantería del mes y moderación |

- `collection/views/` — un módulo por funcionalidad (panel, ficha de serie, escáner, deseos, «mi mes»…), cada uno con su fichero de tests en `tests/`.
- `collection/stats.py` — las cuentas del Excel: tomos, valor, media €/V, faltan, faltan en series activas, dinero para acabar, leídos.
- `collection/importer.py` — lee el Excel, interpreta comentarios como «falta 11 y 14» o «tengo el 4» y avisa de lo que no cuadra.
- En la ficha de una serie, tocar un tomo lo cicla: *lo tengo → leído → quitar*. El lápiz abre comentario, precio pagado y fecha.

## Cómo se ha desarrollado

Con **Claude Code** como asistente (los commits llevan `Co-Authored-By`). Las reglas para la IA están en [`AGENTS.md`](AGENTS.md) y la guía completa en [`docs/GUIA_DEL_PROYECTO.md`](docs/GUIA_DEL_PROYECTO.md): tests y lint en verde antes y después de cada cambio, un módulo y un fichero de tests por funcionalidad, privacidad comprobada en cada vista con datos de otro usuario y nada de esquivar protecciones de las webs de las editoriales.

## Producción

Variables de entorno: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DATABASE_URL` (PostgreSQL, p. ej. Supabase).

```bash
python manage.py collectstatic --noinput
python manage.py migrate
gunicorn config.wsgi
```
