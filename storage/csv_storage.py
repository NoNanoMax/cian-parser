"""Сохранение объявлений в CSV."""

import csv
import logging
from pathlib import Path

from models.listing import Listing

logger = logging.getLogger(__name__)

# Заголовки CSV
HEADERS = [
    "id",
    "url",
    "title",
    "price",
    "price_per_sqm",
    "deal_type",
    "room_count",
    "total_area",
    "living_area",
    "kitchen_area",
    "floor",
    "total_floors",
    "city",
    "district",
    "residential_complex",
    "metro_station",
    "metro_walk_minutes",
    "description",
    "author_name",
    "author_type",
    "photo_count",
    "scraped_at",
]


def _flatten(listing: Listing) -> dict:
    """Расплющить Listing в одноуровневый dict для CSV."""
    d = listing.to_dict()
    flat = {
        "id": d["id"],
        "url": d["url"],
        "title": d["title"],
        "price": d["price"],
        "price_per_sqm": d["price_per_sqm"],
        "deal_type": d["deal_type"],
        "room_count": d["room_count"],
        "total_area": d["total_area"],
        "living_area": d["living_area"],
        "kitchen_area": d["kitchen_area"],
        "floor": d["floor"],
        "total_floors": d["total_floors"],
        "city": d["address"]["city"] if d.get("address") else "",
        "district": d["address"]["district"] if d.get("address") else "",
        "residential_complex": d["residential_complex"],
        "metro_station": d["metro"]["station"] if d.get("metro") else "",
        "metro_walk_minutes": d["metro"]["walk_minutes"] if d.get("metro") else "",
        "description": d["description"][:500],  # ограничим длину
        "author_name": d["author"]["name"] if d.get("author") else "",
        "author_type": d["author"]["type"] if d.get("author") else "",
        "photo_count": d["photos"]["count"] if d.get("photos") else 0,
        "scraped_at": d["scraped_at"],
    }
    return flat


def save_csv(listings: list[Listing], output_path: str) -> str:
    """Сохранить список объявлений в CSV-файл.

    :param listings: список Listing
    :param output_path: путь к файлу (без расширения)
    :return: полный путь к сохранённому файлу
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = Path(str(path) + ".csv")

    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        writer.writeheader()
        for listing in listings:
            writer.writerow(_flatten(listing))

    logger.info("Сохранено %d объявлений в %s", len(listings), path)
    return str(path)
