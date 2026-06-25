from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional


@dataclass
class Address:
    city: str = ""
    district: str = ""
    street: str = ""
    house: str = ""
    full_address: str = ""


@dataclass
class Metro:
    station: str = ""
    walk_minutes: Optional[int] = None


@dataclass
class Author:
    name: str = ""
    type: str = ""  # "agent", "developer", "owner"


@dataclass
class Photos:
    count: int = 0
    urls: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)


@dataclass
class Listing:
    """Модель одного объявления с CIAN."""

    id: str = ""
    url: str = ""
    title: str = ""
    price: Optional[int] = None
    price_per_sqm: Optional[int] = None
    deal_type: str = ""  # "sale" / "rent_long" / "rent_short"
    room_count: Optional[int] = None
    total_area: Optional[float] = None
    living_area: Optional[float] = None
    kitchen_area: Optional[float] = None
    floor: Optional[int] = None
    total_floors: Optional[int] = None

    address: Optional[Address] = None
    metro: Optional[Metro] = None
    residential_complex: str = ""

    # Convenience attrs, set from list_page before detail parsing
    city: str = ""
    district: str = ""
    metro_station: str = ""
    metro_walk_minutes: Optional[int] = None
    photo_url: str = ""

    description: str = ""
    features: list[str] = field(default_factory=list)
    photos: Optional[Photos] = None

    author: Optional[Author] = None

    published_date: Optional[str] = None
    updated_date: Optional[str] = None
    scraped_at: Optional[str] = None

    def to_dict(self) -> dict:
        """Конвертировать в dict для JSON/CSV."""
        d = asdict(self)
        return d
