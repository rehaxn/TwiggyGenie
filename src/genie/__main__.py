"""Interactive, local-only Twiggy Genie."""

import re
import sys
from pathlib import Path

import typer
from rich.console import Console

from .core.rules import recommend
from .parser import DIETS, number, parse, update_profile
from .storage import Store

app = typer.Typer(add_completion=False)


def display(console, rows, quantity):
    if not rows:
        console.print("No eligible matches. Try another dish or cuisine.")
        return
    for index, row in enumerate(rows, 1):
        dish = row["dish"]
        restaurant = row["restaurant"]
        allergens = dish.get("allergens")
        listed = "unknown" if allergens is None else ", ".join(allergens) or "none listed"
        console.print(
            f"{index}. {dish['name']} at {restaurant['name']}  |  "
            f"{quantity} × ₹{dish['price']} = ₹{row['total']}  |  "
            f"{dish['rating']}/5  |  ~{row['eta']} min", style="bold")
        console.print(f"   Why: {row['reason']} · Allergens: {listed}")
    if rows[0]["approximate"]:
        console.print("ETA uses an approximate city location.")
    console.print("Fees excluded. Allergen lists may be incomplete. Verify with the restaurant.")


def session(store, console):
    restaurants, dishes = store.catalog()
    cities = {r["city"].casefold(): r["city"] for r in restaurants}
    profile = store.profile()
    rows, query, selected = [], {}, None
    console.print("Twiggy Genie · Local recommendations · Type help or exit", style="bold cyan")
    while True:
        try:
            line = console.input("genie> ").strip().casefold()
            if line in {"exit", "quit"}:
                return
            if not line:
                continue
            if line == "help":
                console.print(
                    "Try chicken under 200 or spicy veg in 30 minutes, no peanuts.\n"
                    "Use select 1 then make it two to check a quantity.\n"
                    "profile · profile city CITY · profile location LAT LNG\n"
                    "profile diet " + "|".join(DIETS) + "\n"
                    "profile allergens peanut,soy|none · profile budget 300|none\n"
                    "Cities: " + ", ".join(sorted(cities.values())))
                continue
            if line == "profile" or line.startswith("profile "):
                if line != "profile":
                    profile = update_profile(profile, line[8:].strip(), cities)
                    store.save_profile(profile)
                    rows, query, selected = [], {}, None
                console.print(profile or "No saved profile.")
                continue
            if line.startswith("select "):
                index = line[7:].strip()
                if not index.isdigit() or not 1 <= int(index) <= len(rows):
                    raise ValueError("Which result number should I select?")
                selected = rows[int(index)-1]["dish"]
                console.print(f"Selected {selected['name']} ({selected['id']}). No order placed.")
                continue
            edit = re.fullmatch(r"make it (one|two|three|four|five|\d+)[.!]?", line)
            if edit:
                if not selected:
                    raise ValueError("Which dish? Use select NUMBER after a search.")
                query.update(quantity=number(edit[1]), dish_id=selected["id"])
            else:
                rows, selected = [], None
                query = parse(line, cities)
                if "city" not in profile and "city" not in query:
                    city = console.input("Which city? " + ", ".join(sorted(cities.values())) + " > ")
                    if city.casefold().strip() in {"exit", "quit"}:
                        return
                    query["city"] = city.strip()
                if "city" in query:
                    profile = update_profile(profile, "city " + query["city"], cities)
                    store.save_profile(profile)
                if "chicken" in query.get("food", "") and (
                    {profile.get("diet"), query.get("diet")} & {"veg", "jain", "eggetarian"}
                ):
                    console.print("Chicken conflicts with your diet. Here are compatible alternatives.")
                    query.pop("food")
            rows = recommend(restaurants, dishes, profile, query)
            if not rows and not edit and query.get("food"):
                console.print("No match for that food with these restrictions. Other options:")
                query.pop("food")
                rows = recommend(restaurants, dishes, profile, query)
            quantity = query.get("quantity", 1)
            if edit and not rows:
                console.print(f"{quantity} × ₹{selected['price']} = ₹{quantity * selected['price']} "
                              "does not fit the current constraints. Fees excluded.")
            display(console, rows, quantity)
        except (EOFError, KeyboardInterrupt):
            return
        except ValueError as error:
            console.print(str(error), style="yellow")


@app.command()
def main(db: Path = typer.Option(Path("genie.db")), data_dir: Path = typer.Option(Path("data"))):
    """Start a local recommendation session."""
    if hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    console = Console(markup=False, highlight=False, emoji=False)
    store = Store(db)
    try:
        store.seed(data_dir)
        session(store, console)
    except (ValueError, OSError) as error:
        console.print(f"Cannot load the catalogue: {error}", style="red")
        raise typer.Exit(1) from error
    finally:
        store.close()


if __name__ == "__main__":
    app()
