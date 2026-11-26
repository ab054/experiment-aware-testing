"""The product data. The price here is the source of truth: experiments may change how it is
shown, never what it is."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Product:
    sku: str
    title: str
    price: float
    compare_at: float  # the "was" price shown by the strikethrough variant
    sizes: tuple[str, ...]


PRODUCTS = {
    "MC-001": Product("MC-001", "Mongolian Cashmere Crewneck Sweater", 50.00, 90.00, ("XS", "S", "M", "L", "XL")),
    "LN-014": Product("LN-014", "European Linen Shirt", 39.90, 70.00, ("S", "M", "L")),
    "SK-220": Product("SK-220", "Washable Silk Tee", 44.90, 80.00, ("XS", "S", "M", "L")),
    "WL-031": Product("WL-031", "Merino Wool Beanie", 24.90, 45.00, ("One size",)),
}


def recommendations_for(sku: str) -> list[Product]:
    return [p for s, p in PRODUCTS.items() if s != sku][:3]
