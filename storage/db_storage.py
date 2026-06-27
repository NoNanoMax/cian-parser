"""Хранение объявлений в SQLite с отслеживанием истории цен."""

import logging
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from models.listing import Listing

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    title TEXT,
    price INTEGER,
    price_per_sqm INTEGER,
    deal_type TEXT,
    room_count INTEGER,
    total_area REAL,
    living_area REAL,
    kitchen_area REAL,
    floor INTEGER,
    total_floors INTEGER,
    city TEXT,
    district TEXT,
    residential_complex TEXT,
    metro_station TEXT,
    metro_walk_minutes INTEGER,
    description TEXT,
    author_name TEXT,
    author_type TEXT,
    photo_count INTEGER,
    first_seen_at TEXT,
    last_seen_at TEXT
);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id TEXT NOT NULL,
    price INTEGER,
    price_per_sqm INTEGER,
    recorded_at TEXT NOT NULL,
    FOREIGN KEY (listing_id) REFERENCES listings(id)
);

CREATE INDEX IF NOT EXISTS idx_price_history_listing_id ON price_history(listing_id);
CREATE INDEX IF NOT EXISTS idx_listings_price ON listings(price);
CREATE INDEX IF NOT EXISTS idx_listings_last_seen ON listings(last_seen_at);
"""


class DBStorage:
    """SQLite-хранилище с историей цен."""

    def __init__(self, db_path: str | None = None):
        if db_path is None:
            from config import DB_DIR

            db_path = os.path.join(DB_DIR, "cian.db")
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self._init_schema()
        logger.info("БД открыта: %s", self.db_path)

    def _init_schema(self):
        """Создать таблицы если нет."""
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def exists(self, listing_id: str) -> bool:
        """Проверить, есть ли объявление в БД."""
        row = self.conn.execute("SELECT 1 FROM listings WHERE id = ?", (listing_id,)).fetchone()
        return row is not None

    def get_existing(self, listing_id: str) -> dict | None:
        """Получить существующее объявление."""
        row = self.conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
        return dict(row) if row else None

    def upsert(self, listing: Listing) -> dict:
        """Добавить или обновить объявление. Вернуть {'action': 'insert'|'update', 'price_changed': bool}."""
        now = datetime.now().isoformat()
        result = {"action": "insert", "price_changed": False}

        existing = self.get_existing(listing.id)

        if existing:
            # Обновление
            result["action"] = "update"
            old_price = existing.get("price")
            new_price = listing.price

            if old_price and new_price and old_price != new_price:
                result["price_changed"] = True
                logger.info(
                    "💰 Цена изменена #%s: %s → %s",
                    listing.id,
                    f"{old_price:,}",
                    f"{new_price:,}",
                )

            # Записать историю цены
            self.conn.execute(
                "INSERT INTO price_history (listing_id, price, price_per_sqm, recorded_at) VALUES (?, ?, ?, ?)",
                (listing.id, listing.price, listing.price_per_sqm, now),
            )

            # Обновить запись
            self.conn.execute(
                """UPDATE listings SET
                    url=?, title=?, price=?, price_per_sqm=?, deal_type=?,
                    room_count=?, total_area=?, living_area=?, kitchen_area=?,
                    floor=?, total_floors=?, city=?, district=?,
                    residential_complex=?, metro_station=?, metro_walk_minutes=?,
                    description=?, author_name=?, author_type=?, photo_count=?,
                    last_seen_at=?
                WHERE id=?""",
                (
                    listing.url,
                    listing.title,
                    listing.price,
                    listing.price_per_sqm,
                    listing.deal_type,
                    listing.room_count,
                    listing.total_area,
                    listing.living_area,
                    listing.kitchen_area,
                    listing.floor,
                    listing.total_floors,
                    listing.city,
                    listing.district,
                    listing.residential_complex,
                    listing.metro_station,
                    listing.metro_walk_minutes,
                    listing.description,
                    listing.author.name if listing.author else None,
                    listing.author.type if listing.author else None,
                    listing.photos.count if listing.photos else 0,
                    now,
                    listing.id,
                ),
            )
        else:
            # Новая запись
            self.conn.execute(
                """INSERT INTO listings (
                    id, url, title, price, price_per_sqm, deal_type,
                    room_count, total_area, living_area, kitchen_area,
                    floor, total_floors, city, district,
                    residential_complex, metro_station, metro_walk_minutes,
                    description, author_name, author_type, photo_count,
                    first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    listing.id,
                    listing.url,
                    listing.title,
                    listing.price,
                    listing.price_per_sqm,
                    listing.deal_type,
                    listing.room_count,
                    listing.total_area,
                    listing.living_area,
                    listing.kitchen_area,
                    listing.floor,
                    listing.total_floors,
                    listing.city,
                    listing.district,
                    listing.residential_complex,
                    listing.metro_station,
                    listing.metro_walk_minutes,
                    listing.description,
                    listing.author.name if listing.author else None,
                    listing.author.type if listing.author else None,
                    listing.photos.count if listing.photos else 0,
                    now,
                    now,
                ),
            )
            # Первая запись в историю
            self.conn.execute(
                "INSERT INTO price_history (listing_id, price, price_per_sqm, recorded_at) VALUES (?, ?, ?, ?)",
                (listing.id, listing.price, listing.price_per_sqm, now),
            )

        self.conn.commit()
        return result

    def get_price_history(self, listing_id: str) -> list[dict]:
        """Получить историю цен для объявления."""
        rows = self.conn.execute(
            "SELECT * FROM price_history WHERE listing_id = ? ORDER BY recorded_at ASC",
            (listing_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_stats(self) -> dict:
        """Статистика по БД."""
        total = self.conn.execute("SELECT COUNT(*) as c FROM listings").fetchone()["c"]
        price_changes = self.conn.execute(
            "SELECT COUNT(DISTINCT listing_id) as c FROM price_history WHERE price != (SELECT MIN(price) FROM price_history ph2 WHERE ph2.listing_id = price_history.listing_id)"
        ).fetchone()["c"]
        return {"total_listings": total, "with_price_changes": price_changes}

    def close(self):
        self.conn.close()
