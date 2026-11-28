"""Browser fixtures for the UI tests.

Each test that takes `variants` is generated once per combination of the selected matrix tier
(`--matrix pr|main|nightly`), narrowed by its marker: `experiment(key, variant)` keeps the
combinations with that variant on, `out_of_bucket` keeps only all-control. The `pdp` fixture opens the product page in that combination,
proves it was served, and records it. On failure, screenshot, DOM, variants and a Playwright
trace are saved to artifacts/ui/<test>/.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Error as PlaywrightError, sync_playwright

from tests.framework.experiment_context import ExperimentContext
from tests.framework.product_page import ProductPage
from tests.framework.server import AppServer
from tools.artifacts import folder_for
from app.experiments import load
from tools.variant_matrix import combo_id, for_test, tier

SKU = "MC-001"


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "variants" not in metafunc.fixturenames:
        return
    combos = tier(metafunc.config.getoption("--matrix"), seed=metafunc.config.getoption("--matrix-seed"))
    marker = metafunc.definition.get_closest_marker("experiment")
    try:
        combos = for_test(combos, load(), experiment=tuple(marker.args) if marker else None,
                          out_of_bucket=metafunc.definition.get_closest_marker("out_of_bucket") is not None)
    except KeyError as exc:
        raise pytest.UsageError(f"{metafunc.definition.nodeid}: {exc}") from exc
    metafunc.parametrize("variants", combos, ids=[combo_id(c) for c in combos])


@pytest.fixture(scope="session")
def app_server():
    server = AppServer().start()
    yield server
    server.stop()


@pytest.fixture(scope="session")
def browser(pytestconfig: pytest.Config) -> Browser:
    # Shared and read-only: each test gets its own context (cookies, storage), so nothing leaks.
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(headless=not pytestconfig.getoption("--headed"),
                                  slow_mo=pytestconfig.getoption("--slowmo"))
        except PlaywrightError as exc:
            if os.environ.get("UI_REQUIRED") == "1":
                raise
            pytest.skip(f"no Chromium for Playwright ({exc.message.splitlines()[0]}); run `playwright install chromium`")
        yield b
        b.close()


@pytest.fixture
def experiment(request: pytest.FixtureRequest, variants: dict[str, str]) -> ExperimentContext:
    ctx = ExperimentContext.for_test(variants, request.node.nodeid)
    ctx.record(request.node)
    return ctx


@pytest.fixture
def page(browser: Browser, app_server: AppServer, experiment: ExperimentContext, request: pytest.FixtureRequest):
    context = browser.new_context(viewport={"width": 1280, "height": 800})
    context.add_cookies(experiment.cookies(app_server.base_url))
    context.set_default_timeout(5_000)
    # A Playwright trace for every test; kept only when the test fails. Open it with
    # `playwright show-trace trace.zip`: every action with DOM snapshot, network and console.
    context.tracing.start(screenshots=True, snapshots=True, sources=True)
    page = context.new_page()
    yield page
    if _failed(request.node):
        folder = _save_artifacts(request.node, page, experiment)
        context.tracing.stop(path=str(folder / "trace.zip"))
    else:
        context.tracing.stop()
    context.close()


@pytest.fixture
def pdp(page, app_server: AppServer, experiment: ExperimentContext) -> ProductPage:
    product_page = ProductPage(page, app_server.base_url).open(SKU)
    experiment.verify_served(product_page.served_experiments())
    return product_page


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call):
    report = yield
    setattr(item, f"rep_{report.when}", report)
    return report


def _failed(node: pytest.Item) -> bool:
    return any(getattr(node, f"rep_{when}", None) is not None and getattr(node, f"rep_{when}").failed
               for when in ("setup", "call"))


def _save_artifacts(node: pytest.Item, page, experiment: ExperimentContext) -> Path:
    folder = folder_for(node.nodeid)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "variants.json").write_text(json.dumps(experiment.combo, indent=2, sort_keys=True))
    try:
        page.screenshot(path=str(folder / "screenshot.png"), full_page=True)
        (folder / "page.html").write_text(page.content())
    except PlaywrightError as exc:  # the page may be gone; keep what we have
        (folder / "capture.error.txt").write_text(str(exc))
    try:
        import allure
        allure.attach.file(str(folder / "screenshot.png"), "screenshot", allure.attachment_type.PNG)
    except Exception:
        pass
    return folder
