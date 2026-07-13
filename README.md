# Investment Portfolio

API en Django + Django REST Framework para hacer seguimiento de portafolios de inversión: activos, precios históricos, ponderaciones iniciales y evolución del valor y peso de cada activo en el tiempo.

## Arquitectura

El código sigue el [HackSoftware Django Styleguide](https://github.com/HackSoftware/Django-Styleguide), con una separación extra: la capa de **dominio** (modelos, migraciones, admin, seed) vive aparte de la capa de **aplicación** (selectors, apis). No son apps hermanas intercambiables — `apps/portfolio` depende de `domain/portfolio`, nunca al revés.

```
investment_portfolio/
├── config/                     # configuración del proyecto Django (nada de negocio)
│   ├── settings/{base,local,production}.py
│   ├── exception_handlers.py   # ApplicationError + exception handler estilo HackSoft
│   ├── urls.py
│   ├── wsgi.py / asgi.py
├── domain/
│   └── portfolio/               # modelos + migraciones + seed: la única app registrada en INSTALLED_APPS
│       ├── models.py        # estructura de datos, sin lógica de negocio
│       ├── admin.py
│       ├── migrations/
│       └── management/commands/seed.py   # parsea args y contiene toda la lógica de carga
├── apps/
│   └── portfolio/                # capa HTTP; importa modelos desde domain.portfolio, nunca al revés
│       ├── selectors.py     # toda la lectura/consulta (querysets, agregaciones)
│       ├── apis.py          # capa HTTP: valida entrada, llama selectors, serializa salida
│       ├── views.py         # views de página (HTML), separadas de apis.py
│       └── urls.py
├── templates/portfolio/comparison.html   # página que compara 2 portafolios consumiendo la API
├── static/
│   ├── portfolio/{app.js,styles.css}     # fetch + Chart.js + tabla accesible, sin build step
│   └── vendor/chart.umd.min.js           # Chart.js vendoreado (sin dependencia de CDN en runtime)
├── data/datos.xlsx
├── requirements/{base,local,production}.txt
└── manage.py
```

Reglas que se respetan en todo el código:

- Las APIs (`apis.py`) nunca arman querysets ni hacen cálculos: siempre delegan a `selectors.py`.
- Cada API define sus propios `FilterSerializer`/`OutputSerializer` anidados en vez de reutilizar serializers genéricos entre endpoints.
- Los errores de negocio se señalizan con `ApplicationError` (`config/exception_handlers.py`) y un exception handler de DRF los normaliza a `{"message": ..., "extra": {...}}`, igual que los errores de validación y los 404 — nunca se filtra un traceback de 500 al cliente por un dato faltante.
- `domain/portfolio/apps.py` fija `name = "domain.portfolio"` y `label = "portfolio"` a propósito: así las migraciones y las relaciones (`to="portfolio.asset"`) no dependen de dónde vive la app en el filesystem, solo de su label lógico.
- `apps/portfolio` no es una app de Django registrada (no tiene modelos ni `apps.py`) — es un paquete Python normal.
- La lógica de escritura (crear/actualizar activos y precios, calcular cantidades iniciales) vive en `domain/portfolio/management/commands/seed.py` porque es exclusiva del seed — ninguna API la usa. Si en el futuro una API necesita escribir, ese es el momento de reintroducir un `services.py` en `apps/portfolio`.

### Decisiones de diseño relevantes

- **`BaseModel.created_at` usa `default=date.today` en vez de `auto_now_add=True`, y ningún modelo lo redeclara.** `auto_now_add` ignora cualquier valor asignado a mano, así que sería imposible cargar ahí la fecha de negocio real (viene del Excel) para `Portfolio`/`AssetPrice`. Con un default simple: los modelos que no pasan `created_at` explícitamente (`Asset`, `PortfolioAsset`) se comportan igual que con `auto_now_add` (queda la fecha de hoy), y los que sí lo necesitan (`Portfolio`, `AssetPrice`, seteados por el seed) lo pisan pasándolo como argumento — sin que ningún modelo tenga que redeclarar el campo. Antes `Portfolio`/`AssetPrice` tenían campos separados (`creation_date`, `date`) junto a un `created_at` automático aparte, lo que generaba confusión entre "cuándo se insertó la fila" y "qué fecha histórica representa". Si ya tenías una base cargada con una versión anterior, corré `migrate` y volvé a correr `seed` — la migración no traslada el valor viejo de `date`/`creation_date` al `created_at` actual, pero `seed` es idempotente y lo repuebla correctamente desde el Excel.
- **`portfolio_history_get` (selectors.py) hace 2 consultas sin importar el rango de fechas.** La versión original consultaba `AssetPrice` una vez por cada combinación de día × activo (para un rango de un año con 10 activos, ~3650 queries por request). Ahora se traen todos los precios del rango de una vez y se arma el histórico en memoria con un diccionario.
- **`portfolio_initial_quantities_calculate` (`seed.py`) se llama automáticamente al final de la carga.** Antes existía como función suelta que nadie invocaba, así que `initial_quantity` quedaba en `NULL` después de cargar datos y el endpoint de histórico fallaba en el primer uso real.
- **Los parámetros de fecha del endpoint de histórico son `start_date`/`end_date`** (antes `fecha_inicio`/`fecha_fin`), por consistencia con el resto del código en inglés. Es un cambio incompatible respecto a la versión anterior, pero no hay consumidores externos hoy.
- **`custom_exception_handler` (`config/exception_handlers.py`) capturaba mal los errores de un `ValidationError`.** Para excepciones cuyo `.detail` es un dict/list (como `ValidationError`), DRF no envuelve `response.data` en `{"detail": ...}` — deja los errores como keys de primer nivel (`{"start_date": [...]}` o `{"non_field_errors": [...]}`). El código anterior asumía que siempre existía una key `"detail"` y hacía `response.data.get("detail", "")`, que daba `""` para cualquier error de validación: `extra.fields` quedaba siempre vacío (`{"extra": {"fields": ""}}`), aunque el detalle real seguía ahí como key suelta. Se descubrió probando el manejo de errores de la página de comparación (ver abajo). Ahora esos errores se capturan antes de reemplazar `response.data`.

## Requisitos

- Python 3.10+
- Docker y Docker Compose (opcional, para levantar con Postgres)

## Puesta en marcha local (venv + SQLite)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements/local.txt

cp .env.example .env   # DATABASE_URL viene comentada -> usa SQLite tal cual

python manage.py migrate
python manage.py seed           # carga data/datos.xlsx
python manage.py runserver
```

La API queda en `http://localhost:8000/api/` y la documentación interactiva en `http://localhost:8000/api/docs/`.

## Puesta en marcha con Docker (Postgres + gunicorn + whitenoise)

```bash
docker compose up --build
```

Esto levanta Postgres, corre las migraciones, junta los estáticos y sirve la app con gunicorn en `http://localhost:8000/`. Para cargar los datos de ejemplo dentro del contenedor:

```bash
docker compose exec web python manage.py seed
```

`docker-compose.yml` fuerza `DJANGO_ENV=production` para usar Postgres/gunicorn/whitenoise incluso en este entorno local; `DJANGO_SECURE_SSL_REDIRECT` queda en `False` porque no hay TLS delante. En un despliegue real, servir detrás de un proxy con HTTPS y poner esa variable en `True`.

## Variables de entorno

Ver `.env.example`. Las más importantes:

| Variable | Descripción | Default |
|---|---|---|
| `DJANGO_ENV` | `local` o `production` — elige el módulo de settings | `local` |
| `DJANGO_SECRET_KEY` | Secret key de Django | valor de desarrollo (cambiar en producción) |
| `DJANGO_ALLOWED_HOSTS` | Hosts permitidos, separados por coma | `localhost,127.0.0.1` en local; obligatorio en producción |
| `DATABASE_URL` | Cadena de conexión (`django-environ`) | SQLite local si no se define |

## Cargar datos desde Excel

`python manage.py seed` lee un Excel con una hoja de pesos por portafolio y una de precios históricos, y:

1. crea/actualiza los `Asset` a partir de las columnas de precios,
2. carga el histórico de precios,
3. crea un `Portfolio` por cada columna numérica de la hoja de pesos,
4. calcula la cantidad inicial de cada activo en cada portafolio.

Todo se hace dentro de una transacción (`portfolio_load_from_dataframes`), así que si algo falla no queda un estado a medio cargar.

Opciones (todas con default que reproduce el comportamiento original sobre `data/datos.xlsx`):

```bash
python manage.py seed \
  --file data/datos.xlsx \
  --weights-sheet weights \
  --prices-sheet Precios \
  --date-column Dates \
  --asset-column activos \
  --initial-value 1000000000 \
  --start-date 2022-02-15
```

## Endpoints de la API

Documentación interactiva (Swagger UI) en `/api/docs/`, schema OpenAPI en `/api/schema/`.

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/health/` | Healthcheck del servicio |
| GET | `/api/assets/` | Lista todos los activos |
| GET | `/api/portfolios/` | Lista todos los portafolios |
| GET | `/api/portfolios/{id}/` | Detalle de un portafolio: pesos y cantidades iniciales por activo |
| GET | `/api/portfolios/{id}/history/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` | Valor total y ponderaciones del portafolio día a día |

Ejemplos:

```bash
curl http://localhost:8000/api/portfolios/
curl http://localhost:8000/api/portfolios/1/
curl "http://localhost:8000/api/portfolios/1/history/?start_date=2022-02-15&end_date=2022-03-15"
```

Errores (parámetros inválidos, portafolio inexistente, etc.) siempre tienen esta forma:

```json
{"message": "Validation error", "extra": {"fields": {"start_date": ["This field is required."]}}}
```

## Comparación gráfica de portafolios

`GET /` sirve una página HTML (`apps/portfolio/views.py:PortfolioComparisonView`, template en `templates/portfolio/comparison.html`) que compara los 2 portafolios de forma visual, consumiendo `PortfolioHistoryApi` desde el navegador (fetch), sin lógica de negocio en el view — solo arma el contexto inicial (lista de portafolios y rango de fechas disponible) vía `selectors.py`.

- **V<sub>t</sub>**: gráfico de línea, un portafolio por serie.
- **w<sub>i,t</sub>**: un stacked area por portafolio (17 activos son demasiadas series para una sola paleta categórica — se muestran los 7 activos de mayor peso inicial más un bucket "Otros"; ver `references/choosing-a-form.md` del skill de dataviz). El ranking que decide qué activos son "top 7" se calcula una sola vez a partir de `initial_weight` (no del rango de fechas elegido), para que un activo conserve siempre el mismo color aunque cambie el filtro.
- Filtros (portafolio A/B, rango de fechas con presets) en una sola fila arriba de los gráficos; cada gráfico tiene un toggle "Ver tabla" con los mismos datos en una tabla HTML (accesibilidad).
- Sin dependencias de red en runtime: Chart.js está vendoreado en `static/vendor/chart.umd.min.js` (MIT, de `cdn.jsdelivr.net/npm/chart.js@4.4.4`), no se carga desde un CDN.
- Paleta de colores y specs de marks/tooltips siguen el skill interno de dataviz (8 slots categóricos validados contra CVD, contraste y banda de luminosidad).
