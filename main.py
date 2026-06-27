"""
CIAN Parser — CLI-обёртка над api.py.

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
import logging
import sys
import time

import config
from api import CianParser

# --- Логирование ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cian")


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
        "--reparse",
        nargs="?",
        const="all",
        default=None,
        help="Перепарсить объявления. --reparse (без аргумента) = все из БД, --reparse ID,ID2 = конкретные объявления",
    )

    # Дополнительные опции
    parser.add_argument("--photos", action="store_true", help="Скачивать фотографии")
    parser.add_argument("--cloudscraper", action="store_true", help="Использовать cloudscraper для обхода Cloudflare")

    args = parser.parse_args()

    # Параметры
    pages = args.pages or config.MAX_PAGES
    parse_details = not args.no_details
    delay = args.delay if args.delay else None

    # Создаём парсер
    p = CianParser(
        deal_type=args.deal_type,
        offer_type=args.offer_type,
        min_delay=delay,
        max_delay=delay,
        use_cloudscraper=args.cloudscraper,
    )

    start_time = time.time()

    # --- Режим перепарсинга ---
    if args.reparse:
        if args.reparse == "all":
            listings = p.reparse_all(download_photos_flag=args.photos)
        else:
            listing_ids = [x.strip() for x in args.reparse.split(",")]
            logger.info("Перепарсинг %d объявлений: %s", len(listing_ids), listing_ids)
            listings = p.reparse(listing_ids, download_photos_flag=args.photos)
    else:
        # --- Обычный режим ---
        listings = p.search(
            pages=pages,
            room=args.room,
            price_min=args.price_min,
            price_max=args.price_max,
            parse_details=parse_details,
            download_photos_flag=args.photos,
        )

    # --- Сохранение в файлы ---
    if listings:
        paths = p.save_to_files(listings)
        if paths:
            for path in paths:
                logger.info("Сохранено: %s", path)

        # Статистика
        prices = [listing.price for listing in listings if listing.price]
        if prices:
            logger.info("Средняя цена: %.0f ₽", sum(prices) / len(prices))
            logger.info("Мин цена: %.0f ₽", min(prices))
            logger.info("Макс цена: %.0f ₽", max(prices))

    elapsed = time.time() - start_time
    p.close()

    if listings:
        logger.info("Готово! Спаршено %d объявлений за %.1f сек.", len(listings), elapsed)
    else:
        logger.error("Не удалось спарсить ни одного объявления.")
        sys.exit(1)


if __name__ == "__main__":
    main()
