"""
CIAN Parser — FastAPI HTTP-сервер.

Запуск:
    python server.py              # по умолчанию 0.0.0.0:8000
    python server.py --port 9000  # кастомный порт

API-эндпоинты:
    POST   /api/search            — запустить поиск объявлений
    GET    /api/listings          — получить объявления из БД (пагинация)
    GET    /api/listings/{id}     — одно объявление из БД
    GET    /api/listings/{id}/price-history — история цен
    POST   /api/listings/{id}/reparse       — перепарсить одно объявление
    POST   /api/reparse-all                 — перепарсить все из БД
    GET    /api/stats           — статистика по БД
    GET    /api/health          — проверка здоровья
"""

import argparse
import logging
import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api import CianParser
import config

# --- Логирование ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("cian.server")

# --- Глобальный парсер (создаётся при старте сервера) ---
_parser: Optional[CianParser] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Инициализация при старте и закрытие при остановке."""
    global _parser
    _parser = CianParser()
    logger.info("CIAN Parser API запущен. БД: %s", _parser.db.db_path)
    yield
    _parser.close()
    logger.info("CIAN Parser API остановлен.")


app = FastAPI(
    title="CIAN Parser API",
    description="REST API для парсинга объявлений с cian.ru",
    version="1.0.0",
    lifespan=lifespan,
)


# --- Pydantic-модели запросов/ответов ---

class SearchRequest(BaseModel):
    pages: int = Field(1, ge=1, le=50, description="Количество страниц")
    room: Optional[int] = Field(None, ge=0, description="Количество комнат")
    price_min: Optional[int] = Field(None, ge=0, description="Мин. цена (₽)")
    price_max: Optional[int] = Field(None, ge=0, description="Макс. цена (₽)")
    parse_details: bool = Field(True, description="Парсить детальные страницы")
    download_photos: bool = Field(False, description="Скачивать фотографии")


class SearchResponse(BaseModel):
    parsed: int
    new: int
    updated: int
    price_changes: int
    total_in_db: int
    listings: list[dict]


class ListingResponse(BaseModel):
    id: str
    url: str
    title: str
    price: Optional[int] = None
    price_per_sqm: Optional[int] = None
    deal_type: str = ""
    room_count: Optional[int] = None
    total_area: Optional[float] = None
    living_area: Optional[float] = None
    kitchen_area: Optional[float] = None
    floor: Optional[int] = None
    total_floors: Optional[int] = None
    city: str = ""
    district: str = ""
    residential_complex: str = ""
    metro_station: str = ""
    metro_walk_minutes: Optional[int] = None
    description: str = ""
    photo_count: int = 0
    scraped_at: Optional[str] = None


class PriceHistoryEntry(BaseModel):
    id: int
    listing_id: str
    price: Optional[int] = None
    price_per_sqm: Optional[int] = None
    recorded_at: str


class StatsResponse(BaseModel):
    total_listings: int
    with_price_changes: int


class HealthResponse(BaseModel):
    status: str
    db_path: str
    total_listings: int


# --- Эндпоинты ---

@app.get("/api/health", response_model=HealthResponse, tags=["Health"])
async def health():
    """Проверка здоровья сервера."""
    stats = _parser.get_stats()
    return HealthResponse(
        status="ok",
        db_path=str(_parser.db.db_path),
        total_listings=stats["total_listings"],
    )


@app.post("/api/search", response_model=SearchResponse, tags=["Search"])
async def search(req: SearchRequest):
    """
    Запустить поиск объявлений на CIAN.

    Парсит страницы поиска и сохраняет результаты в БД.
    """
    try:
        listings = _parser.search(
            pages=req.pages,
            room=req.room,
            price_min=req.price_min,
            price_max=req.price_max,
            parse_details=req.parse_details,
            download_photos_flag=req.download_photos,
        )

        stats = _parser.db.get_stats()
        # Считаем price_changes через историю
        price_change_count = sum(
            1 for l in listings
            if _parser.get_price_history(l.id) and len(_parser.get_price_history(l.id)) >= 2
        )

        # Конвертируем Listing → dict
        listing_dicts = [l.to_dict() for l in listings]

        return SearchResponse(
            parsed=len(listings),
            new=0,  # счётчик в _save_to_db, но нам достаточно total
            updated=0,
            price_changes=price_change_count,
            total_in_db=stats["total_listings"],
            listings=listing_dicts,
        )
    except Exception as e:
        logger.error("Ошибка поиска: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/listings", tags=["Listings"])
async def get_listings(
    offset: int = Query(0, ge=0, description="Смещение"),
    limit: int = Query(50, ge=1, le=200, description="Лимит"),
    sort_by: str = Query("last_seen_at", description="Поле сортировки"),
    sort_order: str = Query("DESC", pattern="^(ASC|DESC)$", description="ASC или DESC"),
):
    """
    Получить объявления из БД с пагинацией.
    """
    result = _parser.get_listings(offset=offset, limit=limit, sort_by=sort_by, sort_order=sort_order)
    return {
        "listings": result["listings"],
        "total": result["total"],
        "offset": offset,
        "limit": limit,
    }


@app.get("/api/listings/{listing_id}", tags=["Listings"])
async def get_listing(listing_id: str):
    """
    Получить одно объявление из БД по ID.
    """
    listing = _parser.get_listing_by_id(listing_id)
    if not listing:
        raise HTTPException(status_code=404, detail=f"Объявление {listing_id} не найдено")
    return listing


@app.get("/api/listings/{listing_id}/price-history", tags=["Listings"])
async def get_price_history(listing_id: str):
    """
    Получить историю цен для объявления.
    """
    history = _parser.get_price_history(listing_id)
    if not history:
        raise HTTPException(status_code=404, detail=f"История цен для {listing_id} пуста")
    return {"listing_id": listing_id, "history": history}


@app.post("/api/listings/{listing_id}/reparse", tags=["Listings"])
async def reparse_listing(listing_id: str, download_photos: bool = False):
    """
    Перепарсить одно объявление (получить свежие данные с CIAN).
    """
    # Проверим, есть ли в БД
    existing = _parser.get_listing_by_id(listing_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"Объявление {listing_id} не найдено в БД")

    listings = _parser.reparse([listing_id], download_photos_flag=download_photos)
    if not listings:
        raise HTTPException(status_code=500, detail="Не удалось перепарсить")

    return {
        "id": listing_id,
        "listing": listings[0].to_dict(),
        "price_history": _parser.get_price_history(listing_id),
    }


@app.post("/api/reparse-all", tags=["Reparse"])
async def reparse_all(download_photos: bool = False):
    """
    Перепарсить все объявления из БД.
    """
    listings = _parser.reparse_all(download_photos_flag=download_photos)
    stats = _parser.db.get_stats()

    return {
        "parsed": len(listings),
        "total_in_db": stats["total_listings"],
    }


@app.get("/api/stats", response_model=StatsResponse, tags=["Stats"])
async def stats():
    """Статистика по БД."""
    return _parser.get_stats()


# --- CLI ---

def main():
    import uvicorn

    arg_parser = argparse.ArgumentParser(description="CIAN Parser API Server")
    arg_parser.add_argument("--host", default="0.0.0.0", help="Host (default: 0.0.0.0)")
    arg_parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    args = arg_parser.parse_args()

    logger.info("Запуск CIAN Parser API на %s:%d", args.host, args.port)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
