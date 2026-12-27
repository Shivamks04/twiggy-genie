"""Schema and seeding. SQLite locally, Postgres in production (same code)."""
import json
from pathlib import Path

from sqlalchemy import (JSON, Boolean, Column, Float, ForeignKey, Integer, MetaData,
                        String, Table, create_engine, func, insert, select)

from . import config

engine = create_engine(config.DATABASE_URL, pool_pre_ping=True)
md = MetaData()

restaurants = Table(
    "restaurants", md,
    Column("id", String, primary_key=True), Column("name", String), Column("city", String, index=True),
    Column("cuisine", String), Column("description", String), Column("lat", Float), Column("lng", Float),
    Column("rating", Float), Column("open_hours", String), Column("is_open", Boolean),
    Column("price_band", Integer))
dishes = Table(
    "dishes", md,
    Column("id", String, primary_key=True),
    Column("restaurant_id", ForeignKey("restaurants.id"), index=True),
    Column("name", String), Column("veg_type", String), Column("jain_friendly", Boolean),
    Column("spice_level", Integer), Column("allergens", JSON), Column("price", Integer),
    Column("prep_minutes", Integer), Column("rating", Float))
users = Table(
    "users", md,
    Column("id", Integer, primary_key=True), Column("email", String, unique=True),
    Column("password_hash", String), Column("address", String), Column("city", String),
    Column("lat", Float), Column("lng", Float), Column("diet", String), Column("allergens", JSON),
    Column("budget", Integer))
tokens = Table(
    "tokens", md,
    Column("token_hash", String, primary_key=True),
    Column("user_id", ForeignKey("users.id"), index=True))
cart_items = Table(
    "cart_items", md,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("dish_id", ForeignKey("dishes.id"), primary_key=True),
    Column("quantity", Integer))
confirmations = Table(
    "confirmations", md,
    Column("id", String, primary_key=True), Column("user_id", ForeignKey("users.id"), index=True),
    Column("cart_hash", String), Column("expires_at", Float), Column("used", Boolean))
orders = Table(
    "orders", md,
    Column("id", String, primary_key=True), Column("user_id", ForeignKey("users.id"), index=True),
    Column("restaurant_id", ForeignKey("restaurants.id")), Column("items", JSON),
    Column("total", Integer), Column("eta_minutes", Integer), Column("created_at", Float),
    Column("cancelled", Boolean))
chats = Table(
    "chats", md,
    Column("user_id", ForeignKey("users.id"), primary_key=True), Column("state", JSON))

DATA = Path(__file__).resolve().parent.parent / "data"


def init() -> None:
    md.create_all(engine)
    with engine.begin() as c:
        if c.scalar(select(func.count()).select_from(restaurants)):
            return
        c.execute(insert(restaurants), json.loads((DATA / "restaurants.json").read_text()))
        c.execute(insert(dishes), json.loads((DATA / "dishes.json").read_text()))
