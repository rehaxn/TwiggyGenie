"""Local SQLite persistence for the supplied catalogue and one CLI profile."""

import json
from pathlib import Path

from sqlalchemy import (
    JSON, Boolean, Column, Float, ForeignKey, Integer, MetaData, String,
    Table, URL, create_engine, event, select,
)
from sqlalchemy.dialects.sqlite import insert

_schema = MetaData()
_restaurants = Table(
    "restaurants", _schema,
    Column("id", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("city", String, nullable=False),
    Column("cuisine", String, nullable=False),
    Column("description", String, nullable=False),
    Column("lat", Float, nullable=False),
    Column("lng", Float, nullable=False),
    Column("rating", Float, nullable=False),
    Column("open_hours", String, nullable=False),
    Column("is_open", Boolean, nullable=False),
    Column("price_band", Integer, nullable=False),
)
_dishes = Table(
    "dishes", _schema,
    Column("id", String, primary_key=True),
    Column("restaurant_id", ForeignKey("restaurants.id"), nullable=False, index=True),
    Column("name", String, nullable=False),
    Column("veg_type", String, nullable=False),
    Column("jain_friendly", Boolean, nullable=False),
    Column("spice_level", Integer, nullable=False),
    Column("allergens", JSON, nullable=False),
    Column("price", Integer, nullable=False),
    Column("prep_minutes", Integer, nullable=False),
    Column("rating", Float, nullable=False),
)
_settings = Table(
    "settings", _schema,
    Column("key", String, primary_key=True),
    Column("value", JSON, nullable=False),
)
_allergens = {"peanut", "tree_nut", "soy", "gluten", "shellfish", "egg", "dairy"}


def _load(directory: Path, table: Table) -> list[dict]:
    path = directory / f"{table.name}.json"
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{path.name} must contain a nonempty array")
    seen = set()
    for i, row in enumerate(rows):
        label = f"{path.name}[{i}]"
        if not isinstance(row, dict) or set(row) != set(table.c.keys()):
            raise ValueError(f"{label}: unexpected or missing fields")
        for column in table.c:
            value = row[column.name]
            kind = column.type.python_type
            if isinstance(column.type, JSON):
                valid = isinstance(value, list) and all(
                    isinstance(a, str) and a in _allergens for a in value
                )
            elif kind is float:
                valid = type(value) in (int, float)
            else:
                valid = type(value) is kind and (kind is not str or value.strip())
            if not valid:
                raise ValueError(f"{label}: invalid {column.name}")
        if row["id"] in seen:
            raise ValueError(f"{label}: duplicate ID {row['id']}")
        seen.add(row["id"])
        if not 0 <= row["rating"] <= 5:
            raise ValueError(f"{label}: invalid rating")
        if table is _restaurants:
            if not (-90 <= row["lat"] <= 90 and -180 <= row["lng"] <= 180
                    and 1 <= row["price_band"] <= 4):
                raise ValueError(f"{label}: invalid coordinates or price band")
        elif not (
            row["veg_type"] in {"veg", "egg", "nonveg"}
            and (not row["jain_friendly"] or row["veg_type"] == "veg")
            # The source contains 430 level-zero dishes despite its 1–5 README.
            and 0 <= row["spice_level"] <= 5
            and row["price"] > 0 and row["prep_minutes"] >= 0
        ):
            raise ValueError(f"{label}: inconsistent dietary or numeric fields")
    return rows


def _enable_foreign_keys(connection, _record):
    connection.execute("PRAGMA foreign_keys = ON")


class Catalog:
    """Shared catalogue repository for a migrated SQL database."""

    def __init__(self, engine):
        self.engine = engine

    def seed(self, data_dir: str | Path) -> None:
        restaurants = _load(Path(data_dir), _restaurants)
        dishes = _load(Path(data_dir), _dishes)
        ids = {row["id"] for row in restaurants}
        for dish in dishes:
            if dish["restaurant_id"] not in ids:
                raise ValueError(f"{dish['id']}: unknown restaurant")
        with self.engine.begin() as conn:
            if conn.dialect.name == "postgresql":
                conn.exec_driver_sql("LOCK TABLE restaurants, dishes IN SHARE ROW EXCLUSIVE MODE")
            if self._read(conn) == (restaurants, dishes):
                return
            conn.execute(_dishes.delete())
            conn.execute(_restaurants.delete())
            conn.execute(_restaurants.insert(), restaurants)
            conn.execute(_dishes.insert(), dishes)

    @staticmethod
    def _read(conn):
        def read(table):
            result = conn.execute(select(table).order_by(table.c.id))
            return [dict(row) for row in result.mappings()]

        return read(_restaurants), read(_dishes)

    def catalog(self):
        with self.engine.connect() as conn:
            return self._read(conn)


class Store(Catalog):
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(URL.create("sqlite", database=str(path)))
        event.listen(self.engine, "connect", _enable_foreign_keys)
        _schema.create_all(self.engine)

    def profile(self) -> dict:
        with self.engine.connect() as conn:
            return conn.scalar(select(_settings.c.value).where(_settings.c.key == "profile")) or {}

    def save_profile(self, profile: dict) -> None:
        statement = insert(_settings).values(key="profile", value=profile)
        with self.engine.begin() as conn:
            conn.execute(statement.on_conflict_do_update(
                index_elements=["key"], set_={"value": statement.excluded.value}
            ))

    def close(self) -> None:
        self.engine.dispose()
