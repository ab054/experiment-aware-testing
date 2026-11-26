"""The API under the page. Experiments change presentation; price, sizes and the cart must not move."""
import pytest
from fastapi.testclient import TestClient

from app.catalog import PRODUCTS
from app.main import create_app
from tools.variant_matrix import tier, to_override

pytestmark = pytest.mark.api


@pytest.fixture
def client():
    return TestClient(create_app())  # a fresh app per test: carts start empty


def test_product_api_returns_the_catalog_price(client):
    assert client.get("/api/product/MC-001").json()["price"] == PRODUCTS["MC-001"].price


@pytest.mark.parametrize("combo", tier("pr"), ids=lambda c: to_override(c))
def test_cart_charges_the_catalog_price_in_every_variant(client, combo):
    client.cookies.set("uid", "u1")
    client.cookies.set("xp_override", to_override(combo))

    cart = client.post("/api/cart", json={"sku": "MC-001", "size": "M"}).json()

    assert cart["lines"] == [{"sku": "MC-001", "size": "M", "unit_price": 50.0}]


def test_unavailable_size_is_rejected(client):
    client.cookies.set("uid", "u1")
    response = client.post("/api/cart", json={"sku": "WL-031", "size": "M"})
    assert response.status_code == 400 and "One size" in response.text


def test_carts_are_per_user(client):
    client.cookies.set("uid", "a")
    client.post("/api/cart", json={"sku": "MC-001", "size": "M"})
    client.cookies.set("uid", "b")
    assert client.get("/api/cart").json()["count"] == 0


def test_assignment_is_stable_for_a_user_and_exposed_in_three_places(client):
    client.cookies.set("uid", "returning-user")
    api = client.get("/api/assignments").json()["experiments"]
    page = client.get("/product/MC-001")

    assert client.get("/api/assignments").json()["experiments"] == api
    assert page.headers["X-Experiments"] == ",".join(f"{k}:{v}" for k, v in sorted(api.items()))
    assert "data-experiments=" in page.text


def test_a_new_visitor_gets_a_user_id(client):
    response = client.get("/product/MC-001")
    assert response.cookies.get("uid")


def test_invalid_override_is_rejected_loudly(client):
    assert client.get("/product/MC-001", params={"xp": "cta_position:middle"}).status_code == 400


def test_unknown_product_is_404(client):
    assert client.get("/product/NOPE").status_code == 404
