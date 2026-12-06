"""Exercise the shipped JavaScript modules against an isolated running app."""

import os
import re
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
    env = dict(os.environ, EINK_STUDIO_DATA_DIR=str(tmp_path))
    env["PYTHONPATH"] = os.pathsep.join([str(Path("eink_studio/app").resolve()), env.get("PYTHONPATH", "")])
    process = subprocess.Popen([sys.executable, "-m", "eink_studio", "--port", str(port)], env=env)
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
    expect(page.locator("#greeting")).to_be_visible()
    page.locator(".tabbar [data-page=home]").click()
    page.locator("#screen-list .device").first.click()
    panel = page.locator("#on-screen")
    expect(panel).to_contain_text("On this screen")
    screen_box = page.locator("#screen-list").bounding_box()
    panel_box = panel.bounding_box()
    assert screen_box["y"] + screen_box["height"] <= panel_box["y"]
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.locator(".tabbar .tab-add").click()
    page.locator("#add-sheet").get_by_role("button", name="Make something").click()
    tiles = page.locator("#create-tiles")
    tiles.get_by_role("button", name="Text", exact=False).click()
    assert len(tiles.evaluate("el => getComputedStyle(el).gridTemplateColumns.split(' ')")) == 2
    name = '<img data-smoke="inert" onerror="void 0">'
    page.locator("#item-name").fill(name)
    page.locator("#editor button[type=submit]").click()
    place = page.locator("#place-dialog")
    expect(place).to_be_visible()
    place.get_by_role("button", name="Keep in library").click()
    expect(page.locator("#library-items")).to_contain_text(name)
    assert page.locator("img[data-smoke]").count() == 0
    tiles.get_by_role("button", name="Drawing", exact=False).click()
    page.locator("#item-name").fill("Browser sketch")
    page.locator("#draw-canvas").click(position={"x": 20, "y": 20})
    page.locator("#editor button[type=submit]").click()
    place.get_by_role("radio", name="For a while").click()
    place.get_by_role("button", name="Show it", exact=True).click()
    expect(place.locator("#place-done")).to_contain_text("is on its way")
    place.get_by_role("button", name="Done").click()
    expect(place).to_be_hidden()
    page.locator(".tabbar [data-page=library]").click()
    expect(page.locator("#library-items")).to_contain_text("Browser sketch")
    assert not errors


def test_desktop_screen(page, app_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(app_url)
    page.locator(".side-nav [data-page=home]").click()
    page.locator(".add-screen").click()
    page.get_by_role("button", name="Add simulated PicPak 4.2″").click()
    page.locator("#screen-name").fill("Browser screen")
    page.get_by_role("button", name="Finish").click()
    card = page.locator("[data-screen-id]").filter(has_text="Browser screen").first
    expect(card.get_by_role("button")).to_have_count(1)
    panel = page.locator("#on-screen")
    expect(panel.get_by_role("heading", name="Browser screen")).to_be_visible()
    panel.get_by_role("button", name="Screen settings").click()
    expect(page.locator("#manage-dialog")).to_be_visible()
    expect(page.locator("#manage-dialog [name=content]")).to_have_count(0)
    page.locator("#manage-dialog [data-dismiss]").first.click()
    panel.get_by_role("button", name="Change content").click()
    picker = page.get_by_role("dialog").filter(has=page.get_by_role("heading", name="Change content"))
    picker.locator(".choice-card:not(.choice-new)").first.click()
    picker.get_by_role("button", name="Use", exact=True).click()
    page.locator("#toast").get_by_role("button", name="Undo").click()
    expect(page.locator("#toast")).to_have_text("Change undone.")
    page.locator("#settings-toggle").click()
    page.locator("[data-theme-choice=dark]").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(page.locator("#default-form button[type=submit]")).to_be_enabled()
    page.get_by_role("button", name="Close settings").click()
    panel.get_by_role("button", name="Preview playlist").click()
    expect(panel.get_by_role("button", name="Stop preview")).to_be_visible()
    Path("test-results").mkdir(exist_ok=True)
    page.screenshot(path="test-results/desktop-dark.png")
    assert not errors


def test_screen_page(page, app_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.locator("#dash-screens .mini").first.click()
    detail = page.locator("#screen-detail")
    expect(detail.locator("h1")).to_be_visible()
    expect(detail.locator(".sdp-facts3")).to_contain_text("Showing")
    detail.get_by_role("tab", name="Button").click()
    form = detail.locator(".sdp-form")
    expect(form.locator(".btn.pri")).to_be_disabled()
    form.locator("select[name=long]").select_option("next_item", force=True)
    form.locator(".btn.pri").click()
    expect(form.locator(".btn.pri")).to_be_disabled()
    detail.locator("[data-crumb]").click()
    expect(page.locator("#on-screen")).to_contain_text("On this screen")
    assert not errors, errors


def test_large_screen(page, app_url):
    """A simulated 13.3″ Spectra 6 screen: six colours, Wi-Fi, no button tab."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.locator("#dash-screens .mini-add").click()
    page.locator("#add-simulated-large").click()
    expect(page.locator("#screen-colors-field")).to_be_hidden()
    page.locator("#screen-next").click()
    expect(page.locator("#screen-dialog")).not_to_be_visible()
    page.locator("#dash-screens .mini", has_text="XIAO 1").click()
    detail = page.locator("#screen-detail")
    expect(detail.locator(".sdp-name")).to_contain_text("6 colours")
    expect(detail.locator(".sdp-meta")).to_contain_text("Wi-Fi")
    expect(detail.get_by_role("tab", name="Button")).to_have_count(0)
    detail.get_by_role("tab", name="Display").click()
    expect(detail.locator(".sdp-inks span")).to_have_count(6)
    assert not errors, errors


def test_portrait_screen(page, app_url):
    """A screen that hangs in portrait is drawn 3:4, and can be turned back in its Display tab."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.locator("#dash-screens .mini-add").click()
    page.locator("#add-simulated").click()
    page.locator("#screen-orientation label", has_text="Portrait").click()
    expect(page.locator("#first-preview")).to_have_class(re.compile(r"\bportrait\b"))
    page.locator("#screen-next").click()
    expect(page.locator("#screen-dialog")).not_to_be_visible()
    mini = page.locator("#dash-screens .mini", has_text="PicPak 1")
    expect(mini.locator(".mini-panel.portrait")).to_have_count(1)
    mini.click()
    detail = page.locator("#screen-detail")
    expect(detail.locator(".sdp-panel.portrait")).to_have_count(1)
    # The content list shows the item the way this portrait screen does.
    detail.get_by_role("tab", name="Content").click()
    expect(detail.locator(".sdp-items img").first).to_have_attribute("src", re.compile(r"shape=portrait"))
    # Its content picker offers upright tiles.
    detail.get_by_role("button", name="Change content").click()
    expect(page.locator(".picker-grid.portrait")).to_have_count(1)
    page.keyboard.press("Escape")
    detail.get_by_role("tab", name="Display").click()
    detail.locator(".sdp-orient label", has_text="Landscape").click()
    detail.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("#toast")).to_contain_text("Saved")
    detail.get_by_role("tab", name="Overview").click()
    expect(detail.locator(".sdp-panel")).to_have_count(1)
    expect(detail.locator(".sdp-panel.portrait")).to_have_count(0)
    assert not errors, errors


def test_screen_activity(page, app_url):
    """The Activity tab lists what happened on a screen, newest first."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.locator("#dash-screens .mini").first.click()
    detail = page.locator("#screen-detail")
    detail.get_by_role("tab", name="Display").click()
    detail.locator(".sdp-orient label", has_text="Portrait").click()
    detail.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("#toast")).to_contain_text("Saved")
    detail.get_by_role("tab", name="Activity").click()
    rows = detail.locator(".act-row")
    expect(rows.first).to_contain_text("Showed")
    expect(rows.first).to_contain_text("Drawn again for portrait")
    expect(rows.nth(1)).to_contain_text("Turned to portrait")
    expect(detail.locator(".act-day").first).to_have_text("Today")
    assert not errors, errors


def test_portrait_drawing(page, app_url):
    """A drawing can be made on a portrait sheet, and opens again in that shape."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.evaluate(
        "async () => { const { state } = await import('/ui/state.js');"
        " while (!state.templates?.length) await new Promise(r => setTimeout(r, 50));"
        " await (await import('/ui/editor.js')).openItemEditor(null, 'drawing'); }"
    )
    canvas = page.locator("#draw-canvas")
    expect(canvas).to_be_visible()
    # Only four-colour screens so far: no blue or green to draw with.
    expect(page.get_by_role("radio", name="Blue")).to_have_count(0)
    page.get_by_role("radio", name="Portrait sheet").click()
    expect(canvas).to_have_attribute("height", "1200")
    box = canvas.bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + 20)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] - 20, box["y"] + box["height"] - 20, steps=8)
    page.mouse.up()
    page.locator("#item-form button[type=submit]").click()
    expect(page.locator("#editor")).not_to_be_visible()
    shape = page.evaluate(
        "async () => (await (await fetch('/api/designs')).json()).find(d => d.template === 'drawing').config.shape"
    )
    assert shape == "portrait"
    page.evaluate(
        "async () => { const d = (await (await fetch('/api/designs')).json()).find(i => i.template === 'drawing');"
        " await (await import('/ui/editor.js')).openItemEditor(d, 'drawing'); }"
    )
    expect(canvas).to_have_attribute("width", "900")
    expect(page.get_by_role("radio", name="Portrait sheet")).to_have_attribute("aria-checked", "true")
    assert not errors, errors


def test_six_colour_drawing_palette(page, app_url):
    """With a six-colour screen, the drawing palette offers blue and green."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.locator("#dash-screens .mini-add").click()
    page.locator("#add-simulated-large").click()
    page.locator("#screen-next").click()
    expect(page.locator("#screen-dialog")).not_to_be_visible()
    page.evaluate(
        "async () => { const { state } = await import('/ui/state.js');"
        " while (!state.templates?.length) await new Promise(r => setTimeout(r, 50));"
        " await (await import('/ui/editor.js')).openItemEditor(null, 'drawing'); }"
    )
    blue = page.get_by_role("radio", name="Blue")
    expect(blue).to_be_visible()
    expect(page.get_by_role("radio", name="Green")).to_be_visible()
    blue.click()
    expect(blue).to_have_attribute("aria-checked", "true")
    assert not errors, errors


def test_photo_framing(page, app_url):
    """A photo is dragged and zoomed per orientation in the editor; the framing is saved for that shape."""
    import io

    from PIL import Image

    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    buffer = io.BytesIO()
    Image.new("RGB", (1200, 800), (200, 40, 40)).save(buffer, format="JPEG")
    r = page.request.post(
        app_url + "/api/designs",
        multipart={
            "name": "Framed",
            "file": {"name": "p.jpg", "mimeType": "image/jpeg", "buffer": buffer.getvalue()},
        },
    )
    assert r.status == 201, r.text()
    item = r.json()
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.evaluate(
        """async id => {
          const s = await import('/ui/state.js');
          for (let i = 0; i < 50 && !s.state.designs.some(d => d.id === id); i++) await new Promise(r => setTimeout(r, 100));
          const d = s.state.designs.find(d => d.id === id) || (await (await fetch('/api/designs')).json()).find(d => d.id === id);
          await (await import('/ui/editor.js')).openItemEditor(d);
        }""",
        item["id"],
    )
    preview = page.locator("#item-preview")
    expect(page.locator("#photo-zoom")).to_be_visible()
    page.locator("#preview-shape [data-shape=portrait]").click()
    expect(page.locator("#item-form .panel.portrait.framing")).to_have_count(1)
    page.locator("#photo-zoom").fill("200")
    box = preview.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 60, box["y"] + box["height"] / 2, steps=5)
    page.mouse.up()
    page.wait_for_function(
        """async id => (await (await fetch('/api/designs')).json()).find(d => d.id === id).crop?.portrait?.zoom === 2""",
        arg=item["id"],
    )
    # A passe-partout: on, the mat shows on the preview, smaller for portrait screens.
    page.locator(".mat-row #mat-on").check()
    expect(page.locator(".panel .mat-window")).to_be_visible()
    page.locator("#mat-size").fill("60")
    page.wait_for_function(
        """async id => (await (await fetch('/api/designs')).json()).find(d => d.id === id).mat?.size?.portrait === 0.6""",
        arg=item["id"],
    )
    page.locator("#mat-ratio").select_option("1:1")
    page.locator("#mat-colour [data-colour=black]").click()
    page.wait_for_function(
        """async id => { const m = (await (await fetch('/api/designs')).json()).find(d => d.id === id).mat;
          return m?.ratio?.portrait === '1:1' && m.colour === 'black' && m.size?.portrait === 0.6; }""",
        arg=item["id"],
    )
    page.locator(".mat-row #mat-on").uncheck()
    expect(page.locator(".panel .mat-window")).to_be_hidden()
    page.locator("#photo-centre").click()
    page.wait_for_function(
        """async id => !(await (await fetch('/api/designs')).json()).find(d => d.id === id).crop?.portrait""",
        arg=item["id"],
    )
    assert not errors, errors
