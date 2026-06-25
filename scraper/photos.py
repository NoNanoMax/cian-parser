"""Модуль скачивания фотографий."""

import os
import logging
from pathlib import Path
from typing import List

import requests

logger = logging.getLogger(__name__)


def download_photos(
    urls: List[str], output_dir: str, listing_id: str, session: requests.Session
) -> List[str]:
    """Скачать фотографии объявления и сохранить в папку.

    :param urls: список URL фотографий
    :param output_dir: директория для сохранения
    :param listing_id: ID объявления для именования папки
    :param session: requests.Session для скачивания
    :return: список путей к сохранённым файлам
    """
    if not urls:
        return []

    photo_dir = Path(output_dir) / "photos" / listing_id
    photo_dir.mkdir(parents=True, exist_ok=True)

    saved_paths: List[str] = []
    # Фильтруем SVG-плейсхолдеры
    filtered_urls = [u for u in urls if not u.startswith("data:")]
    logger.info("Скачивание %d фото для #%s", len(filtered_urls), listing_id)

    for i, url in enumerate(filtered_urls):
        filename = f"photo_{i + 1}.jpg"
        filepath = photo_dir / filename

        try:
            resp = session.get(url, timeout=15)
            if resp.status_code == 200:
                filepath.write_bytes(resp.content)
                saved_paths.append(str(filepath))
        except Exception as e:
            logger.debug("Ошибка скачивания фото #%d: %s", i + 1, e)

    logger.info("Сохранено %d/%d фото для #%s", len(saved_paths), len(filtered_urls), listing_id)
    return saved_paths
