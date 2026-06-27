"""Парсер страницы списка объявлений CIAN."""

import logging
import re

from bs4 import BeautifulSoup

from models.listing import Listing

logger = logging.getLogger(__name__)


def parse_list_page(html: str) -> list[Listing]:
    """Извлечь базовые данные карточек со страницы поиска.

    :param html: HTML-код страницы списка
    :return: список Listing с базовыми полями
    """
    soup = BeautifulSoup(html, "lxml")
    cards = soup.find_all(attrs={"data-testid": "offer-card"})
    logger.info("Найдено карточек: %d", len(cards))

    listings = []
    for card in cards:
        listing = _parse_card(card)
        if listing and listing.url:
            listings.append(listing)

    logger.info("Успаршено карточек: %d", len(listings))
    return listings


def _parse_card(card) -> Listing | None:
    """Парсинг одной карточки."""
    listing = Listing()

    # URL — ищем первую ссылку с /sale/ или /rent/
    title_link = card.find("a", attrs={"data-name": "TitleComponent"})
    if not title_link:
        title_link = card.find("a", attrs={"data-mark": "OfferTitle"})
    if not title_link:
        # fallback: ищем любую ссылку с /sale/flat/ или /rent/
        title_link = card.find("a", href=re.compile(r"/(sale|rent)/"))

    if title_link and title_link.get("href"):
        href = title_link["href"]
        # Убираем query параметры
        listing.url = href.split("?")[0]
        # Извлекаем ID из URL: /sale/flat/317927888/
        match = re.search(r"/(sale|rent)/\w+/(\d+)/", listing.url)
        if match:
            listing.id = match.group(2)
            listing.deal_type = match.group(1)

    # Заголовок (название ЖК)
    title_el = card.find(attrs={"data-mark": "OfferTitle"})
    if title_el:
        listing.title = title_el.get_text(strip=True)

    # Подзаголовок: "1-комн. квартира, 46,5 м², 2/18 этаж"
    subtitle_el = card.find(attrs={"data-mark": "OfferSubtitle"})
    if subtitle_el:
        subtitle = subtitle_el.get_text(strip=True)
        listing._raw_subtitle = subtitle  # сохраняем для дальнейшей обработки
        _parse_subtitle(subtitle, listing)

    # Цена
    price_el = card.find(attrs={"data-mark": "MainPrice"})
    if price_el:
        listing.price = _parse_price(price_el.get_text())

    # Цена за м²
    price_info_el = card.find(attrs={"data-mark": "PriceInfo"})
    if price_info_el:
        listing.price_per_sqm = _parse_price(price_info_el.get_text())

    # Метро
    special_geo = card.find(attrs={"data-name": "SpecialGeo"})
    if special_geo:
        # Название станции — текст в div
        station_el = special_geo.find("div")
        if station_el:
            listing.metro_station = station_el.get_text(strip=True)
        # Время пешком
        remoteness = special_geo.find("div", class_=lambda x: x and "remoteness" in str(x) if x else False)
        if not remoteness:
            remoteness = special_geo.find("div", string=re.compile(r"\d+ минут?"))
        if remoteness:
            walk_text = remoteness.get_text(strip=True)
            walk_match = re.search(r"(\d+)", walk_text)
            if walk_match:
                listing.metro_walk_minutes = int(walk_match.group(1))

    # Адрес из GeoLabel
    geo_labels = card.find_all(attrs={"data-name": "GeoLabel"})
    if geo_labels:
        geo_texts = [g.get_text(strip=True) for g in geo_labels]
        # Москва, ЮАО, р-н Донской, м. Ленинский проспект, ЖК
        for text in geo_texts:
            if text.lower().startswith("м."):
                listing.metro_station = text[2:].strip()
            elif "р-н" in text.lower() or "район" in text.lower():
                listing.district = text
            elif listing.city == "":
                listing.city = text

    # Описание (краткое)
    desc_el = card.find(attrs={"data-name": "Description"})
    if desc_el:
        listing.description = desc_el.get_text(strip=True)

    # Мини-фото (первое)
    first_img = card.find("img", src=True)
    if first_img:
        listing.photo_url = first_img["src"]

    return listing


def _parse_subtitle(subtitle: str, listing: Listing):
    """Парсинг подзаголовка: '1-комн. квартира, 46,5 м², 2/18 этаж'."""
    # Комнаты
    room_match = re.search(r"(\d+)-комн\.", subtitle)
    if room_match:
        listing.room_count = int(room_match.group(1))
    elif "студия" in subtitle.lower():
        listing.room_count = 0

    # Площадь
    area_match = re.search(r"([\d,]+)\s*м²", subtitle)
    if area_match:
        listing.total_area = float(area_match.group(1).replace(",", "."))

    # Этаж / всего этажей
    floor_match = re.search(r"(\d+)/(\d+)\s*этаж", subtitle)
    if floor_match:
        listing.floor = int(floor_match.group(1))
        listing.total_floors = int(floor_match.group(2))


def _parse_price(text: str) -> int | None:
    """Извлечь цену из текста типа '44 426 100 ₽' или '955 400 ₽/м²'."""
    # Убираем всё кроме цифр и пробелов
    match = re.search(r"([\d\s]+)", text)
    if match:
        digits = match.group(1).replace(" ", "").replace("\xa0", "")
        return int(digits)
    return None
