"""
CIAN Parser — парсер объявлений о недвижимости.

Использование:
    python main.py                          # по умолчанию (Москва, sale, flat)
    python main.py --pages 5               # 5 страниц
    python main.py --room 1 --price_max 10000000  # фильтры
    python main.py --deal_type rent_long   # аренда
    python main.py --reparse               # перепарсить ВСЕ объявления из БД
    python main.py --reparse 317927888     # перепарсить конкретное объявление
    python main.py --photos                # скачивать фото
    python main.py --cloudscraper          # использовать cloudscraper для обхода Cloudflare
"""

import argparse
import datetime
import logging
import sys
import time

from scraper.session_manager import SessionManager
from scraper.list_page import parse_list_page
from scraper.detail_page import parse_detail_page
from scraper.photos import download_photos
from storage.json_storage import save_json
from storage.csv_storage import save_csv
from storage.db_storage import DBStorage
from models.listing import Listing

import config

# --- Логирование ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cian")


def build_search_url(page: int = 1) -> str:
    """Составить URL поиска по конфигy."""
    params = {
        "engine_version": 2,
        "p": page,
        "region": config.REGION_ID,
        "deal_type": config.DEAL_TYPE,
        "offer_type": config.OFFER_TYPE,
    }
    params.update(config.FILTERS)
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return f"https://www.cian.ru/cat.php?{query}"


def reparse_listings(listing_ids: list[str], session: SessionManager, download_photos_flag: bool = False) -> list[Listing]:
    """Перепарсить конкретные объявления по ID."""
    results = []
    for lid in listing_ids:
        url = f"https://www.cian.ru/sale/flat/{lid}/"
        logger.info("Перепарсинг #%s: %s", lid, url)

        resp = session.get(url)
        if not resp:
            logger.warning("Не удалось загрузить #%s", lid)
            continue

        listing = Listing(id=lid, url=url, deal_type="sale")
        listing = parse_detail_page(resp.text, listing)
        listing.scraped_at = datetime.datetime.now().isoformat()

        # Скачивание фото
        if download_photos_flag and listing.photos and listing.photos.urls:
            paths = download_photos(
                listing.photos.urls,
                config.OUTPUT_DIR,
                listing.id,
                session.session,
            )
            listing.photos.paths = paths

        results.append(listing)

    return results


def run(
    pages: int = None,
    parse_details: bool = None,
    listing_ids: list[str] | None = None,
    download_photos_flag: bool = False,
    use_cloudscraper: bool = False,
):
    """Основной цикл парсинга."""
    if pages is None:
        pages = config.MAX_PAGES
    if parse_details is None:
        parse_details = config.PARSE_DETAILS

    session = SessionManager(
        proxies=config.PROXIES,
        min_delay=config.MIN_DELAY,
        max_delay=config.MAX_DELAY,
        use_cloudscraper=use_cloudscraper,
    )
    db = DBStorage()

    all_listings: list[Listing] = []
    start_time = time.time()

    # --- Режим перепарсинга ---
    if listing_ids:
        logger.info("=" * 60)
        logger.info("Режим перепарсинга: %d объявлений", len(listing_ids))
        all_listings = reparse_listings(listing_ids, session, download_photos_flag)
    else:
        # --- Обычный режим ---
        for page in range(1, pages + 1):
            url = build_search_url(page)
            logger.info("=" * 60)
            logger.info("Страница %d: %s", page, url)

            resp = session.get(url)
            if not resp:
                logger.error("Не удалось загрузить страницу %d, пропускаем", page)
                continue

            # Парсим карточки
            listings = parse_list_page(resp.text)
            if not listings:
                logger.warning("На странице %d не найдено объявлений, стоп", page)
                break

            logger.info("Страница %d: %d объявлений", page, len(listings))

            # Детальный парсинг
            if parse_details:
                for i, listing in enumerate(listings):
                    logger.info("[%d/%d] Парсинг: #%s %s", i + 1, len(listings), listing.id, listing.url)

                    detail_resp = session.get(listing.url)
                    if detail_resp:
                        listing = parse_detail_page(detail_resp.text, listing)
                    else:
                        logger.warning("Не удалось загрузить детальную страницу: #%s", listing.id)

                    listing.scraped_at = datetime.datetime.now().isoformat()

                    # Скачивание фото
                    if download_photos_flag and listing.photos and listing.photos.urls:
                        paths = download_photos(
                            listing.photos.urls,
                            config.OUTPUT_DIR,
                            listing.id,
                            session.session,
                        )
                        listing.photos.paths = paths

            all_listings.extend(listings)

    # --- Сохранение в БД и отчёт ---
    new_count = 0
    update_count = 0
    price_changes = []

    for listing in all_listings:
        result = db.upsert(listing)
        if result["action"] == "insert":
            new_count += 1
        else:
            update_count += 1
            if result["price_changed"]:
                history = db.get_price_history(listing.id)
                price_changes.append({
                    "id": listing.id,
                    "url": listing.url,
                    "title": listing.title,
                    "old_price": history[-2]["price"] if len(history) >= 2 else "N/A",
                    "new_price": history[-1]["price"],
                    "history": history,
                })

    elapsed = time.time() - start_time
    db_stats = db.get_stats()

    logger.info("=" * 60)
    logger.info("Результаты за %.1f сек:", elapsed)
    logger.info("  Спаршено:   %d", len(all_listings))
    logger.info("  Новых:      %d", new_count)
    logger.info("  Обновлено:  %d", update_count)
    logger.info("  В БД всего: %d", db_stats["total_listings"])

    if price_changes:
        logger.info("=" * 60)
        logger.info("💰 ИЗМЕНЕНИЯ ЦЕН: %d", len(price_changes))
        for pc in price_changes:
            old = f"{pc['old_price']:,}" if pc["old_price"] != "N/A" else "N/A"
            new = f"{pc['new_price']:,}"
            logger.info("  #%s | %s | %s → %s", pc["id"], pc["title"][:60], old, new)

    # --- Сохранение в файлы ---
    if all_listings:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        output_prefix = f"{config.OUTPUT_DIR}/cian_{config.DEAL_TYPE}_{config.OFFER_TYPE}_{timestamp}"

        if "json" in config.OUTPUT_FORMAT:
            save_json(all_listings, output_prefix)
        if "csv" in config.OUTPUT_FORMAT:
            save_csv(all_listings, output_prefix)

        # Статистика
        prices = [l.price for l in all_listings if l.price]
        if prices:
            avg_price = sum(prices) / len(prices)
            logger.info("Средняя цена: %.0f ₽", avg_price)
            logger.info("Мин цена: %.0f ₽", min(prices))
            logger.info("Макс цена: %.0f ₽", max(prices))

    db.close()
    return all_listings


def main():
    parser = argparse.ArgumentParser(description="CIAN Parser")
    parser.add_argument("--pages", type=int, default=None, help="Количество страниц")
    parser.add_argument("--deal_type", default=None, help="sale / rent_long / rent_short")
    parser.add_argument("--offer_type", default=None, help="flat / house / ...")
    parser.add_argument("--room", type=int, default=None, help="Количество комнат")
    parser.add_argument("--price_min", type=int, default=None, help="Мин. цена")
    parser.add_argument("--price_max", type=int, default=None, help="Макс. цена")
    parser.add_argument("--no-details", action="store_true", help="Не парсить детали")
    parser.add_argument("--delay", type=float, default=None, help="Задержка между запросами")

    # Режим перепарсинга
    parser.add_argument(
        "--reparse", nargs="?", const="all", default=None,
        help="Перепарсить объявления. --reparse (без аргумента) = все из БД, "
             "--reparse ID,ID2 = конкретные объявления",
    )

    # Дополнительные опции
    parser.add_argument("--photos", action="store_true", help="Скачивать фотографии")
    parser.add_argument("--cloudscraper", action="store_true", help="Использовать cloudscraper для обхода Cloudflare")

    args = parser.parse_args()

    # Применяем аргументы
    if args.pages:
        config.MAX_PAGES = args.pages
    if args.deal_type:
        config.DEAL_TYPE = args.deal_type
    if args.offer_type:
        config.OFFER_TYPE = args.offer_type
    if args.room:
        config.FILTERS["room1"] = args.room
        config.FILTERS["room2"] = args.room
    if args.price_min:
        config.FILTERS["price_min"] = args.price_min
    if args.price_max:
        config.FILTERS["price_max"] = args.price_max
    if args.delay:
        config.MIN_DELAY = args.delay
        config.MAX_DELAY = args.delay

    parse_details = not args.no_details
    listing_ids = None

    # Режим перепарсинга
    if args.reparse:
        db = DBStorage()
        if args.reparse == "all":
            rows = db.conn.execute("SELECT id FROM listings").fetchall()
            listing_ids = [r["id"] for r in rows]
            logger.info("Перепарсинг всех %d объявлений из БД", len(listing_ids))
        else:
            listing_ids = [x.strip() for x in args.reparse.split(",")]
            logger.info("Перепарсинг %d объявлений: %s", len(listing_ids), listing_ids)
        db.close()

    listings = run(
        parse_details=parse_details,
        listing_ids=listing_ids,
        download_photos_flag=args.photos,
        use_cloudscraper=args.cloudscraper,
    )

    if listings:
        logger.info("Готово! Спаршено %d объявлений.", len(listings))
    else:
        logger.error("Не удалось спарсить ни одного объявления.")
        sys.exit(1)


if __name__ == "__main__":
    main()
