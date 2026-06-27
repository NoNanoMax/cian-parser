# CIAN Parser — парсер объявлений о недвижимости

Полнофункциональный парсер объявлений с [cian.ru](https://cian.ru). Парсит квартиры на продажу (новостройки, вторичку, апартаменты) с детальной информацией, фотографиями, историей цен и сохранением в JSON / CSV / SQLite.

**Работает без JS** — `requests` + `BeautifulSoup`, опционально `cloudscraper` для обхода Cloudflare.

---

## Возможности

- ✅ Парсинг страницы списка объявлений (~28 карточек на страницу)
- ✅ Полноценный парсинг детальных страниц (новостройки + вторичка + апартаменты — единый парсер)
- ✅ **Параллельный парсинг** — ThreadPoolExecutor (4 воркера), ускорение ~10x
- ✅ Скачивание фотографий (с фильтрацией SVG-плейсхолдеров)
- ✅ Сохранение в **JSON**, **CSV** и **SQLite**
- ✅ SQLite БД с дедупликацией и историей цен
- ✅ Алерты при изменении цен
- ✅ Перепарсинг объявлений (все из БД или конкретные по ID) — тоже параллельный
- ✅ Обход Cloudflare через `cloudscraper`
- ✅ Прокси-задел
- ✅ CLI с фильтрами (комнаты, цена, тип сделки)
- ✅ **REST API** (FastAPI) для интеграции с другими программами
- ✅ **Python API** (библиотека `CianParser`)

---

## Установка

```bash
git clone <repo-url>
cd cian-parser
pip install -r requirements.txt
```

---

## 1. CLI — командная строка

```bash
cd cian-parser

# 4 страницы, Москва, квартиры на продажу, с деталями
python main.py

# 1 страница, без деталей
python main.py --pages 1 --no-details

# 5 страниц, только 1-комнатные, до 10 млн ₽
python main.py --pages 5 --room 1 --price_max 10000000

# Со скачиванием фотографий
python main.py --pages 2 --photos

# С обходом Cloudflare
python main.py --pages 2 --cloudscraper

# Перепарсинг всех объявлений из БД (отслеживание цен)
python main.py --reparse

# Перепарсинг конкретного объявления
python main.py --reparse 317927888,326123707
```

### Все CLI-параметры

| Параметр | Описание |
|---|---|
| `--pages N` | Количество страниц для парсинга |
| `--deal_type` | Тип сделки: `sale`, `rent_long`, `rent_short` |
| `--offer_type` | Тип жилья: `flat`, `house`, ... |
| `--room N` | Количество комнат |
| `--price_min N` | Минимальная цена (₽) |
| `--price_max N` | Максимальная цена (₽) |
| `--no-details` | Не парсить детальные страницы |
| `--delay N` | Задержка между запросами (сек) |
| `--reparse` | Перепарсить все объявления из БД |
| `--reparse ID,ID2` | Перепарсить конкретные объявления |
| `--photos` | Скачивать фотографии |
| `--cloudscraper` | Использовать cloudscraper для обхода Cloudflare |

---

## 2. Python API — использование как библиотека

```python
from api import CianParser

# Создаём парсер
parser = CianParser(
    region=1,               # Москва
    deal_type="sale",       # продажа
    offer_type="flat",      # квартиры
    min_delay=3.0,
    max_delay=5.0,
)

# Поиск: 2 страницы, 1-комнатные, до 10 млн, с деталями
listings = parser.search(
    pages=2,
    room=1,
    price_max=10000000,
    parse_details=True,
    download_photos_flag=False,
)

# Статистика
stats = parser.get_stats()
print(f"В БД: {stats['total_listings']} объявлений")

# Получить объявления из БД с пагинацией
result = parser.get_listings(offset=0, limit=10, sort_by="price", sort_order="ASC")
for listing in result["listings"]:
    print(f"#{listing['id']}: {listing['title']} — {listing['price']:,} ₽")

# Одно объявление
listing = parser.get_listing_by_id("317927888")

# История цен
history = parser.get_price_history("317927888")

# Перепарсинг конкретного объявления
updated = parser.reparse(["317927888", "326123707"])

# Перепарсинг всех из БД
all_updated = parser.reparse_all()

# Сохранить в файлы
paths = parser.save_to_files(listings, fmt="json,csv")

# Закрыть
parser.close()
```

### Методы `CianParser`

| Метод | Описание |
|---|---|
| `search(pages, room, price_min, price_max, parse_details, download_photos_flag)` | Поиск объявлений на CIAN |
| `get_listing(listing_id, deal_type, download_photos_flag)` | Парсинг одного объявления |
| `reparse(listing_ids, deal_type, download_photos_flag)` | Перепарсинг по ID |
| `reparse_all(download_photos_flag)` | Перепарсинг всех из БД |
| `get_listings(offset, limit, sort_by, sort_order)` | Список из БД с пагинацией |
| `get_listing_by_id(listing_id)` | Одно объявление из БД |
| `get_price_history(listing_id)` | История цен |
| `get_stats()` | Статистика по БД |
| `save_to_files(listings, fmt)` | Сохранение в JSON/CSV |
| `close()` | Закрыть БД |

---

## 3. REST API — HTTP-сервер

Запуск:

```bash
cd cian-parser

# Обычный запуск
python server.py

# Кастомный порт
python server.py --port 9000
```

После запуска откройте [http://localhost:8000/docs](http://localhost:8000/docs) — интерактивная документация Swagger UI.

### Эндпоинты

#### `GET /api/health` — проверка здоровья

```bash
curl http://localhost:8000/api/health
# {"status": "ok", "db_path": "...", "total_listings": 37}
```

#### `POST /api/search` — запустить поиск

```bash
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{
    "pages": 2,
    "room": 1,
    "price_max": 10000000,
    "parse_details": true,
    "download_photos": false
  }'
```

**Параметры тела запроса:**

| Параметр | Тип | По умолчанию | Описание |
|---|---|---|---|
| `pages` | int | 1 | Количество страниц (1–50) |
| `room` | int | null | Количество комнат |
| `price_min` | int | null | Мин. цена (₽) |
| `price_max` | int | null | Макс. цена (₽) |
| `parse_details` | bool | true | Парсить детали |
| `download_photos` | bool | false | Скачивать фото |

**Ответ:**

```json
{
  "parsed": 28,
  "new": 0,
  "updated": 0,
  "price_changes": 0,
  "total_in_db": 37,
  "listings": [ ... ]
}
```

#### `GET /api/listings` — получить объявления из БД

```bash
# Первые 10 самых дешёвых
curl "http://localhost:8000/api/listings?limit=10&sort_by=price&sort_order=ASC"

# Пагинация: страницы с 20 по 40
curl "http://localhost:8000/api/listings?offset=20&limit=20"
```

**Параметры запроса:**

| Параметр | Тип | По умолчанию | Описание |
|---|---|---|---|
| `offset` | int | 0 | Смещение |
| `limit` | int | 50 | Лимит (1–200) |
| `sort_by` | string | last_seen_at | Поле сортировки |
| `sort_order` | string | DESC | ASC или DESC |

**Доступные поля сортировки:** `id`, `price`, `total_area`, `room_count`, `first_seen_at`, `last_seen_at`

**Ответ:**

```json
{
  "listings": [ ... ],
  "total": 37,
  "offset": 0,
  "limit": 50
}
```

#### `GET /api/listings/{id}` — одно объявление

```bash
curl http://localhost:8000/api/listings/317927888
```

**Ответ:** полное объявление как JSON-объект (или 404).

#### `GET /api/listings/{id}/price-history` — история цен

```bash
curl http://localhost:8000/api/listings/317927888/price-history
```

**Ответ:**

```json
{
  "listing_id": "317927888",
  "history": [
    {"id": 1, "listing_id": "317927888", "price": 44426100, "price_per_sqm": 955400, "recorded_at": "2026-06-25T22:51:01"},
    {"id": 2, "listing_id": "317927888", "price": 44426100, "price_per_sqm": 955400, "recorded_at": "2026-06-25T22:59:55"}
  ]
}
```

#### `POST /api/listings/{id}/reparse` — перепарсить одно объявление

```bash
curl -X POST http://localhost:8000/api/listings/317927888/reparse \
  -H "Content-Type: application/json" \
  -d '{"download_photos": false}'
```

**Ответ:** обновлённое объявление + история цен.

#### `POST /api/reparse-all` — перепарсить все из БД

```bash
curl -X POST http://localhost:8000/api/reparse-all \
  -H "Content-Type: application/json" \
  -d '{"download_photos": false}'
```

**Ответ:**

```json
{
  "parsed": 37,
  "total_in_db": 37
}
```

#### `GET /api/stats` — статистика

```bash
curl http://localhost:8000/api/stats
# {"total_listings": 37, "with_price_changes": 0}
```

---

## Структура проекта

```
cian/
├── output/                      # Результаты парсинга (создаётся автоматически)
│   ├── cian_sale_flat_YYYYMMDD_HHMMSS.json
│   ├── cian_sale_flat_YYYYMMDD_HHMMSS.csv
│   └── photos/
│       └── {listing_id}/
│           ├── photo_1.jpg
│           └── ...
│
├── data/                        # Данные (создаётся автоматически)
│   └── cian.db                  # SQLite БД
│
└── cian-parser/                 # Код проекта (git-репозиторий)
    ├── main.py                  # CLI — обёртка над api.py
    ├── api.py                   # Python API: класс CianParser
    ├── server.py                # REST API: FastAPI-сервер
    ├── config.py                # Настройки (город, фильтры, прокси, лимиты)
    ├── requirements.txt         # Зависимости
    │
    ├── scraper/                 # Парсеры
    │   ├── session_manager.py   # HTTP-сессии, User-Agent, прокси, cloudscraper
    │   ├── list_page.py         # Парсинг страницы списка объявлений
    │   ├── detail_page.py       # Парсинг детальной страницы (новостройка + вторичка)
    │   └── photos.py            # Скачивание фотографий
    │
    ├── models/                  # Модели данных
    │   └── listing.py           # Dataclass-модель объявления
    │
    └── storage/                 # Хранение
        ├── json_storage.py      # Сохранение в JSON
        ├── csv_storage.py       # Сохранение в CSV
        └── db_storage.py        # SQLite БД с историей цен
```

> **Примечание:** Данные (JSON, CSV, фото, БД) хранятся в директориях `output/` и `data/` на уровень выше `cian-parser/`, чтобы не засорять рабочую копию. Пути настраиваются в `config.py` через `OUTPUT_DIR` и `DB_DIR`.

---

## Модель данных

Каждое объявление (`Listing`) содержит:

- `id`, `url`, `title`, `price`, `price_per_sqm`
- `deal_type` (sale / rent_long / rent_short)
- `room_count`, `total_area`, `living_area`, `kitchen_area`
- `floor`, `total_floors`
- `address` — город, район, улица, дом, полный адрес
- `metro` — станция, время пешком (мин)
- `residential_complex` — название ЖК
- `description` — полное описание
- `features` — дополнительные характеристики
- `photos` — count, urls, paths (локальные файлы)
- `author` — имя, тип (developer / agent / owner)
- `scraped_at` — время парсинга

---

## SQLite БД

### Таблицы

- **listings** — объявления (основные данные)
- **price_history** — история цен для каждого объявления

### Возможности

- **Дедупликация**: при повторном парсинге объявление обновляется, а не дублируется
- **Отслеживание цен**: при каждом обновлении фиксируется текущая цена
- **Алерт по изменению цен**: при изменении цены — логирование в консоли
- **Перепарсинг**: можно перепарсить все объявления из БД или конкретные по ID

### Примеры SQL-запросов

```sql
-- История цен конкретного объявления
SELECT * FROM price_history WHERE listing_id = '317927888' ORDER BY recorded_at;

-- Объявления с изменениями цен
SELECT DISTINCT l.id, l.title, l.price as current_price
FROM listings l
JOIN price_history ph ON ph.listing_id = l.id
WHERE l.price != (SELECT MIN(price) FROM price_history WHERE listing_id = l.id);

-- Статистика по районам
SELECT district, COUNT(*) as count, AVG(price) as avg_price
FROM listings WHERE district != ''
GROUP BY district ORDER BY avg_price;

-- Самые дешёвые / дорогие
SELECT * FROM listings WHERE price IS NOT NULL ORDER BY price ASC LIMIT 10;
```

---

## Настройки (config.py)

| Параметр | Значение по умолчанию | Описание |
|---|---|---|
| `CITY` | Москва | Город |
| `REGION_ID` | 1 | ID региона CIAN (Москва = 1) |
| `DEAL_TYPE` | sale | Тип сделки |
| `OFFER_TYPE` | flat | Тип жилья |
| `MAX_PAGES` | 4 | Страниц для парсинга |
| `MIN_DELAY` / `MAX_DELAY` | 3.0 / 5.0 | Задержка между запросами (сек) |
| `PROXIES` | None | Прокси |
| `OUTPUT_DIR` | `../output` | Директория для JSON/CSV/фото |
| `DB_DIR` | `../data` | Директория для БД |
| `OUTPUT_FORMAT` | json,csv | Форматы вывода |
| `PARSE_DETAILS` | True | Парсить детали |

---

## Ключевые селекторы CIAN

CIAN использует хэшированные CSS-классы, но `data-*` атрибуты стабильны:

- `data-testid="offer-card"` — карточка объявления
- `data-mark="OfferTitle"` — заголовок
- `data-mark="MainPrice"` — цена
- `data-testid="price-amount"` — цена (работает для новостройки и вторички)
- `data-name="AddressContainer"` — адрес
- `data-name="OfferSummaryInfoLayout"` — характеристики
- `data-name="Description"` — описание
- `data-name="UndergroundList"` — метро
- `data-name="OfferGallery"` — фото
- `data-name="OfferFactsInSidebar"` — дополнительные факты

---

## Известные ограничения

- **Автор объявления** — не парсится, потому что CIAN подгружает этот блок через JavaScript (SSR не содержит данные). Без JS-рендеринга (Selenium/Playwright) получить автора невозможно.
- **residential_complex** — может быть пустым, если в объявлении нет ЖК (например, отдельный дом).
- **Парсинг аренды** (rent_long / rent_short) — технически поддерживается, но не протестирован.

---

## Зависимости

- `requests` — HTTP-запросы
- `beautifulsoup4` + `lxml` — парсинг HTML
- `cloudscraper` — обход Cloudflare (опционально)
- `fastapi` + `uvicorn` — REST API-сервер (опционально)
- `pydantic` — валидация данных в API (опционально)

---

## Линтинг и форматирование

Проект использует **ruff** — сверхбыстрый линтер и форматтер на Rust (заменяет flake8, isort, black, autoflake).

```bash
# Проверить линтинг
ruff check .

# Проверить форматирование
ruff format --check .

# Автоматически исправить линтерные ошибки
ruff check . --fix

# Отформатировать весь код
ruff format .
```

Конфигурация в `pyproject.toml`:
- **Линтинг**: pycodestyle (E/W), pyflakes (F), isort (I), pep8-naming (N), pyupgrade (UP), simplify (SIM), ruff-specific (RUF)
- **Форматирование**: двойные кавычки, отступы 4 пробела, LF, line-length 120
- **Игнорируется**: E501 (длина строки — работает форматтер), RUF001/002/003 (кириллица в строках и комментариях)

---

## CI/CD — GitHub Actions

При каждом пуше и PR на `main` автоматически запускается CI-пайплайн:

- **Ruff lint** — проверка линтинга
- **Ruff format** — проверка форматирования

Конфигурация: `.github/workflows/ci.yml`

Статус билда отображается на странице репозитория и в PR.

```
✅ CI  →  main  →  ruff check + ruff format --check
```

---

## Лицензия

MIT
