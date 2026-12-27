"""Authenticated search and menus, restricted to the delivery profile."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from .auth import current_user, get_profile
from .core.rules import recommend

router = APIRouter(prefix="/api", tags=["catalogue"])


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    cuisine: str | None = Field(None, min_length=1, max_length=80)
    veg: bool | None = Field(None, description="True for veg only, false for nonveg only")
    price: int | None = Field(None, ge=0, description="Maximum total rupees before fees")
    rating: float = Field(0, ge=0, le=5, description="Minimum restaurant rating")
    eta: int | None = Field(None, ge=0, description="Maximum estimated minutes")
    food: str | None = Field(None, min_length=1, max_length=100)
    allergens: list[str] = Field(default_factory=list, description="Extra exclusions")
    spice: int | None = Field(None, ge=1, le=5)
    diet: Literal["veg", "nonveg", "jain", "eggetarian"] | None = None
    quantity: int = Field(1, ge=1)


class Restaurant(BaseModel):
    # Deliberately exclude free-text descriptions from the agent-facing surface.
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool


class Dish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    total: int
    eta: int
    approximate: bool
    reason: str


class Match(Restaurant):
    matching_count: int
    best_dish: Dish


class SearchResults(BaseModel):
    restaurants: list[Match]


class Menu(BaseModel):
    restaurant: Restaurant
    dishes: list[Dish]


def _profile(request: Request, user_id: Annotated[str, Depends(current_user)]) -> dict:
    with request.app.state.engine.connect() as conn:
        return get_profile(conn, user_id)


def _matches(catalog, profile, filters: Filters, restaurant_id=None):
    restaurants, dishes = catalog
    ids = {
        r["id"] for r in restaurants
        if (restaurant_id is None or r["id"] == restaurant_id)
        and (not filters.cuisine or filters.cuisine.casefold() == r["cuisine"].casefold())
        and r["rating"] >= filters.rating
    }
    veg_type = {True: "veg", False: "nonveg", None: None}[filters.veg]
    candidates = (
        d for d in dishes if d["restaurant_id"] in ids
        and (not veg_type or d["veg_type"] == veg_type)
    )
    query = {
        "quantity": filters.quantity, "food": filters.food, "diet": filters.diet,
        "minutes": filters.eta, "budget": filters.price, "spice": filters.spice,
        "allergens": [name.strip() for entry in filters.allergens for name in entry.split(",")],
    }
    # Keep all restaurants for the city centroid, even with a single-menu filter.
    for row in recommend(restaurants, candidates, profile, query, limit=None):
        yield row["restaurant"], Dish(**row["dish"], total=row["total"], eta=row["eta"],
                                      approximate=row["approximate"], reason=row["reason"])


@router.get("/restaurants")
def search_restaurants(request: Request, filters: Annotated[Filters, Query()],
                       profile: Annotated[dict, Depends(_profile)]) -> SearchResults:
    """One entry per open restaurant, ranked by the best eligible dish."""
    matches = {}
    for restaurant, dish in _matches(request.app.state.catalog, profile, filters):
        rid = restaurant["id"]
        if rid not in matches:
            matches[rid] = Match(**restaurant, matching_count=0, best_dish=dish)
        matches[rid].matching_count += 1
    return SearchResults(restaurants=list(matches.values()))


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, request: Request, filters: Annotated[Filters, Query()],
             profile: Annotated[dict, Depends(_profile)]) -> Menu:
    """All eligible dishes for this restaurant in recommendation order."""
    catalog = request.app.state.catalog
    restaurant = next((r for r in catalog[0] if r["id"] == restaurant_id), None)
    if restaurant is None:
        raise HTTPException(404, "Restaurant not found")
    dishes = [dish for _, dish in _matches(catalog, profile, filters, restaurant_id)]
    return Menu(restaurant=Restaurant(**restaurant), dishes=dishes)
