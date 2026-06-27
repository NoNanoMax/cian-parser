"""
CIAN Parser — API-класс для использования как библиотеки или бэкенда API-сервера.

Использование как библиотека:
    from api import CianParser

    parser = CianParser()
    listings = parser.search(pages=2, parse_details=True)
    stats = parser.get_stats()

Использование из CLI:
    parser = CianParser(pages=5, room=1, price_max=10000000)
    parser.run()
"""

import datetime
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

import config
from models.listing import Listing
from scraper.detail_page import parse_detail_page
from scraper.list_page import parse_list_page
from scraper.photos import download_photos
from scraper.session_manager import SessionManager
from storage.csv_storage import save_csv
from storage.db_storage import DBStorage
from storage.json_storage import save_json

logger = logging.getLogger("cian")

# --- Параллелизм ---
DETAIL_WORKERS = 4  # воркеров для загрузки детальных страниц (оптимально по бенчмарку)
LIST_PAGE_WORKERS = 4  # воркеров для загрузки страниц списка
PARALLEL_DELAY = 0.5  # задержка между запросами в параллельном режиме (сек)


class CianParser:
    """Парсер объявлений CIAN — основной API-класс."""

    def __init__(
        self,
        region: int | None = None,
        deal_type: str | None = None,
        offer_type: str | None = None,
        db_path: str | None = None,
        output_dir: str | None = None,
        min_delay: float | None = None,
        max_delay: float | None = None,
        use_cloudscraper: bool = False,
        proxies: dict | None = None,
    ):
        """
        :param region: ID региона CIAN (1 = Москва)
        :param deal_type: sale / rent_long / rent_short
        :param offer_type: flat / house / ...
        :param db_path: путь к SQLite БД (None = config.DB_DIR/cian.db)
        :param output_dir: директория для JSON/CSV/фото (None = config.OUTPUT_DIR)
        :param min_delay: мин. задержка между запросами (сек)
        :param max_delay: макс. задержка между запросами (сек)
        :param use_cloudscraper: использовать cloudscraper
        :param proxies: прокси-словарь для requests
        """
        self.region = region if region is not None else config.REGION_ID
        self.deal_type = deal_type if deal_type else config.DEAL_TYPE
        self.offer_type = offer_type if offer_type else config.OFFER_TYPE
        self.min_delay = min_delay if min_delay is not None else config.MIN_DELAY
        self.max_delay = max_delay if max_delay is not None else config.MAX_DELAY
        self.use_cloudscraper = use_cloudscraper
        self.proxies = proxies if proxies is not None else config.PROXIES
        self.output_dir = output_dir if output_dir is not None else config.OUTPUT_DIR

        self._session: SessionManager | None = None
        self.db = DBStorage(db_path=db_path)

    @property
    def session(self) -> SessionManager:
        """Ленивая инициализация сессии."""
        if self._session is None:
            self._session = SessionManager(
                proxies=self.proxies,
                min_delay=self.min_delay,
                max_delay=self.max_delay,
                use_cloudscraper=self.use_cloudscraper,
            )
        return self._session

    def build_search_url(self, page: int = 1, filters: dict | None = None) -> str:
        """Составить URL поиска."""
        params = {
            "engine_version": 2,
            "p": page,
            "region": self.region,
            "deal_type": self.deal_type,
            "offer_type": self.offer_type,
        }
        if filters:
            params.update(filters)
        query = "&".join(f"{k}={v}" for k, v in params.items())
        return f"https://www.cian.ru/cat.php?{query}"

    def search(
        self,
        pages: int = 1,
        room: int | None = None,
        price_min: int | None = None,
        price_max: int | None = None,
        parse_details: bool = True,
        download_photos_flag: bool = False,
    ) -> list[Listing]:
        """
        Поиск объявлений на CIAN.

        :param pages: количество страниц
        :param room: количество комнат (None = все)
        :param price_min: мин. цена
        :param price_max: макс. цена
        :param parse_details: парсить детальные страницы
        :param download_photos_flag: скачивать фото
        :return: список Listing
        """
        filters: dict = {}
        if room is not None:
            filters["room1"] = room
            filters["room2"] = room
        if price_min is not None:
            filters["price_min"] = price_min
        if price_max is not None:
            filters["price_max"] = price_max

        all_listings: list[Listing] = []

        # --- Шаг 1: Параллельная загрузка всех страниц списка ---
        urls = [self.build_search_url(page, filters) for page in range(1, pages + 1)]
        logger.info("=" * 60)
        logger.info("Загрузка %d страниц списка (параллельно, %d воркеров)...", len(urls), LIST_PAGE_WORKERS)

        page_htmls = self._fetch_pages_parallel(urls, LIST_PAGE_WORKERS)

        # --- Шаг 2: Парсинг страниц списка (последовательно — быстрее) ---
        for page_idx, (url, html) in enumerate(zip(urls, page_htmls), 1):
            if html is None:
                logger.error("Не удалось загрузить страницу %d: %s", page_idx, url)
                continue

            logger.info("=" * 60)
            logger.info("Страница %d: %s", page_idx, url)

            listings = parse_list_page(html)
            if not listings:
                logger.warning("На странице %d не найдено объявлений, стоп", page_idx)
                break

            logger.info("Страница %d: %d объявлений", page_idx, len(listings))
            all_listings.extend(listings)

        # --- Шаг 3: Параллельная загрузка детальных страниц ---
        if parse_details and all_listings:
            logger.info("=" * 60)
            logger.info(
                "Загрузка %d детальных страниц (параллельно, %d воркеров)...", len(all_listings), DETAIL_WORKERS
            )

            detail_urls = [listing.url for listing in all_listings]
            detail_htmls = self._fetch_pages_parallel(detail_urls, DETAIL_WORKERS)

            # --- Шаг 4: Парсинг детальных страниц (последовательно — быстрее) ---
            for listing, html in zip(all_listings, detail_htmls):
                if html is not None:
                    listing = parse_detail_page(html, listing)
                else:
                    logger.warning("Не удалось загрузить детальную страницу: #%s", listing.id)

                listing.scraped_at = datetime.datetime.now().isoformat()

                if download_photos_flag and listing.photos and listing.photos.urls:
                    paths = download_photos(
                        listing.photos.urls,
                        self.output_dir,
                        listing.id,
                        self.session.session,
                    )
                    listing.photos.paths = paths

        # Сохранение в БД
        self._save_to_db(all_listings)
        return all_listings

    def _fetch_pages_parallel(self, urls: list[str], max_workers: int) -> list[str | None]:
        """
        Параллельная загрузка HTML-страниц через ThreadPoolExecutor.

        Каждый воркер создаёт собственную SessionManager, чтобы избежать
        contention на одном соединении.

        :param urls: список URL для загрузки
        :param max_workers: количество воркеров
        :return: список HTML-текстов (None при ошибке), в том же порядке что и urls
        """

        def _fetch(url: str) -> str | None:
            worker = SessionManager(
                proxies=self.proxies,
                min_delay=PARALLEL_DELAY,
                max_delay=PARALLEL_DELAY,
                use_cloudscraper=self.use_cloudscraper,
            )
            resp = worker.get(url)
            return resp.text if resp else None

        results: list[str | None] = [None] * len(urls)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_idx = {executor.submit(_fetch, url): idx for idx, url in enumerate(urls)}
            for future in as_completed(future_to_idx):
                idx = future_to_idx[future]
                try:
                    results[idx] = future.result()
                except Exception as e:
                    logger.error("Ошибка загрузки %s: %s", urls[idx], e)

        return results

    def get_listing(
        self,
        listing_id: str,
        deal_type: str | None = None,
        download_photos_flag: bool = False,
    ) -> Listing | None:
        """
        Получить одно объявление по ID.

        :param listing_id: ID объявления
        :param deal_type: sale / rent_long / ...
        :param download_photos_flag: скачивать фото
        :return: Listing или None
        """
        dt = deal_type or self.deal_type
        url = f"https://www.cian.ru/{dt}/flat/{listing_id}/"
        logger.info("Получение #%s: %s", listing_id, url)

        resp = self.session.get(url)
        if not resp:
            logger.warning("Не удалось загрузить #%s", listing_id)
            return None

        listing = Listing(id=listing_id, url=url, deal_type=dt)
        listing = parse_detail_page(resp.text, listing)
        listing.scraped_at = datetime.datetime.now().isoformat()

        if download_photos_flag and listing.photos and listing.photos.urls:
            paths = download_photos(
                listing.photos.urls,
                self.output_dir,
                listing.id,
                self.session.session,
            )
            listing.photos.paths = paths

        # Сохранение в БД
        self._save_to_db([listing])
        return listing

    def reparse(
        self,
        listing_ids: list[str],
        deal_type: str | None = None,
        download_photos_flag: bool = False,
    ) -> list[Listing]:
        """
        Перепарсить конкретные объявления по ID (параллельно, DETAIL_WORKERS воркеров).

        :param listing_ids: список ID
        :param deal_type: sale / rent_long / ...
        :param download_photos_flag: скачивать фото
        :return: список Listing
        """
        dt = deal_type or self.deal_type
        urls = [f"https://www.cian.ru/{dt}/flat/{lid}/" for lid in listing_ids]
        logger.info("Перепарсинг %d объявлений (параллельно, %d воркеров)...", len(urls), DETAIL_WORKERS)

        # Параллельная загрузка
        detail_htmls = self._fetch_pages_parallel(urls, DETAIL_WORKERS)

        # Последовательный парсинг (быстрее чем параллельный)
        results = []
        for lid, url, html in zip(listing_ids, urls, detail_htmls):
            if html is None:
                logger.warning("Не удалось загрузить #%s", lid)
                continue

            listing = Listing(id=lid, url=url, deal_type=dt)
            listing = parse_detail_page(html, listing)
            listing.scraped_at = datetime.datetime.now().isoformat()

            if download_photos_flag and listing.photos and listing.photos.urls:
                paths = download_photos(
                    listing.photos.urls,
                    self.output_dir,
                    listing.id,
                    self.session.session,
                )
                listing.photos.paths = paths

            results.append(listing)

        self._save_to_db(results)
        return results

    def reparse_all(self, download_photos_flag: bool = False) -> list[Listing]:
        """Перепарсить все объявления из БД."""
        rows = self.db.conn.execute("SELECT id FROM listings").fetchall()
        listing_ids = [r["id"] for r in rows]
        logger.info("Перепарсинг всех %d объявлений из БД", len(listing_ids))
        return self.reparse(listing_ids, download_photos_flag=download_photos_flag)

    def get_listings(
        self,
        offset: int = 0,
        limit: int = 50,
        sort_by: str = "last_seen_at",
        sort_order: str = "DESC",
    ) -> dict:
        """
        Получить объявления из БД с пагинацией.

        :param offset: смещение
        :param limit: лимит
        :param sort_by: поле сортировки
        :param sort_order: ASC / DESC
        :return: {"listings": [...], "total": int}
        """
        # Безопасность — разрешённые поля
        allowed_sort = {
            "id",
            "price",
            "total_area",
            "room_count",
            "first_seen_at",
            "last_seen_at",
        }
        if sort_by not in allowed_sort:
            sort_by = "last_seen_at"
        if sort_order not in ("ASC", "DESC"):
            sort_order = "DESC"

        total = self.db.conn.execute("SELECT COUNT(*) as c FROM listings").fetchone()["c"]

        rows = self.db.conn.execute(
            f"SELECT * FROM listings ORDER BY {sort_by} {sort_order} LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()

        listings = [self._row_to_listing(r) for r in rows]
        return {"listings": listings, "total": total}

    def get_listing_by_id(self, listing_id: str) -> dict | None:
        """Получить одно объявление из БД."""
        row = self.db.get_existing(listing_id)
        if row:
            return self._row_to_listing(row)
        return None

    def get_price_history(self, listing_id: str) -> list[dict]:
        """Получить историю цен для объявления."""
        return self.db.get_price_history(listing_id)

    def get_stats(self) -> dict:
        """Статистика по БД."""
        return self.db.get_stats()

    def save_to_files(self, listings: list[Listing], fmt: str | None = None) -> list[str]:
        """
        Сохранить объявления в файлы JSON/CSV.

        :param listings: список Listing
        :param fmt: "json", "csv", "json,csv" или None (config.OUTPUT_FORMAT)
        :return: список путей к сохранённым файлам
        """
        if fmt is None:
            fmt = config.OUTPUT_FORMAT
        paths = []
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        prefix = f"{self.output_dir}/cian_{self.deal_type}_{self.offer_type}_{timestamp}"

        if "json" in fmt:
            paths.append(save_json(listings, prefix))
        if "csv" in fmt:
            paths.append(save_csv(listings, prefix))
        return paths

    def close(self):
        """Закрыть БД."""
        self.db.close()

    # --- Внутренние методы ---

    def _save_to_db(self, listings: list[Listing]) -> dict:
        """Сохранить объявления в БД, вернуть статистику."""
        new_count = 0
        update_count = 0
        price_changes = []

        for listing in listings:
            result = self.db.upsert(listing)
            if result["action"] == "insert":
                new_count += 1
            else:
                update_count += 1
                if result["price_changed"]:
                    history = self.db.get_price_history(listing.id)
                    price_changes.append(
                        {
                            "id": listing.id,
                            "url": listing.url,
                            "title": listing.title,
                            "old_price": history[-2]["price"] if len(history) >= 2 else "N/A",
                            "new_price": history[-1]["price"],
                        }
                    )

        db_stats = self.db.get_stats()
        logger.info("=" * 60)
        logger.info(
            "Спаршено: %d | Новых: %d | Обновлено: %d | В БД: %d",
            len(listings),
            new_count,
            update_count,
            db_stats["total_listings"],
        )

        if price_changes:
            logger.info("💰 ИЗМЕНЕНИЯ ЦЕН: %d", len(price_changes))
            for pc in price_changes:
                old = f"{pc['old_price']:,}" if pc["old_price"] != "N/A" else "N/A"
                new = f"{pc['new_price']:,}"
                logger.info("  #%s | %s | %s → %s", pc["id"], pc["title"][:60], old, new)

        return {
            "parsed": len(listings),
            "new": new_count,
            "updated": update_count,
            "price_changes": price_changes,
            "db_stats": db_stats,
        }

    @staticmethod
    def _row_to_listing(row) -> dict:
        """Конвертировать sqlite3.Row в dict."""
        d = dict(row)
        # Убрать None → убрать поля с None для чистоты API
        return d
