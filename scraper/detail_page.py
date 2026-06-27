"""Парсер детальной страницы объявления CIAN (новостройка + вторичка)."""

import logging
import re

from bs4 import BeautifulSoup

from models.listing import Address, Author, Listing, Metro, Photos

logger = logging.getLogger(__name__)


def parse_detail_page(html: str, listing: Listing) -> Listing:
    """Дополнить Listing данными с детальной страницы.

    Работает и для новостроек, и для вторички.

    :param html: HTML-код детальной страницы
    :param listing: Listing с базовыми данными из list_page
    :return: обогащённый Listing
    """
    soup = BeautifulSoup(html, "lxml")

    listing = _parse_title(soup, listing)
    listing = _parse_price(soup, listing)
    listing = _parse_address(soup, listing)
    listing = _parse_summary_info(soup, listing)
    listing = _parse_description(soup, listing)
    listing = _parse_metro(soup, listing)
    listing = _parse_photos(soup, listing)
    listing = _parse_author(soup, listing)
    listing = _parse_offer_facts(soup, listing)

    return listing


def _parse_title(soup, listing: Listing) -> Listing:
    """Заголовок страницы."""
    title_el = soup.find(attrs={"data-name": "OfferTitleNew"})
    if title_el:
        listing.title = title_el.get_text(strip=True)
    return listing


def _parse_price(soup, listing: Listing) -> Listing:
    """Цена и цена за м². Работает для новостройки и вторички."""
    # Ищем price-amount внутри PriceInfo или NewbuildingPriceInfo
    price_el = soup.find(attrs={"data-testid": "price-amount"})
    if price_el:
        listing.price = _extract_int(price_el.get_text())

    # Цена за метр — в OfferFactsInSidebar
    facts = soup.find(attrs={"data-name": "OfferFactsInSidebar"})
    if facts:
        for item in facts.find_all(attrs={"data-name": "OfferFactItem"}):
            spans = item.find_all("span")
            if len(spans) >= 2:
                label = spans[0].get_text(strip=True)
                value = spans[1].get_text(strip=True)
                if "цена за метр" in label.lower():
                    listing.price_per_sqm = _extract_int(value)
    return listing


def _parse_address(soup, listing: Listing) -> Listing:
    """Адрес: город, район, ЖК."""
    address_container = soup.find(attrs={"data-name": "AddressContainer"})
    if address_container:
        items = address_container.find_all(attrs={"data-name": "AddressItem"})
        parts = [item.get_text(strip=True) for item in items]

        address = Address()
        address.full_address = ", ".join(parts)

        for part in parts:
            lower = part.lower()
            if "москв" in lower or "санкт" in lower or "питерб" in lower:
                address.city = part
            elif "р-н" in lower or "район" in lower:
                address.district = part
            elif "жк" in lower or "жилой комплекс" in lower or "жил. комплекс" in lower:
                listing.residential_complex = part
            elif "ул" in lower or "проспект" in lower or "бульвар" in lower or "шоссе" in lower:
                address.street = part

        listing.address = address

    # ЖК из OfferSummaryInfoLayout
    summary = soup.find(attrs={"data-name": "OfferSummaryInfoLayout"})
    if summary and not listing.residential_complex:
        for item in summary.find_all(attrs={"data-name": "OfferSummaryInfoItem"}):
            ps = item.find_all("p")
            if len(ps) >= 2:
                label = ps[0].get_text(strip=True).lower()
                value = ps[1].get_text(strip=True)
                if "жилой" in label or "комплекс" in label or "жк" in label:
                    listing.residential_complex = value

    return listing


def _parse_summary_info(soup, listing: Listing) -> Listing:
    """Характеристики из OfferSummaryInfoLayout (работает для новостройки и вторички)."""
    summary = soup.find(attrs={"data-name": "OfferSummaryInfoLayout"})
    if not summary:
        return listing

    for item in summary.find_all(attrs={"data-name": "OfferSummaryInfoItem"}):
        ps = item.find_all("p")
        if len(ps) < 2:
            continue
        label = ps[0].get_text(strip=True).lower()
        value = ps[1].get_text(strip=True)

        if "общая площадь" in label:
            listing.total_area = _extract_float(value)
        elif "жилая площадь" in label:
            listing.living_area = _extract_float(value)
        elif "площадь кухни" in label:
            listing.kitchen_area = _extract_float(value)
        elif "этаж" in label and "всего" not in label:
            floor_match = re.search(r"(\d+)", value)
            if floor_match:
                listing.floor = int(floor_match.group(1))
        elif "этажей" in label or "этажность" in label:
            floor_match = re.search(r"(\d+)", value)
            if floor_match:
                listing.total_floors = int(floor_match.group(1))
        elif "комнат" in label or "комнаты" in label:
            room_match = re.search(r"(\d+)", value)
            if room_match:
                listing.room_count = int(room_match.group(1))
            elif "студия" in value.lower():
                listing.room_count = 0

    return listing


def _parse_description(soup, listing: Listing) -> Listing:
    """Полное описание."""
    desc_el = soup.find(attrs={"data-name": "Description"})
    if desc_el:
        listing.description = desc_el.get_text(strip=True)
    return listing


def _parse_metro(soup, listing: Listing) -> Listing:
    """Метро: станции и время пешком."""
    underground_list = soup.find(attrs={"data-name": "UndergroundList"})
    if not underground_list:
        return listing

    items = underground_list.find_all(attrs={"data-name": "UndergroundItem"})
    metros = []
    for item in items:
        # Название станции — в ссылке
        link = item.find("a", class_=lambda x: x and "underground_link" in str(x) if x else False)
        if not link:
            link = item.find("a")
        station_name = link.get_text(strip=True) if link else ""

        # Время пешком
        time_span = item.find("span", class_=lambda x: x and "underground_time" in str(x) if x else False)
        walk_minutes = None
        if time_span:
            m = re.search(r"(\d+)", time_span.get_text())
            if m:
                walk_minutes = int(m.group(1))

        if station_name:
            metros.append(Metro(station=station_name, walk_minutes=walk_minutes))

    # Сохраняем первое метро как основное, остальные в features
    if metros:
        listing.metro = metros[0]
        if len(metros) > 1:
            for m in metros[1:]:
                walk = f" ({m.walk_minutes} мин.)" if m.walk_minutes else ""
                listing.features.append(f"Метро: {m.station}{walk}")

    return listing


def _parse_photos(soup, listing: Listing) -> Listing:
    """Фотографии (фильтруем SVG-плейсхолдеры)."""
    gallery = soup.find(attrs={"data-name": "OfferGallery"})
    if gallery:
        imgs = gallery.find_all("img", src=True)
        # Фильтруем data:image/svg+xml плейсхолдеры
        urls = [img["src"] for img in imgs if img["src"] and not img["src"].startswith("data:")]
        photos = Photos(count=len(urls), urls=urls)
        listing.photos = photos

    return listing


def _parse_author(soup, listing: Listing) -> Listing:
    """Автор объявления (застройщик, агент, собственник)."""
    author_el = soup.find(attrs={"data-name": "AuthorAside"})
    if not author_el:
        return listing

    # Ищем AuthorBrandingAside
    branding = author_el.find(attrs={"data-name": "AuthorBrandingAside"})
    if branding:
        name_el = branding.find(attrs={"data-name": "AuthorLink"})
        if name_el:
            name = name_el.get_text(strip=True)
            author = Author(name=name, type="developer")
            listing.author = author

    # Если нет branding, ищем AgencyBrandingAsideCardComponent (агент)
    if not listing.author:
        agency = author_el.find(attrs={"data-name": "AgencyBrandingAsideCardComponent"})
        if agency:
            name_el = agency.find("a")
            if name_el:
                name = name_el.get_text(strip=True)
                author = Author(name=name, type="agent")
                listing.author = author

    return listing


def _parse_offer_facts(soup, listing: Listing) -> Listing:
    """Дополнительные факты из OfferFactsInSidebar."""
    facts = soup.find(attrs={"data-name": "OfferFactsInSidebar"})
    if facts:
        for item in facts.find_all(attrs={"data-name": "OfferFactItem"}):
            spans = item.find_all("span")
            if len(spans) >= 2:
                label = spans[0].get_text(strip=True)
                value = spans[1].get_text(strip=True)
                # Не дублируем цену за метр
                if "цена за метр" not in label.lower():
                    listing.features.append(f"{label}: {value}")

    return listing


def _extract_int(text: str) -> int | None:
    """Извлечь целое число из текста."""
    digits = re.sub(r"[^\d]", "", text)
    if digits:
        return int(digits)
    return None


def _extract_float(text: str) -> float | None:
    """Извлечь float из текста (заменяет запятую на точку)."""
    match = re.search(r"([\d,]+)", text)
    if match:
        return float(match.group(1).replace(",", "."))
    return None
