from dataclasses import dataclass


@dataclass
class Product:
    id: int
    name: str
    price_cents: int


def all_products(products: list[Product]) -> list[Product]:
    return sorted(products, key=lambda p: p.id)


def paginate(products: list[Product], page: int, per_page: int = 20) -> dict:
    """Return one page of products. Pages start at 1."""
    ordered = all_products(products)
    start = page * per_page
    items = ordered[start : start + per_page]
    return {
        "page": page,
        "per_page": per_page,
        "total": len(ordered),
        "items": items,
    }
