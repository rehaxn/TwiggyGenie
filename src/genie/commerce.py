"""Authenticated carts, transactional checkout and simulated order tracking."""

import json
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from time import time
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import JSON, Boolean, Column, Float, ForeignKey, MetaData, String, Table, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .auth import current_user, get_profile, users
from .core.rules import recommend


router = APIRouter(prefix="/api", tags=["commerce"])
User = Annotated[str, Depends(current_user)]
metadata = MetaData()
carts = Table(
    "carts", metadata,
    Column("user_id", ForeignKey(users.c.id), primary_key=True),
    Column("quantities", JSON, nullable=False),
    Column("confirmation", JSON(none_as_null=True)),
)
orders = Table(
    "orders", metadata,
    Column("order_id", String, primary_key=True),
    Column("user_id", ForeignKey(users.c.id), nullable=False, index=True),
    Column("snapshot", JSON, nullable=False),
    Column("created_at", Float, nullable=False),
    Column("cancelled", Boolean, nullable=False, default=False),
)
STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


class Quantity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(strict=True, ge=1, le=1000)
    max_price: int | None = Field(default=None, strict=True, ge=0)


class AddItem(Quantity):
    dish_id: str = Field(min_length=1, max_length=64)
    quantity: int = Field(default=1, strict=True, ge=1, le=1000)
    replace_dish_id: str | None = Field(default=None, min_length=1, max_length=64)


class Checkout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: str = Field(min_length=1, max_length=128)
    confirmed: StrictBool


def _locked_cart(conn, user):
    # The initial write takes SQLite's writer lock. PostgreSQL locks the cart
    # row until commit, so concurrent checkouts cannot consume the same token.
    if conn.dialect.name == "postgresql":
        # Prevent profile updates between the last eligibility check and commit.
        conn.execute(select(users.c.id).where(users.c.id == user).with_for_update())
    insert = sqlite_insert if conn.dialect.name == "sqlite" else pg_insert
    conn.execute(insert(carts).values(user_id=user, quantities={}).on_conflict_do_nothing())
    return conn.execute(
        select(carts).where(carts.c.user_id == user).with_for_update()
    ).mappings().one()


def _save(conn, user, quantities, confirmation=None):
    conn.execute(carts.update().where(carts.c.user_id == user).values(
        quantities=quantities, confirmation=confirmation
    ))


def _summary(catalog, quantities, profile, *, validate=True):
    restaurants, dishes = catalog
    index = {d["id"]: d for d in dishes}
    items, total, eta, approximate, restaurant = [], 0, 0, False, None
    for key, count in quantities.items():
        dish = index.get(key)
        if not dish:
            raise HTTPException(404, "Dish not found")
        if restaurant and restaurant != dish["restaurant_id"]:
            raise HTTPException(409, "Clear the cart before changing restaurants")
        restaurant = dish["restaurant_id"]
        total += count * dish["price"]
        if validate:
            if profile.get("budget") is not None and total > profile["budget"]:
                raise HTTPException(409, "Cart exceeds your budget")
            suggestions = recommend(restaurants, [dish], profile, {"quantity": count})
            if not suggestions:
                raise HTTPException(409, "Check restaurant availability, city, diet and allergens")
            eta = max(eta, suggestions[0]["eta"])
            approximate = suggestions[0]["approximate"]
        items.append(dict(dish_id=key, name=dish["name"], quantity=count,
                          price=dish["price"], allergens=dish["allergens"]))
    return dict(items=items, total=total, restaurant_id=restaurant,
                eta=eta if validate else None, approximate=approximate)


@router.get("/cart")
def view_cart(request: Request, user: User):
    with request.app.state.engine.connect() as conn:
        quantities = conn.scalar(select(carts.c.quantities).where(carts.c.user_id == user)) or {}
        profile = get_profile(conn, user)
    return _inspect_cart(request.app.state.catalog, quantities, profile)


def _inspect_cart(catalog, quantities, profile):
    """Keep blocked items removable after a profile change, with a visible reason."""
    try:
        return {**_summary(catalog, quantities, profile), "blocked_reason": None}
    except HTTPException as error:
        if error.status_code != 409:
            raise
        return {**_summary(catalog, quantities, profile, validate=False),
                "blocked_reason": error.detail}


def _edit(request, user, dish_id=None, quantity=0, *, increment=False,
          replace_dish_id=None, max_price=None):
    with request.app.state.engine.begin() as conn:
        quantities = _locked_cart(conn, user)["quantities"]
        if dish_id is None:
            quantities.clear()
        elif replace_dish_id is not None:
            if replace_dish_id not in quantities:
                raise HTTPException(404, "Dish to replace is not in the cart")
            if dish_id in quantities:
                raise HTTPException(409, "Replacement already in cart. Set its quantity instead")
            del quantities[replace_dish_id]
            quantities[dish_id] = quantity
        elif increment:
            quantities[dish_id] = quantities.get(dish_id, 0) + quantity
            if quantities[dish_id] > 1000:
                raise HTTPException(422, "Maximum 1000 portions per dish")
        elif dish_id not in quantities:
            raise HTTPException(404, "Dish not in cart")
        elif quantity:
            quantities[dish_id] = quantity
        else:
            del quantities[dish_id]
        # Always allow removals, even after a profile change invalidates other items.
        profile = get_profile(conn, user)
        summarize = _summary if quantity else _inspect_cart
        summary = summarize(request.app.state.catalog, quantities, profile)
        if max_price is not None and summary["total"] > max_price:
            raise HTTPException(409, "Cart exceeds the requested budget")
        _save(conn, user, quantities)
        return summary


@router.post("/cart/items")
def add_item(request: Request, user: User, item: AddItem):
    return _edit(request, user, item.dish_id, item.quantity, increment=True,
                 replace_dish_id=item.replace_dish_id, max_price=item.max_price)


@router.patch("/cart/items/{dish_id}")
def edit_item(request: Request, user: User, dish_id: str, item: Quantity):
    return _edit(request, user, dish_id, item.quantity, max_price=item.max_price)


@router.delete("/cart/items/{dish_id}")
def remove_item(request: Request, user: User, dish_id: str):
    return _edit(request, user, dish_id)


@router.delete("/cart")
def clear_cart(request: Request, user: User):
    return _edit(request, user)


def _fingerprint(profile, summary):
    return sha256(json.dumps([profile, summary], sort_keys=True).encode()).hexdigest()


def _issue(conn, user, cart, fingerprint, *, second=False):
    token = token_urlsafe(32)
    expires = time() + 600
    _save(conn, user, cart["quantities"], {
        "digest": sha256(token.encode()).hexdigest(), "fingerprint": fingerprint,
        "expires_at": expires, "second": second,
    })
    return dict(confirmation_id=token, expires_at=expires)


@router.post("/orders/preview")
def preview_order(request: Request, user: User):
    with request.app.state.engine.begin() as conn:
        cart = _locked_cart(conn, user)
        if not cart["quantities"]:
            raise HTTPException(409, "Cart is empty")
        profile = get_profile(conn, user)
        summary = _summary(request.app.state.catalog, cart["quantities"], profile)
        challenge = _issue(conn, user, cart, _fingerprint(profile, summary))
        return {**summary, **challenge, "requires_second_confirmation": summary["total"] > 2000}


@router.post("/orders")
def place_order(request: Request, user: User, checkout: Checkout):
    if not checkout.confirmed:
        raise HTTPException(409, "Explicit confirmation required")
    with request.app.state.engine.begin() as conn:
        cart = _locked_cart(conn, user)
        proof = cart["confirmation"]
        digest = sha256(checkout.confirmation_id.encode()).hexdigest()
        if not proof or proof["expires_at"] <= time() or not compare_digest(proof["digest"], digest):
            raise HTTPException(409, "Invalid or expired confirmation. Preview the cart again")
        profile = get_profile(conn, user)
        summary = _summary(request.app.state.catalog, cart["quantities"], profile)
        fingerprint = _fingerprint(profile, summary)
        if proof["fingerprint"] != fingerprint:
            raise HTTPException(409, "Profile or cart changed. Preview the cart again")
        if summary["total"] > 2000 and not proof["second"]:
            challenge = _issue(conn, user, cart, fingerprint, second=True)
            return {**challenge, "total": summary["total"], "status": "AWAITING_SECOND_CONFIRMATION"}
        snapshot = {**summary, "city": profile["city"], "address": profile.get("address")}
        order_id, created = uuid4().hex, time()
        conn.execute(orders.insert().values(order_id=order_id, user_id=user,
                                          snapshot=snapshot, created_at=created))
        _save(conn, user, {})
        return {**snapshot, "order_id": order_id, "created_at": created, "status": "PLACED"}


def _render(row):
    stage = min(len(STAGES) - 1, max(0, int((time() - row["created_at"]) // 30)))
    return {**row["snapshot"], "order_id": row["order_id"], "created_at": row["created_at"],
            "status": "CANCELLED" if row["cancelled"] else STAGES[stage]}


@router.get("/orders")
def list_orders(request: Request, user: User):
    with request.app.state.engine.connect() as conn:
        stmt = select(orders).where(orders.c.user_id == user).order_by(orders.c.created_at.desc())
        return [_render(row) for row in conn.execute(stmt).mappings()]


def _order(conn, user, order_id):
    stmt = select(orders).where(orders.c.user_id == user, orders.c.order_id == order_id)
    row = conn.execute(stmt).mappings().first()
    if row is None:
        raise HTTPException(404, "Order not found")
    return _render(row)


@router.get("/orders/{order_id}")
def track_order(request: Request, user: User, order_id: str):
    with request.app.state.engine.connect() as conn:
        return _order(conn, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(request: Request, user: User, order_id: str):
    with request.app.state.engine.begin() as conn:
        order = _order(conn, user, order_id)
        if order["status"] not in STAGES[:2]:
            raise HTTPException(409, "Order cannot be cancelled at this stage")
        result = conn.execute(orders.update().where(
            orders.c.user_id == user, orders.c.order_id == order_id,
            orders.c.cancelled.is_(False), orders.c.created_at > time() - 60,
        ).values(cancelled=True))
        if result.rowcount != 1:
            raise HTTPException(409, "Order cannot be cancelled at this stage")
        return {**order, "status": "CANCELLED"}
