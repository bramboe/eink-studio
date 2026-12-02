"""Exercise the shipped JavaScript modules against an isolated running app."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

import pytest
from playwright.sync_api import expect


@pytest.fixture
def app_url(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(os.environ, PICPAK_DATA_DIR=str(tmp_path))
    env["PYTHONPATH"] = os.pathsep.join(
        [str(Path("picpak_builder/app").resolve()), env.get("PYTHONPATH", "")]
    )
    process = subprocess.Popen([sys.executable, "-m", "picpak", "--port", str(port)], env=env)
    try:
        for _ in range(100):
            try:
                with urlopen(url + "/api/health", timeout=1):
                    break
            except OSError:
                if process.poll() is not None:
                    pytest.fail("App exited during startup")
                time.sleep(0.1)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_phone_editor(page, app_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(app_url)
    tiles = page.locator("#create-tiles")
    tiles.get_by_role("button", name="Text", exact=False).click()
    assert len(tiles.evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ')")) == 2
    name = '<img data-smoke="inert" onerror="void 0">'
    page.locator("#item-name").fill(name)
    page.locator("#editor button[type=submit]").click()
    expect(page.locator("#library-items")).to_contain_text(name)
    assert page.locator("img[data-smoke]").count() == 0
    tiles.get_by_role("button", name="Drawing", exact=False).click()
    page.locator("#item-name").fill("Browser sketch")
    page.locator("#draw-canvas").click(position={"x": 20, "y": 20})
    page.locator("#editor button[type=submit]").click()
    expect(page.locator("#library-items")).to_contain_text("Browser sketch")
    assert not errors


def test_desktop_screen(page, app_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(app_url)
    page.locator(".add-screen").click()
    page.get_by_text("Simulated screen", exact=True).click()
    page.locator("#screen-next").click()
    page.locator("#screen-next").click()
    page.locator("#screen-name").fill("Browser screen")
    page.locator("#screen-next").click()
    page.locator("#screen-next").click()
    card = page.locator("[data-screen-id]").filter(has_text="Browser screen").first
    card.hover()
    card.locator(".manage-btn").click()
    expect(page.locator("#manage-dialog")).to_be_visible()
    page.locator("#manage-dialog [data-dismiss]").first.click()
    page.locator("#theme-toggle").click()
    card.hover()
    card.locator(".demo-btn:not(.manage-btn)").click()
    expect(card.locator(".demo-btn.on")).to_be_visible()
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/desktop-dark.png")
    assert not errors
