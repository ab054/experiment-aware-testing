"""A minimal product detail page (PDP) with several experiments running at once.

    uvicorn app.main:app --reload        then open http://localhost:8000/product/MC-001

Overrides for QA and tests: cookie `xp_override=cta_position:top,price_display:installments`
(or the same in the `?xp=` query). Unknown experiments or variants are rejected with 400.

The page publishes what it served in three places, so tests never guess:
  * `<body data-experiments='{...}'>`   (DOM signal)
  * `GET /api/assignments`              (API signal)
  * response header `X-Experiments`     (network signal)

PDP_SEEDED_BUG=installments_hides_price plants a realistic experiment bug for the demo of
failure attribution: the installments variant forgets to render the main price.
"""
from __future__ import annotations

import json
import os
import uuid
from collections import defaultdict

from fastapi import Cookie, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from jinja2 import Environment, PackageLoader, select_autoescape
from pydantic import BaseModel

from app import experiments
from app.catalog import PRODUCTS, recommendations_for

templates = Environment(loader=PackageLoader("app", "templates"), autoescape=select_autoescape())
UID_COOKIE = "uid"
OVERRIDE_COOKIE = "xp_override"


class CartLine(BaseModel):
    sku: str
    size: str


def create_app() -> FastAPI:
    config = experiments.load()
    seeded_bug = os.environ.get("PDP_SEEDED_BUG", "")
    carts: dict[str, list[dict]] = defaultdict(list)  # per user id; in-memory is enough for a demo
    app = FastAPI(title="PDP with experiments")

    def resolve(request: Request, uid: str | None, override_cookie: str | None) -> tuple[str, dict[str, str]]:
        uid = uid or str(uuid.uuid4())
        try:
            overrides = experiments.parse_overrides(request.query_params.get("xp") or override_cookie, config)
        except experiments.OverrideError as exc:
            raise HTTPException(400, str(exc)) from exc
        return uid, experiments.assign(uid, config, overrides)

    def stamp(response: Response, uid: str, assignment: dict[str, str]) -> None:
        response.set_cookie(UID_COOKIE, uid, httponly=True, samesite="lax")
        response.headers["X-Experiments"] = ",".join(f"{k}:{v}" for k, v in sorted(assignment.items()))

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/product/{sku}", response_class=HTMLResponse)
    def product_page(sku: str, request: Request, uid: str | None = Cookie(None),
                     xp_override: str | None = Cookie(None)) -> HTMLResponse:
        product = PRODUCTS.get(sku) or _not_found(sku)
        uid, assignment = resolve(request, uid, xp_override)
        html = templates.get_template("pdp.html").render(
            product=product,
            xp=assignment,
            xp_json=json.dumps(assignment, sort_keys=True),
            recommendations=recommendations_for(sku),
            installment=round(product.price / 4, 2),
            seeded_bug=seeded_bug,
        )
        response = HTMLResponse(html)
        stamp(response, uid, assignment)
        return response

    @app.get("/api/assignments")
    def assignments(request: Request, response: Response, uid: str | None = Cookie(None),
                    xp_override: str | None = Cookie(None)) -> dict:
        uid, assignment = resolve(request, uid, xp_override)
        stamp(response, uid, assignment)
        return {"user_id": uid, "experiments": assignment}

    @app.get("/api/product/{sku}")
    def product_api(sku: str) -> dict:
        """Price and sizes. Not experiment-dependent: variants change presentation only."""
        p = PRODUCTS.get(sku) or _not_found(sku)
        return {"sku": p.sku, "title": p.title, "price": p.price, "compare_at": p.compare_at, "sizes": list(p.sizes)}

    @app.post("/api/cart")
    def add_to_cart(line: CartLine, uid: str | None = Cookie(None)) -> dict:
        if not uid:
            raise HTTPException(400, "no user")
        p = PRODUCTS.get(line.sku) or _not_found(line.sku)
        if line.size not in p.sizes:
            raise HTTPException(400, f"size {line.size!r} not available; sizes: {list(p.sizes)}")
        carts[uid].append({"sku": p.sku, "size": line.size, "unit_price": p.price})
        return {"count": len(carts[uid]), "lines": carts[uid]}

    @app.get("/api/cart")
    def get_cart(uid: str | None = Cookie(None)) -> dict:
        lines = carts.get(uid or "", [])
        return {"count": len(lines), "lines": lines}

    return app


def _not_found(sku: str):
    raise HTTPException(404, f"unknown product {sku}")


app = create_app()
