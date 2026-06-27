from dataclasses import asdict, dataclass, field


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
    walk_minutes: int | None = None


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
    price: int | None = None
    price_per_sqm: int | None = None
    deal_type: str = ""  # "sale" / "rent_long" / "rent_short"
    room_count: int | None = None
    total_area: float | None = None
    living_area: float | None = None
    kitchen_area: float | None = None
    floor: int | None = None
    total_floors: int | None = None

    address: Address | None = None
    metro: Metro | None = None
    residential_complex: str = ""

    # Convenience attrs, set from list_page before detail parsing
    city: str = ""
    district: str = ""
    metro_station: str = ""
    metro_walk_minutes: int | None = None
    photo_url: str = ""

    description: str = ""
    features: list[str] = field(default_factory=list)
    photos: Photos | None = None

    author: Author | None = None

    published_date: str | None = None
    updated_date: str | None = None
    scraped_at: str | None = None

    def to_dict(self) -> dict:
        """Конвертировать в dict для JSON/CSV."""
        d = asdict(self)
        return d
