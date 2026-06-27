"""Сохранение объявлений в JSON."""

import json
import logging
from pathlib import Path

from models.listing import Listing

logger = logging.getLogger(__name__)


def save_json(listings: list[Listing], output_path: str) -> str:
    """Сохранить список объявлений в JSON-файл.

    :param listings: список Listing
    :param output_path: путь к файлу (без расширения)
    :return: полный путь к сохранённому файлу
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = Path(str(path) + ".json")

    data = [listing.to_dict() for listing in listings]

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    logger.info("Сохранено %d объявлений в %s", len(listings), path)
    return str(path)
