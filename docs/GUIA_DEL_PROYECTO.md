# MangaShelf — Guía completa del proyecto

> Documento de traspaso. Está pensado para que **cualquier programador o asistente de IA** pueda entender el proyecto sin haber estado en su creación: qué es, qué hay hecho, **por qué** se hizo así, cómo funciona cada pieza, cómo ejecutarlo y qué falta por hacer (y cómo hacerlo).
>
> Última actualización: 29 de septiembre de 2026.

---

## Índice

1. [Qué es y para quién](#1-qué-es-y-para-quién)
2. [Estado actual en una página](#2-estado-actual-en-una-página)
3. [Cómo arrancarlo](#3-cómo-arrancarlo)
4. [Stack y decisiones técnicas (con el porqué)](#4-stack-y-decisiones-técnicas-con-el-porqué)
5. [Estructura del código](#5-estructura-del-código)
6. [Modelo de datos](#6-modelo-de-datos)
7. [Funcionalidades y cómo están implementadas](#7-funcionalidades-y-cómo-están-implementadas)
8. [El catálogo de editoriales (importadores)](#8-el-catálogo-de-editoriales-importadores)
9. [Diseño visual](#9-diseño-visual)
10. [Tests](#10-tests)
11. [Despliegue a producción](#11-despliegue-a-producción)
12. [Problemas conocidos y deuda técnica](#12-problemas-conocidos-y-deuda-técnica)
13. [Hoja de ruta (qué falta y cómo hacerlo)](#13-hoja-de-ruta-qué-falta-y-cómo-hacerlo)
14. [Contexto de negocio](#14-contexto-de-negocio)
15. [Reglas para quien continúe (humano o IA)](#15-reglas-para-quien-continúe-humano-o-ia)

---

## 1. Qué es y para quién

**MangaShelf** es una web para coleccionistas de **manga físico publicado en España**. Sustituye a la hoja de Excel con la que el autor del proyecto llevaba su colección (102 series, 314 tomos).

Permite:

- Registrar qué series y **qué tomos concretos** tienes (no solo "16 de 20", sino cuáles).
- Marcar tomos como **leídos** y dejar un **comentario por tomo** (más precio pagado y fecha de compra).
- Ver las **mismas cuentas que hacía el Excel**: total de tomos, dinero invertido, precio medio, tomos que faltan, **dinero para acabar las series activas**, % leído.
- **Amigos**: enviar solicitudes, ver colecciones de amigos respetando su privacidad.
- **Catálogo** de manga editado en España con **portadas reales** y **enlace a la tienda de cada editorial**, importado automáticamente de las webs de las editoriales.
- Modo **claro/oscuro**, diseño cuidado, usable en móvil.

Público objetivo: coleccionistas en España (luego mundo hispanohablante, luego inglés). Ver [§14](#14-contexto-de-negocio).

---

## 2. Estado actual en una página

| Área | Estado |
|---|---|
| Cuentas (registro, login, logout, ajustes de perfil y privacidad) | ✅ Hecho |
| Colección: añadir/editar/quitar series, vista estantería y vista tabla tipo Excel, filtros y orden | ✅ Hecho |
| Ficha de serie: rejilla de tomos (tocar = tengo → leído → quitar), comentario/precio/fecha por tomo, marcar rangos | ✅ Hecho |
| Panel con estadísticas (idénticas al Excel) | ✅ Hecho y verificado con el Excel real |
| Importar Excel con revisión previa y detección de incoherencias | ✅ Hecho |
| Amigos, perfiles, privacidad (pública / amigos / privada; ocultar precios/comentarios) | ✅ Hecho |
| Catálogo de editoriales con portadas y enlaces de compra | ✅ Milky Way, Kibook, Norma Editorial, Ivrea, ECC |
| Panini, Planeta Cómic | ❌ Bloqueados (ver [§8.7](#87-editoriales-no-importadas-y-por-qué)) |
| Escáner de código de barras / añadir por ISBN (`/escanear/`) | ✅ Hecho (cámara: `BarcodeDetector` o ZXing; necesita https) |
| Calendario de novedades (`/novedades/`), lista de deseos con prioridad (`/deseos/`) | ✅ Hecho |
| Opiniones con estrellas, fichas de autor (`/autor/<nombre>/`), Descubre (`/descubre/`) | ✅ Hecho |
| Estadísticas (`/estadisticas/`), «Qué leen tus amigos», tarjeta para compartir (`/u/<usuario>/tarjeta.png`) | ✅ Hecho |
| Pila de pendientes (`/pendientes/`), avisos de tomos nuevos (`/avisos/` + email), Mi año en manga (`/mi-ano/`), modo sin conexión (service worker) | ✅ Hecho |
| Login con Google (django-allauth) | ✅ Hecho; se activa con `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` |
| Verificación de email, recuperar/cambiar contraseña, límite de intentos de login | ✅ Hecho |
| Exportar colección (Excel con fórmulas, CSV, JSON) y borrar cuenta (RGPD) | ✅ Hecho |
| Aviso legal, privacidad y cookies; página 404/500; sugerencias y reportes de datos; vincular serie con catálogo | ✅ Hecho (rellenar datos del titular en variables de entorno) |
| App instalable (PWA: manifest + iconos) | ✅ Básica |
| Despliegue en internet | ❌ Pendiente (preparado para ello) |
| Tests automáticos | ✅ 55 tests, todos pasan |

---

## 3. Cómo arrancarlo

Requisitos: **Python 3.12+** (desarrollado con 3.14) y git. No hace falta Node.

```bash
git clone https://github.com/Meiselbach/Manga-Tracker.git
cd Manga-Tracker
python -m venv .venv
# Windows:
.venv/Scripts/python -m pip install -r requirements-dev.txt
# macOS / Linux:  .venv/bin/python -m pip install -r requirements-dev.txt

.venv/Scripts/python manage.py migrate
.venv/Scripts/python manage.py runserver
```

Abre http://127.0.0.1:8000.

Datos de prueba (usuarios `demo` y `amigo`, ya amigos entre sí; contraseña en `collection/management/commands/seed_demo.py`, **solo para local**):

```bash
.venv/Scripts/python manage.py seed_demo --excel "ruta/a/Mangas.xlsx"
```

Cargar el catálogo de editoriales:

```bash
.venv/Scripts/python manage.py import_catalog all        # o: milkyway | kibook | norma | ivrea | ecc
```

Tests:

```bash
.venv/Scripts/python -m pytest
```

Panel de administración de Django: crea un superusuario con `manage.py createsuperuser` y entra en `/admin/`.

---

## 4. Stack y decisiones técnicas (con el porqué)

| Pieza | Elección | Por qué |
|---|---|---|
| Lenguaje | **Python** | Lo pidió el autor. |
| Framework | **Django 6.1** | Trae usuarios, login, ORM, migraciones, formularios y panel de admin. Para un producto de un solo desarrollador es lo que más ahorra. Django 6 trae además *template partials* (`{% partialdef %}`), clave para HTMX. |
| Interactividad | **HTMX 2** (CDN) + un poco de JS propio (`static/js/app.js`) | Evita un frontend separado en React. Marcar un tomo, abrir el diálogo de comentario o filtrar la colección se hace sin recargar la página, devolviendo HTML desde Django. |
| Estilos | **CSS propio** (`static/css/app.css`) con variables | Se planteó Tailwind, pero añade un paso de compilación. El CSS con variables (tokens) cubre claro/oscuro sin herramientas extra y el despliegue es trivial. |
| Base de datos | **SQLite** en local, **PostgreSQL** en producción | `dj-database-url` lee `DATABASE_URL`; sin ella usa SQLite. Supabase o Railway sirven para Postgres. |
| Ficheros estáticos | **WhiteNoise** | Sirve el CSS/JS en producción sin Nginx. |
| Excel | **openpyxl** | Lee `.xlsx` directamente. |
| HTTP de los importadores | `urllib` de la librería estándar | Sin dependencias; una clase `Http` añade pausas entre peticiones y reintentos. |
| Tests | **pytest + pytest-django** | Rápidos y legibles. |

Decisiones de producto importantes:

1. **Cada tomo es una fila (`Volume`)**, no un contador. Es lo que permite comentar tomo a tomo y saber exactamente cuáles faltan. Solo se guarda fila si el tomo tiene algo (lo tengo, leído, comentario, precio o fecha); si se queda "en blanco" se borra.
2. **Catálogo compartido**: `Series` es común a todos los usuarios; lo personal está en `UserSeries` y `Volume`. Dos usuarios con "Berserk – Panini" apuntan a la misma `Series`. Esto hace que el catálogo crezca con el uso.
3. **Una `Series` es una edición concreta**: "Berserk – Panini – castellano" y "Berserk Maximum" son series distintas. Las ediciones especiales de un mismo tomo (p. ej. "Vol. 9 Edición especial") son **variantes** del tomo, no series nuevas.
4. **Solo manga físico editado en España**. Por eso el catálogo se saca de las webs de las editoriales españolas y no de bases como AniList o MangaDex (además, AniList prohíbe expresamente su uso en apps de seguimiento de manga y la recolección masiva).
5. **Los 4 estados del Excel se mantienen** (En proceso, Emisión, Completado, Dropeado) para que el usuario se sienta en casa. "Dinero para acabar" y "Faltan quiero" solo cuentan *En proceso* y *Emisión*, igual que la fórmula del Excel.

---

## 5. Estructura del código

```
config/                 Ajustes de Django (settings.py), URLs raíz, WSGI/ASGI
accounts/               Usuario propio (User), registro, ajustes/privacidad
collection/             Núcleo: catálogo, colección, tomos, estadísticas, importadores
  models.py             Publisher, Series, UserSeries, Volume, CatalogVolume
  stats.py              Cálculos (las fórmulas del Excel) → SeriesSummary, CollectionStats
  importer.py           Importador del Excel del usuario
  views/                Vistas, un módulo por funcionalidad (cada uno con su docstring)
    dashboard.py        Inicio, panel y lista de la colección (filtros y orden)
    series.py           Ficha de una serie: añadir, editar, borrar, tomos (HTMX)
    catalog.py          Catálogo de editoriales y vincular tu serie
    importing.py        Importar Excel/CSV con paso de revisión
    scanner.py          Escáner / añadir por ISBN (incluye ISBN desconocidos)
    wishlist.py         Lista de deseos y lista de regalos compartible
    reading.py          Pila de pendientes y marcar leídos
    wrapups.py          «Mi mes» y «Mi año en manga» (+ imagen para compartir)
    releases.py, reviews.py, authors.py, discover.py, statistics.py,
    notifications.py, gems.py, volume_comments.py, helpers.py
  forms.py              Formularios (serie, tomo, marcar varios, subir Excel)
  catalog/              Importadores de catálogos de editoriales
    base.py             Product, Source, Http, split_title/tidy_title, ingest()
    shopify.py          Tiendas Shopify (Milky Way)
    prestashop.py       Tiendas PrestaShop (Kibook)
    norma.py            Norma Editorial
    ivrea.py            Editorial Ivrea
    ecc.py              ECC Ediciones
    sources.py          Registro de fuentes para el comando
  management/commands/
    import_catalog.py   python manage.py import_catalog <fuente|all>
    seed_demo.py        Usuarios de prueba
  templatetags/manga.py Filtros: euro, status_class, status_bg, lang_badge, thumb…
social/                 Amistades, perfiles públicos, reglas de visibilidad
templates/              HTML (Django templates + partials para HTMX)
static/css/app.css      Todo el diseño (tokens de color, claro/oscuro)
static/js/app.js        Tema, diálogo modal, toasts, confirmaciones
tests/                  pytest, un fichero por funcionalidad (test_<módulo>.py)
docs/                   Esta guía
data/                   (ignorado por git) logs de importación, copias de BD, datasets
```

---

## 6. Modelo de datos

```
User (accounts)                        Publisher
  username, display_name, bio            name (único sin mayúsculas), website
  visibility: public|friends|private         │
  show_prices, show_notes                    │ 1..n
      │                                      ▼
      │ 1..n                           Series  (edición concreta, COMPARTIDA)
      ▼                                  title, author, publisher, language,
UserSeries  ─────────── n..1 ──────────▶  total_volumes, cover_url, shop_url,
  user, series,                           original_title, demographic,
  status (in_progress|ongoing|            source ("" si la creó un usuario)
          completed|dropped)                 │
  price_per_volume, notes                    │ 1..n
      │                                      ▼
      │ 1..n                           CatalogVolume (tomo publicado, de una editorial)
      ▼                                  number, variant, title, isbn, price,
Volume (estado del tomo PARA ESE USUARIO)  cover_url, shop_url, release_date,
  number, owned, read,                    source + source_id (únicos juntos)
  price_paid, acquired_on, comment

Friendship (social)
  from_user, to_user, status: pending|accepted
```

Detalles:

- `Series.total_volumes` puede ser `null` (se desconoce). Los importadores **solo lo suben, nunca lo bajan**.
- `Volume` no tiene fila si el tomo está vacío. `stats.summarize()` calcula todo en Python a partir de los tomos precargados (`prefetch_related`), lo que es suficiente para colecciones de cientos de series.
- El **valor** de un tomo es `price_paid` si existe; si no, `UserSeries.price_per_volume` (igual que `€/V` del Excel).
- `CatalogVolume` es independiente de `Volume`: el primero dice "este tomo existe y cuesta X"; el segundo dice "este usuario lo tiene/leyó".

---

## 7. Funcionalidades y cómo están implementadas

### 7.1 Panel (`/panel/`)
`collection.views.dashboard` → `build_dashboard_context`. Muestra tomos, valor, "para acabar", estados, editoriales, mangakas, series más valiosas, series a punto de completar y actividad reciente. Todo sale de `stats.collection_stats()`.

### 7.2 Colección (`/coleccion/`)
Estantería (portadas) o tabla idéntica al Excel con fila de totales. Los filtros son un formulario que HTMX envía con `hx-select="#results"` (la vista devuelve la página entera y HTMX recorta). La vista elegida se recuerda en una cookie.

### 7.3 Ficha de serie (`/serie/<id>/`)
- Cada tomo es un botón. `POST /serie/<id>/tomo/<n>/ciclo/` cambia el estado (nada → tengo → tengo+leído → nada) y devuelve **el tomo** re-renderizado más, *out-of-band*, los números de cabecera y la lista de comentarios. Esto usa los *partials* de Django 6: `series_detail.html#tile`, `#series_numbers`, `#volume_notes`.
- El lápiz abre `volume_form.html` en un `<dialog>` (HTMX carga el contenido; `app.js` abre el diálogo y lo cierra con el evento `closeModal` que manda la respuesta).
- Si la serie tiene catálogo, cada tomo muestra **su portada**: en color si lo tienes, en gris si no y con borde rojo si te falta en una serie activa. Debajo, "Te faltan: Tomo 8 · 9,00 € ↗" enlaza a la tienda.
- "Marcar varios" acepta rangos (`1-10, 12`) → `series_bulk`.

### 7.4 Añadir / editar serie
`series_form.html`. Mientras escribes el título, HTMX consulta `/coleccion/buscar/` y sugiere series del catálogo; elegir una rellena y bloquea los datos compartidos. Si una serie la tienen varios usuarios, su título/editorial/idioma no se pueden cambiar desde una colección (sí el total y la portada).

### 7.5 Importar el Excel (`/importar/`)
`collection/importer.py`:
1. Busca la fila de cabecera por nombres (`MANGA`, `MANGAKA`, `EDITORIAL`, `ESTADO`, `TOMOS`, `TOTAL`, `€/V`, `COMENTARIOS`, `LEIDOS`); el orden de columnas da igual.
2. Convierte "16 de 20" en tomos `1-16`. Interpreta comentarios: *"falta 11 y 14"*, *"falta el 1"*, *"tengo el 4"*. Si el comentario contradice los números, **se fía de los números y avisa**.
3. Detecta idioma por sufijo `(DE)`, `(JP)`…
4. Muestra una **pantalla de revisión** editable (los datos viven en la sesión) antes de guardar.
5. Reimportar actualiza, no duplica.

Verificado con el Excel real: 314 tomos, 3.183,71 €, 27 faltantes en activas, 285,90 € para acabar (test `test_real_excel_matches_its_own_totals`, se salta si el fichero no existe).

### 7.6 Amigos y privacidad
`social/models.py`: `Friendship` con estados *pending/accepted*; una solicitud cruzada se acepta sola. `can_view_collection(viewer, owner)` es la **única** regla de visibilidad: dueño → sí; pública → sí; solo amigos → si hay amistad aceptada; privada → no. Precios y comentarios de otros solo se ven si el dueño activó `show_prices` / `show_notes`.

### 7.7 Catálogo (`/catalogo/`)
Todas las series con tomos de editorial, buscables y filtrables, con portada y "✓ Tuya" si ya la tienes. La ficha (`/catalogo/<id>/`) muestra todas las portadas con precio (clic → tienda) y el botón "Añadir a mi colección" (precio por tomo precargado con la mediana del catálogo).

---

### 7.8 Funciones de uso diario (código en `collection/views/`, `social/activity.py`, `social/card.py`)
- **Escáner**: busca el ISBN en `CatalogVolume.isbn` (convierte ISBN-10); «Añadir» crea la serie en tu colección si no la tenías y quita el tomo de deseos.
- **Novedades**: tomos del catálogo con `release_date` entre −45 y +120 días; «De mis series» o «Todas».
- **Deseos** (`Wish`): tomo concreto o serie, 3 prioridades, total con el PVP del catálogo. Marcar un tomo como tuyo lo quita solo.
- **Opiniones** (`Review`): 1–5★, texto opcional, aviso de spoilers, botón de reportar. Visibles para usuarios registrados.
- **Descubre**: puntúa los tomos 1 que no tienes por autores, editoriales y demografía de tu colección (ponderado por tomos y tus estrellas) + media de la comunidad; modo «Sorpréndeme» aleatorio.
- **Estadísticas**: tomos y gasto por mes (según `Volume.created_at` o fecha de compra), editoriales, dinero, mangakas, año de publicación, demografía, series activas. Barras de un solo color con valor y tooltip, y vista de tabla.
- **Actividad de amigos**: se genera sola a partir de `Volume.created_at` y `Volume.read_on` (se rellena al marcar «leído») y de las opiniones; respeta `can_view_collection`.
- **Tarjeta para compartir**: PNG 1080×1350 con Pillow (6 portadas, sello 完, cifras; precios solo si `show_prices`). Caché 1 h. Es también la imagen de vista previa del perfil. En producción, las fuentes de Windows no existen: copiar `georgia*.ttf`/una fuente CJK a `static/fonts/` o usar otras libres.

### 7.9 Pendientes, avisos, resumen anual y sin conexión
- **Pendientes** (`features.to_read`): tomos tuyos sin leer, excluyendo series dropeadas; primero las series que ya estás leyendo. «¿Qué leo ahora?» sugiere el siguiente tomo; ~40 min por tomo para las horas.
- **Avisos** (`collection/notify.py`, modelo `Notification`): tras cada `import_catalog`, por cada tomo nuevo (edición normal) de una serie que ya tenía catálogo, se avisa a quien la tiene y no la ha dropeado ni tiene ese tomo. La primera importación de una editorial no avisa (evita miles de avisos). Campana con contador; email resumen si `User.email_notifications` (Ajustes). Programar `import_catalog all` (p. ej. diario) en producción hace que lleguen.
- **Mi año en manga** (`features.year_summary`, `collection/year_card.py`): tomos añadidos/leídos/gasto del año (fecha de compra o de alta), series empezadas/completadas, mangaka/editorial/mes/serie destacada, favorita por estrellas, gráfico mensual e imagen 1080×1920 para historias. En enero muestra el año anterior.
- **Sin conexión** (`static/sw.js`, servido en `/sw.js`): red primero para páginas (guarda copia), caché para estáticos, portadas con *stale-while-revalidate* (máx. 500). Con sesión iniciada guarda una vez al día `offline/urls.json` (panel, colección, pendientes, deseos y cada serie tuya); botón manual en Ajustes. Sin conexión: banner y formularios bloqueados (solo lectura). Al cerrar sesión se borran las copias.

### 7.10 Alta de ISBN desconocidos, lista de regalos, CSV, presupuesto y donaciones
- **ISBN que no está en el catálogo** (`collection/isbn_sources.py`, `features.isbn_create`): el escáner busca en Google Books (fiable con `GOOGLE_BOOKS_API_KEY`; sin clave la cuota compartida suele agotarse) y, si falla, en Open Library. Rellena serie, tomo (con `split_title`), mangaka, editorial, año y portada; el usuario confirma y el tomo entra en el catálogo con `source="user"` y en su colección. Resultado en caché un día. Los ficheros de la BNE (`data/bne/`) no se usan: casi solo tienen el ISBN de la obra completa, no el de cada tomo.
- **Lista de regalos** (`features.wishlist_share`, `gift_list`, `gift_reserve`): enlace secreto `/regalos/<token>/` a tu lista de deseos, sin necesidad de cuenta. Quien regala apunta el tomo (con nombre opcional) para no repetir; el dueño nunca ve las reservas. «Dejar de compartir» invalida el enlace y borra las reservas. No se indexa (`noindex`) ni se guarda para modo sin conexión.
- **Importar CSV** (`importer.parse_workbook`): además de .xlsx, acepta .csv con `;` o `,` (UTF-8 o Windows-1252). Con la columna `TOMOS QUE TENGO` (la de nuestra exportación) usa la lista exacta de tomos.
- **Presupuesto mensual** (`collection/budget.py`, `User.monthly_budget`): tarjeta en el panel con lo gastado este mes (fecha de compra o de alta), lo que sale este mes de tus series activas y aviso si te pasarías.
- **Donaciones**: si existe `DONATION_URL` (p. ej. Ko-fi), aparece «Invítame a un tomo» en el pie y en Ajustes.

### 7.11 Comunidad (código en `social/`)
- **Afinidad** (`social/affinity.py`): % de parecido entre colecciones (obras en común aunque sea otra edición, mangakas en común y notas parecidas en las series que ambos puntuaron). En la lista de amigos y en el perfil, con «X te recomienda» (sus favoritas que tú no tienes). Solo se calcula si puedes ver su colección.
- **Seguir mangakas** (`AuthorFollow`, `notify.notify_followed_authors`): botón en la página de autor. Tras cada importación, avisa de lanzamientos recientes o próximos (≤60 días atrás) de ese autor en series que aún no tienes.
- **Bloquear y denunciar** (`Block`, `Report`): bloquear oculta tu perfil a esa persona (404), rompe la amistad, impide solicitudes y oculta sus reseñas y mensajes. Las denuncias se revisan en el admin (Social → Reports). Obligatorio antes de abrir contenido de usuarios (DSA).
- **Club MangaShelf** (`social/club.py`, `ClubPick`): una lectura al mes elegida en el admin (tomo único o serie de 3 tomos como máximo). Apuntarse, marcar «terminado» y un chat que se abre la última semana del mes solo para quien lo ha terminado (sin spoilers). Mensajes ocultables desde el admin.
- **Fotos de compras** (`social/posts.py`, `PurchasePost`): foto con nota y serie opcional, en la página de Amigos y en el perfil, con «me gusta». Se reescala (máx. 1600 px), se reconvierte a JPEG sin EXIF (sin GPS) y respeta la privacidad de la colección. Se guardan en `MEDIA_ROOT`: en producción hace falta un disco persistente o un almacenamiento de objetos (Cloudflare R2 con `django-storages`).

- **Estantería del mes** (`social/shelf_contest.py`, `ShelfVote`): las fotos marcadas «Es mi estantería» de perfiles públicos participan en el concurso del mes. Un voto por persona y mes (se puede cambiar; no vale votarse). La ganadora del mes anterior (más votos; en empate, quien llegó antes) sale en `/estanteria-del-mes/` y en el panel.

- **Agotado y reedición** (`CatalogVolume.available`, `notify.notify_stock_changes`): si la fuente dice si hay stock (`Product.available`), `ingest` guarda los cambios y avisa «Se ha agotado» / «Vuelve a estar disponible» a quien aún quiere ese tomo (lista de deseos, o serie activa sin ese número). De momento solo Milky Way (Shopify, `variants[0].available`); Norma reutiliza fichas ya importadas y no refresca el stock. Etiqueta «agotado» en catálogo, ficha y lista de deseos.

- **Opiniones por tomo** (`collection/views/volume_comments.py`, `VolumeComment`): nota (1–5) y comentario por tomo, uno por persona y tomo. Solo puedes opinar de un tomo que has marcado como leído, y solo ves las opiniones de los tomos que has leído (los demás aparecen con candado y el número de comentarios). En la ficha de tu serie y en la de un amigo. Ocultables desde el admin.

- **Mi mes en manga** (`features.month_summary`, `/mi-mes/`): resumen mensual (tomos nuevos con sus portadas, leídos, horas, gasto comparado con el mes anterior, series empezadas y completadas, serie más leída, mangaka y mejor nota) e imagen 1080×1920 con el mismo diseño que la anual. Los primeros 5 días del mes muestra el mes anterior.

- **Joyas de la estantería** (`collection/views/gems.py`, `Volume.gem`, `Volume.gem_photo`): en el formulario de cada tomo se marca si es primera edición, especial, firmado o difícil de encontrar, con foto opcional como prueba (mismo tratamiento que las fotos de compras). `/joyas/<usuario>/` las muestra (respeta la privacidad) junto a «Lo pillaste a tiempo»: tomos que tienes y que la editorial agotó después de comprarlos.

## 8. El catálogo de editoriales (importadores)

### 8.1 Por qué existe
No hay ninguna base de datos abierta y completa de manga **publicado en España**. Se investigó:
- **AniList**: excelente, pero sus condiciones prohíben usarla en apps de seguimiento de manga y la recolección masiva. **Descartada.**
- **Wikidata**: libre (CC0), 18.000 obras, pero no sabe qué se publicó en España. **Descartada como base.**
- **Biblioteca Nacional de España** (datos abiertos, CC BY 4.0): solo tenía 45 de las 102 series del autor, registros por serie y no por tomo, y datos hasta 2022. **Útil como mucho de complemento.**
- **Webs de las editoriales**: tienen exactamente lo que queremos (tomos físicos, portada, precio, a veces ISBN). **Elegida.**

### 8.2 Arquitectura
Cada fuente es una clase `Source` (`collection/catalog/`) con `products(http, limit)` que devuelve una lista de `Product` (un tomo cada uno). `base.ingest(source, products)`:

1. Agrupa por título de serie normalizado (`norm()`: sin acentos, minúsculas, sin puntuación).
2. Busca la `Series` existente de esa editorial **por título exacto**; si no, intenta con **alias** (títulos alternativos que da la tienda) y **similitud** (`difflib`, umbral 0,88) contra series creadas por usuarios que aún no tienen catálogo. Una coincidencia exacta siempre gana a un alias. Así "Hapiness" (errata del Excel) se enlaza con "Happiness".
3. Si enlaza una serie de usuario, **le pone el título oficial** de la editorial.
4. Actualiza total (solo hacia arriba), portada, enlace, autor, demografía.
5. Inserta o actualiza `CatalogVolume` por `(source, source_id)`. **Es idempotente**: ejecutarlo dos veces no duplica nada.

Utilidades de `base.py`:
- `split_title()` separa serie, número y variante: *"Atelier of Witch Hat, Vol. 9 (Edición especial)"* → (`Atelier of Witch Hat`, 9, `Edición especial`). Entiende `Vol.`, `nº`, `núm.`, números finales (desactivable), romanos (*"Antengai III"*), ediciones (*tapa dura*, *ed. limitada*, *coleccionista*) e ignora reimpresiones (*"Segunda edición"*).
- `tidy_title()` arregla títulos EN MAYÚSCULAS.
- `Http` respeta una pausa (`delay`) entre peticiones y reintenta en 429/5xx.
- `choose_covers()` elige la **portada más apropiada**: las ediciones especiales suelen mostrar como imagen principal una foto promocional (la caja, los extras). Si un producto tiene varias imágenes y el mismo tomo existe en una edición más normal, se calcula una huella visual (*dHash*, 64 bits, con Pillow) de cada imagen y se usa la más parecida a la portada de la edición normal. Ejemplo real: *Pisadas en la Nieve Ed. Limitada* (Kibook).
- `variant_rank()`: edición normal < variantes normales (tapa blanda…) < ediciones especiales. Decide qué portada representa a una serie y a cada número.

### 8.3 Fuentes implementadas

| Clave | Web | Técnica | Datos que saca | Notas |
|---|---|---|---|---|
| `milkyway` | milkywayediciones.com | Shopify `/products.json` (250 por petición) + 1 ficha por serie para el autor | ISBN (en el SKU), precio, portada, año, demografía, autores | ~1.300 tomos en 6 peticiones + ~290 fichas la 1.ª vez (solo series sin autor). El autor está en `product-main__author` de la ficha (no en el JSON). **Año aproximado**: se usa `created_at` (cuándo se dio de alta el producto); `published_at` no sirve porque ~120 productos tienen la fecha de apertura de la tienda (mayo 2016). |
| `kibook` | kibookediciones.com | PrestaShop: listado JSON (cabecera `X-Requested-With`) + JSON `data-product` de cada ficha | Autores, precio, total ("Serie de 5 tomos cerrada"), ISBN si está en la descripción, **año aproximado** (`date_add`, alta en la tienda) | Las miniaturas tienen relleno transparente: se usa el original `/img/p/4/1/8/418.jpg`. **Autores**: campo «Autores» si existe; si no, se lee «Autor : …» de la descripción; si tampoco, se hereda de otros productos de la misma categoría (Kibook agrupa por autor/serie). Dos series no publican el autor en ningún sitio (Pisadas en la Nieve, Okashiratsuki): se completan a mano. Categorías a veces por autor → solo se usan como alias si se parecen al título. |
| `norma` | normaeditorial.com | 64 páginas de listado + JSON-LD `Book` de cada ficha | ISBN, precio, fecha, autores, portada grande. **Compra**: `normacomics.com/redirect-by-isbn?q=ISBN` | ~3.200 fichas, ~80 min la 1.ª vez; después **reutiliza** los tomos ya importados con ISBN y solo visita los nuevos. Ediciones en catalán → serie "(Ed. Català)", idioma `ca`. |
| `ivrea` | editorialivrea.com/ESP | Página de cada serie (~480) | Portada de cada tomo (galería), autor, título original, demografía, estado y total | Sin ISBN ni precio. Se omiten novelas ligeras. Servidor frágil → 3 s entre peticiones. Su tienda (lacomiqueria.com) pide hasta 50 s de pausa: no se usa. |
| `ecc` | ecceditorial.com | Página de cada serie de manga (~55) con paginación `_p-2.html` | Precio, fecha, guion/dibujo, portada | Sin ISBN (está en cada ficha; se podría añadir). "núm. 01 de 10" → total = 10. |

### 8.4 Cómo ejecutar y programar
```bash
python manage.py import_catalog all            # todas
python manage.py import_catalog norma --limit 50 --dry-run   # prueba sin guardar
```
Recomendado: una vez por semana (cron en el servidor, o una tarea programada). Los logs salen por consola (`LOGGING` en `settings.py`).

### 8.5 Cómo añadir una editorial nueva
1. Mira `robots.txt` y si la web es Shopify (`/products.json`), PrestaShop (JSON con `X-Requested-With`), WordPress o HTML propio. Busca JSON-LD en las fichas: suele ser lo más fiable.
2. Si es Shopify, basta con una subclase de `ShopifySource` con `key`, `name`, `publisher`, `website`.
3. Si no, crea `collection/catalog/<editorial>.py` con una clase `Source` cuyo `products()` devuelva `Product`s. Rellena como mínimo `source_id` (estable), `title`, `series_title`, `number`, `cover_url`, `shop_url`.
4. Regístrala en `sources.py`.
5. Añade un test en `tests/test_catalog_sources.py` con un trozo de HTML real (sin red).
6. Prueba con `--limit 30 --dry-run` y revisa títulos/números antes de importar de verdad.
7. **`publisher`** debe coincidir con cómo lo escriben los usuarios ("Milky Way", "Norma Editorial", "Ivrea", "Kibook", "ECC", "Panini", "Planeta Cómic") para que se enlacen sus series.

### 8.6 Aspectos legales (no es asesoramiento legal)
- Se respeta `robots.txt` (incluido `Crawl-delay`) y se identifica el bot con un User-Agent propio. **Nunca** se debe falsear el User-Agent ni saltarse protecciones anti-bots.
- Solo se guardan **datos factuales** (título, número, ISBN, precio, fecha) y se **enlaza** a la tienda de la editorial. Las portadas se muestran desde sus servidores, no se copian.
- Antes de monetizar, conviene **escribir a cada editorial** (les enviamos compradores; es publicidad gratuita para ellos) y conseguir un "sí" por escrito.

### 8.7 Editoriales no importadas y por qué
- **Panini** (panini.es): tiene ~1.120 manga, portadas con ISBN en el nombre y precios, pero la paginación pasa por **Queue-it** (sala de espera anti-bots). No se debe esquivar. Opciones: pedir permiso/feed a Panini, usar su sitemap de imágenes si se identifica qué productos son manga, o cubrirlo vía tienda multi-editorial con acuerdo (Norma Comics).
- **Planeta Cómic**: `distribucion.planetacomic.com` exige login (es para librerías). Su catálogo público está en planetadelibros.com; está pendiente de investigar.
- **Planeta DeAgostini**: ahora mismo no publica manga (solo coleccionables).
- **Norma Comics** (tienda de Barcelona, vende todas las editoriales): Magento, `Crawl-delay` 10–20 s, las portadas llevan el ISBN en el nombre. Sería la fuente más completa, pero copiar el catálogo de una tienda es más delicado: **mejor proponerles un acuerdo de afiliación**.

---

## 9. Diseño visual

Concepto: **"washi & sumi"** (papel japonés de día, tinta de noche) con un único acento **azul tinta** (`#2b4f8a` en claro, `#6a9ae0` en oscuro) y esquinas poco redondeadas (`--radius` 6px, botones 4px). Cada usuario puede elegir su propio color de acento en Ajustes → Apariencia (`User.accent_color`); `accounts/theme.py` lo ajusta para que tenga contraste 4,5:1 en modo claro y oscuro y la plantilla base lo inyecta como variables CSS. El service worker sirve `/static/` con red primero, así que los cambios de CSS/JS se ven sin vaciar la caché.

- Tipografías: **Fraunces** (títulos y cifras) + **Instrument Sans** (texto) + **Shippori Mincho** solo para los kanji decorativos (se cargan únicamente esos glifos).
- Fondo con **trama de puntos** (*screentone* de manga), muy sutil.
- Series completas llevan un **sello 完** ("completo").
- Portadas sin imagen: se generan con un degradado cuyo tono sale del título (`Series.hue`).
- Tokens de color en `:root` y redefinidos para oscuro en `@media (prefers-color-scheme: dark)` y `[data-theme="dark"]`. El botón de tema cicla sistema → claro → oscuro y se guarda en `localStorage`; un script en `<head>` lo aplica antes de pintar (sin parpadeo).
- Ancho completo en pantallas grandes (`.wrap` hasta 2200 px); formularios limitados con `.narrow`.
- Móvil: barra inferior de pestañas (`.tabbar`).
- Filtro `thumb` pide miniaturas al CDN de Shopify (`?width=400`) para no cargar imágenes enormes.

---

## 10. Tests

`tests/`:
- `test_importer.py`: rangos, lectura de comentarios del Excel, importación y cuentas; test con el Excel real si existe en `~/Downloads/Mangas (1).xlsx`.
- `test_views.py`: páginas, ciclo de tomos, comentarios, marcar varios, permisos, amigos y privacidad.
- `test_catalog.py`: `split_title`, mapeo Shopify, `ingest` (idempotencia, alias/erratas, no fusionar series distintas), páginas de catálogo.
- `test_catalog_sources.py`: parsers de Norma, Ivrea, ECC y PrestaShop con HTML real recortado (sin red).
- Un fichero por funcionalidad con el mismo nombre que su módulo de vistas: `test_scanner.py`, `test_wishlist.py`, `test_wrapups.py`, `test_club.py`, `test_moderation.py`, etc. Las fixtures comunes (`user`, `other`, `berserk`) están en `conftest.py`.
- Lint: `ruff check .` (configuración en `ruff.toml`).

Regla: **toda fuente nueva o cambio de parser lleva test con HTML de ejemplo**.

---

## 11. Despliegue a producción

Preparado para cualquier PaaS (Railway, Render, Fly.io):

Variables de entorno:
```
DJANGO_SECRET_KEY=<cadena larga aleatoria>        # obligatoria con DEBUG=0
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=mangashelf.example.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://mangashelf.example.com
DATABASE_URL=postgres://...                       # Supabase, Railway…
SITE_URL=https://mangashelf.example.com
CONTACT_EMAIL=hola@tudominio.com
LEGAL_OWNER="Nombre Apellidos"  LEGAL_ID=<NIF>  LEGAL_ADDRESS="Calle…, Ciudad"   # aviso legal
EMAIL_HOST=smtp-relay.brevo.com  EMAIL_PORT=587  EMAIL_HOST_USER=…  EMAIL_HOST_PASSWORD=…   # sin esto, los emails salen por consola
DEFAULT_FROM_EMAIL="MangaShelf <hola@tudominio.com>"
GOOGLE_CLIENT_ID=…  GOOGLE_CLIENT_SECRET=…        # opcional: botón «Continuar con Google»
SENTRY_DSN=…                                      # opcional: aviso de errores
PLAUSIBLE_DOMAIN=mangashelf.example.com           # opcional: estadísticas sin cookies
GOOGLE_BOOKS_API_KEY=…                            # opcional pero recomendable: alta de ISBN desconocidos
DONATION_URL=https://ko-fi.com/…                  # opcional: enlace «Invítame a un tomo»
MEDIA_ROOT=/data/media                            # fotos de usuarios: ruta en un disco persistente
```

**Google**: en Google Cloud Console → APIs y servicios → Credenciales → *ID de cliente de OAuth* (aplicación web). URI de redirección autorizada: `<SITE_URL>/cuenta/social/google/login/callback/`. Pantalla de consentimiento en modo «Producción» con el email de contacto y los enlaces a `/legal/privacidad/`.

**Copias de seguridad**: activa los *backups* diarios del proveedor de Postgres (Supabase/Railway los ofrecen). Las cuentas borradas desaparecen de las copias al rotar (≤30 días, como dice la política de privacidad).

**Nota Django 6.1**: `EMAIL_BACKEND` está marcado como obsoleto a favor de `MAILERS`; funciona hasta Django 7.0. Migrar cuando se actualice.
Comandos:
```bash
python manage.py collectstatic --noinput
python manage.py migrate
gunicorn config.wsgi
```
Programar `python manage.py import_catalog all` semanalmente (cron del proveedor).

---

## 12. Problemas conocidos y deuda técnica

1. **Leídos del Excel**: si una fila dice más leídos que tomos (p. ej. 11 leídos de 1), se limitan a los que tienes; por eso el total de leídos puede bajar respecto al Excel (148 → 138 en el caso real).
2. **Datos compartidos editables**: cualquier usuario puede cambiar total y portada de una serie del catálogo. Falta moderación/historial.
3. **Emparejado por similitud**: con umbral 0,88 puede fallar en títulos muy parecidos de la misma editorial. Hay test que protege "Innocent" vs "Innocent Rouge", pero conviene una pantalla para **vincular/desvincular** manualmente una serie con el catálogo.
4. **Ivrea y ECC sin ISBN**; ECC lo tiene en cada ficha (se puede añadir con una segunda pasada, como Norma). **Ivrea no tiene fecha** de salida por tomo.
10. **Fechas de salida**: reales en Norma (JSON-LD) y ECC ("Disponible el…"); **aproximadas** en Milky Way y Kibook (fecha de alta del producto en su tienda). Se muestran como año bajo cada tomo. Para fechas exactas se podría cruzar el ISBN con la Agencia del ISBN o la BNE.
5. **Ediciones especiales** se detectan por palabras clave; alguna rara puede quedar como serie aparte o como variante equivocada.
6. **Portadas enlazadas** (hotlink) desde las editoriales: si cambian URLs, se rompen hasta la siguiente importación. A futuro: caché propia (con permiso).
7. **Sin paginación en la colección**: bien hasta varios cientos de series; para miles, paginar o usar agregados en SQL.
8. `seed_demo` usa una contraseña fija: **solo para desarrollo**.
9. HTMX se carga de un CDN; para producción seria, servirlo desde `static/` con versión fija.

---

## 13. Hoja de ruta (qué falta y cómo hacerlo)

Ordenado por prioridad recomendada.

### 13.1 Vincular manualmente una serie con el catálogo
*Por qué*: resolver los casos que el emparejado automático no acierta (p. ej. "Shounen no abyss" = "Boy's Abyss").
*Cómo*: en la ficha de una serie sin catálogo, botón "Buscar en el catálogo" → buscador (reutiliza `catalog_search`) → al elegir, mover la `UserSeries` a la `Series` del catálogo conservando sus `Volume`.

### 13.2 Añadir por ISBN y escáner de código de barras
*Por qué*: la forma más rápida de registrar tomos y de llenar el catálogo con editoriales no importadas.
*Cómo*: campo ISBN en "Añadir" → buscar primero en `CatalogVolume.isbn`; si no está, Open Library (`https://openlibrary.org/isbn/<isbn>.json`) o Google Books (necesita API key gratuita). Escáner: API `BarcodeDetector` del navegador (Chrome/Android) con respaldo en la librería `zxing-js`.

### 13.3 Segunda pasada de ISBN para ECC (y Kibook)
Igual que `norma.py`: visitar la ficha solo de los tomos sin ISBN (`known_volumes()` ya lo facilita).

### 13.4 Panini y Planeta Cómic
Escribir a las editoriales pidiendo permiso o un feed. Investigar planetadelibros.com (comprobar `robots.txt`, JSON-LD). No esquivar Queue-it.

### 13.5 Alertas de novedades
Con `CatalogVolume.release_date` ya se sabe qué sale. Crear una vista "Novedades de tus series" y, más adelante, avisos por email (Django `send_mail`) tras cada importación semanal: tomos nuevos cuyo `series` está en la colección del usuario con estado *En proceso* o *Emisión*.

### 13.6 Más proveedores de login
Google ya está. Añadir Discord (muy usado por fans del manga) o Apple: `allauth.socialaccount.providers.discord` / `.apple` en `INSTALLED_APPS` y su entrada en `SOCIALACCOUNT_PROVIDERS`, más el botón en `templates/accounts/_social_login.html`.

### 13.7 Despliegue
Railway o Render + Postgres (Supabase). Ver [§11](#11-despliegue-a-producción). Dominio propio.

### 13.8 Monetización (fase posterior)
- **Afiliación**: los enlaces "Te faltan" y "Ver en la tienda" son el punto natural; añadir parámetros de afiliado cuando haya acuerdos (Norma Comics sería el socio ideal: vende todas las editoriales).
- **Premium**: estadísticas avanzadas, historial de gasto, "tu año en manga", exportación.
- Ver el documento de negocio original para más ideas (comunidad, reconocimiento de estanterías con IA).

### 13.9 Expansión
Mismo modelo de datos para Latinoamérica (Ivrea Argentina, Panini México) y luego inglés (Viz, Yen Press, Kodansha USA: muchas son Shopify).

---

## 14. Contexto de negocio

- Nicho: coleccionistas de manga físico en España; colecciones de cientos o miles de euros.
- Competencia: **Whakoom** (colecciones de cómic/manga con escáner de código de barras), **ListadoManga** (catálogo español, sin seguimiento de colección personal), **MangaCollec** (Francia). El hueco identificado: **control económico** (gastado, valor, cuánto cuesta acabar) + experiencia muy cuidada + catálogo con portadas y compra directa.
- Idea de ingresos: afiliación con tiendas, premium barato (2,99–4,99 €/mes), más adelante acuerdos con editoriales/tiendas.
- Recomendación: validar con coleccionistas reales antes de invertir mucho más (Reddit, Discord, salones del manga).

---

## 15. Reglas para quien continúe (humano o IA)

1. **Lee esta guía y el README antes de tocar nada.** Ejecuta `pytest` y `ruff check .`: debe salir todo en verde.
2. **No rompas las cuentas del Excel**: los tests de `stats`/importer las protegen.
3. **Cambios en parsers → test con HTML real recortado.** Prueba siempre con `--dry-run --limit` antes de importar.
4. **Respeta las webs**: `robots.txt`, pausas, User-Agent honesto. **Nunca** esquivar protecciones anti-bots ni falsear el navegador.
5. **Privacidad**: toda vista que muestre datos de otro usuario debe pasar por `can_view_collection` y respetar `show_prices`/`show_notes`.
6. Mantén el estilo del código existente (vistas basadas en funciones, partials de HTMX, CSS con tokens; nada de frameworks nuevos sin motivo claro). Una funcionalidad nueva va en su propio módulo de `collection/views/` (o de `social/`) con su `tests/test_<módulo>.py`; no hagas crecer un fichero «cajón de sastre».
7. Nada de secretos en el repositorio: claves y contraseñas por variables de entorno.
8. Actualiza **esta guía** cuando cambies algo importante (estado, decisiones, hoja de ruta).
