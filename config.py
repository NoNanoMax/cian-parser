"""Конфигурация парсера CIAN."""

import os

# --- Основные настройки ---

# Город (region ID для CIAN)
CITY = "Москва"
REGION_ID = 1  # Москва

# Тип сделки: sale, rent_long, rent_short
DEAL_TYPE = "sale"

# Тип жилья: flat, house, land-plot, townhouse
OFFER_TYPE = "flat"

# Количество страниц для парсинга (0 = все доступные)
MAX_PAGES = 4  # 4 страницы × 28 карточек = ~112 объявлений

# Задержка между запросами (сек)
MIN_DELAY = 3.0
MAX_DELAY = 5.0

# --- Прокси (задел) ---
PROXIES = None  # {"http": "http://user:pass@ip:port", "https": "http://user:pass@ip:port"}

# --- Фильтры поиска ---
FILTERS = {
    # "room1": 1,       # мин. комнат
    # "room2": 1,       # макс. комнат
    # "price_min": 5000000,
    # "price_max": 15000000,
    # "sort_by": "date_desc",  # сортировка по дате (новые первыми)
}

# --- Вывод ---
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "output")
OUTPUT_FORMAT = "json,csv"  # json, csv, или json,csv

# --- Парсинг ---
PARSE_DETAILS = True  # Заходить ли на детальные страницы
DOWNLOAD_PHOTOS = False  # Скачивать ли фото
