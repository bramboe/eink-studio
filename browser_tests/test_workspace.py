"""Exercise the shipped JavaScript modules against an isolated running app."""

import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote
from urllib.request import Request, urlopen

import pytest
from playwright.sync_api import expect


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def running(tmp_path, *options):
    """The app as its own process, until the test is done. Gives its address."""
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    notes = tmp_path / "share" / "notes"
    notes.mkdir(parents=True)
    (notes / "Chores.md").write_text("---\neink: list\ntitle: Chores\n---\n- [ ] Water the plants\n")
    (notes / "House.md").write_text("---\neink: note\ntitle: House rules\n---\nBe kind.\n")
    env = dict(os.environ, EINK_STUDIO_DATA_DIR=str(tmp_path), EINK_STUDIO_VAULTS=str(tmp_path / "share"))
    env["PYTHONPATH"] = os.pathsep.join([str(Path("eink_studio/app").resolve()), env.get("PYTHONPATH", "")])
    command = [sys.executable, "-m", "eink_studio", "--port", str(port), *options]
    process = subprocess.Popen(command, env=env)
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


@pytest.fixture
def app_url(tmp_path):
    with running(tmp_path) as url:
        yield url


def wait_saved(page, app_url, item_id, check):
    """Wait until the app has stored the item the way `check` wants it. (An async function in
    `wait_for_function` counts as true at once, so it cannot wait for this.)"""
    for _ in range(100):
        item = page.request.get(f"{app_url}/api/designs/{item_id}").json()
        if check(item):
            return
        page.wait_for_timeout(50)
    pytest.fail(f"Not saved: crop {item.get('crop')}, mat {item.get('mat')}")


def framed_photo(page):
    """Where the photo to frame is, once it has loaded and the editor has stopped sliding in. Ask again after
    using a field: that can scroll the photo away."""
    page.wait_for_function(
        """() => document.querySelector('#item-preview').style.position === 'absolute'
          && !document.querySelector('#editor').getAnimations({ subtree: true }).length"""
    )
    panel = page.locator("#editor .panel.framing")
    panel.scroll_into_view_if_needed()
    return panel.bounding_box()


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
    # The sheet already offered photos and the camera.
    expect(page.locator("#drop")).to_be_hidden()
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
    expect(page.locator("#flow-step")).to_have_text("Step 1 of 2 · Name and place")
    page.locator("#screen-name").fill("Browser screen")
    page.locator("#screen-next").click()
    expect(page.locator("#flow-step")).to_have_text("Step 2 of 2 · First content")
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


@pytest.mark.parametrize("scheme", ("light", "dark"))
def test_the_screen_panel_fits_its_card(page, app_url, scheme):
    """Nothing in "On this screen" is cut off, also in a window that leaves it little room beside the list."""
    text = {"template_id": "text", "values": "{}"}
    items = [
        page.request.post(f"{app_url}/api/designs/template", form={"name": f"Item {n}", **text}).json()["id"]
        for n in range(9)
    ]
    first = page.request.get(f"{app_url}/api/devices").json()[0]["id"]
    playlist = {"name": "Morning in the kitchen", "design_ids": items, "target_device_ids": [first]}
    assert page.request.post(f"{app_url}/api/playlists", data=playlist).ok
    page.emulate_media(color_scheme=scheme, reduced_motion="reduce")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(app_url)
    page.locator("[data-page=home]:visible").click()
    screens, panel = page.locator("#screen-list .device"), page.locator("#on-screen")

    def check(state):
        for width in (320, 375, 601, 880, 881, 904, 1024, 1148, 1200, 1240, 1440):
            page.set_viewport_size({"width": width, "height": 900})
            # The card hides what does not fit, so ask what sticks out of it and of the parts in it.
            cut = panel.evaluate(
                """panel => {
                  const card = panel.getBoundingClientRect();
                  return [panel, ...panel.querySelectorAll('*')].filter(part => {
                    const box = part.getBoundingClientRect(), style = getComputedStyle(part);
                    if (!box.width || style.position === 'absolute') return false;  // only for a screen reader
                    return box.left < card.left - 1 || box.right > card.right + 1
                      || (style.display !== 'inline' && part.scrollWidth > part.clientWidth + 1);
                  }).map(part => part.getAttribute('class') || part.tagName);
                }"""
            )
            assert not cut, f"{state} at {width} px: {cut}"
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width

    screens.first.click()
    expect(panel.locator(".order-dot")).to_have_count(len(items))
    check("one screen")
    # Beside the picture where there is room for the facts, below it where there is not.
    picture, facts = panel.locator(".sp-image"), panel.locator(".sp-facts")
    for width, beside in ((1240, True), (1024, False)):
        page.set_viewport_size({"width": width, "height": 900})
        one, other = picture.bounding_box(), facts.bounding_box()
        assert (other["x"] >= one["x"] + one["width"]) is beside, width
        assert (other["y"] >= one["y"] + one["height"]) is not beside, width
    page.set_viewport_size({"width": 1440, "height": 900})
    screens.nth(1).click(modifiers=["Shift"])
    expect(panel).to_contain_text("2 screens")
    check("two screens")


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
    page.locator("#screen-next").click()
    expect(page.locator("#first-preview")).to_be_visible()
    page.locator("#screen-back").click()  # what was filled in stays
    expect(page.locator("#screen-orientation input[value=portrait]")).to_be_checked()
    expect(page.locator("#first-preview")).to_have_class(re.compile(r"\bportrait\b"))
    page.locator("#screen-next").click()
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

    def framing(saved):
        return (saved.get("crop") or {}).get("portrait", {})

    def mat(saved):
        return saved.get("mat") or {}

    expect(page.locator("#photo-zoom")).to_be_visible()
    page.locator("#preview-shape [data-shape=portrait]").click()
    expect(page.locator("#item-form .panel.portrait.framing")).to_have_count(1)
    framed_photo(page)
    page.locator("#photo-zoom").fill("200")
    box = framed_photo(page)
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 60, box["y"] + box["height"] / 2, steps=5)
    page.mouse.up()
    wait_saved(page, app_url, item["id"], lambda d: framing(d).get("zoom") == 2 and framing(d)["cx"] < 0.5)
    # A passe-partout: on, the mat shows on the preview, smaller for portrait screens.
    page.locator(".mat-row #mat-on").check()
    expect(page.locator(".panel .mat-window")).to_be_visible()
    page.locator("#mat-size").fill("60")
    wait_saved(page, app_url, item["id"], lambda d: mat(d).get("size", {}).get("portrait") == 0.6)
    page.locator("#mat-ratio").select_option("1:1")
    page.locator("#mat-colour [data-colour=black]").click()
    wait_saved(
        page,
        app_url,
        item["id"],
        lambda d: (
            mat(d).get("ratio", {}).get("portrait") == "1:1"
            and mat(d)["colour"] == "black"
            and mat(d)["size"]["portrait"] == 0.6
        ),
    )
    page.locator(".mat-row #mat-on").uncheck()
    expect(page.locator(".panel .mat-window")).to_be_hidden()
    page.locator("#photo-centre").click()
    wait_saved(page, app_url, item["id"], lambda d: not framing(d))
    assert not errors, errors


@pytest.mark.parametrize("width", (1280, 375))
def test_a_group_is_made_by_pressing_the_frames_from_left_to_right(page, app_url, width):
    """The presses give the order, the space between the frames is left out, and one photo goes over all of them."""
    import io

    from PIL import Image

    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": width, "height": 860})
    buffer = io.BytesIO()
    Image.linear_gradient("L").rotate(90).resize((1600, 600)).convert("RGB").save(buffer, format="JPEG")
    photo = {"name": "p.jpg", "mimeType": "image/jpeg", "buffer": buffer.getvalue()}
    r = page.request.post(app_url + "/api/designs", multipart={"name": "Wide view", "file": photo})
    assert r.status == 201, r.text()

    def press(screen):
        r = page.request.post(f"{app_url}/api/devices/{screen}/press", data={"press": "single"})
        return r.json()["action"]

    page.goto(app_url)
    page.locator("[data-page=home]:visible").click()
    with page.expect_response("**/api/groups/pairing"):  # from here on it listens
        page.get_by_role("button", name="Group screens").click()
    window = page.locator(".group-dialog")
    say, row = window.get_by_role("status"), window.locator(".group-row li")
    expect(say).to_have_text("Choose the screen on the far left.")
    expect(window.get_by_role("button", name="Save")).to_be_disabled()
    assert press("simulator-red") == "pair"
    expect(say).to_contain_text("Office is number 1.")
    assert press("simulator") == "pair"
    expect(row).to_have_text(["1Office", "2Living room"])
    assert press("simulator") == "pair"
    expect(say).to_have_text("Living room is number 2 already.")
    window.locator("[name=name]").fill("Above the sofa")
    window.get_by_label("Space between the pictures").fill("40")
    with page.expect_response(lambda r: r.url.endswith("/pairing") and r.request.method == "DELETE"):
        window.get_by_role("button", name="Save").click()
    expect(window).to_have_count(0)

    # It is selected, and its screens hang together in the list.
    panel = page.locator("#on-screen")
    expect(panel.get_by_role("heading", name="Above the sofa")).to_be_visible()
    expect(panel).to_contain_text("40 mm")
    names = page.locator("#screen-list .device .nm")
    expect(names).to_have_text(["Office", "Living room", "Kitchen", "Bedroom"])
    panel.get_by_role("button", name="Change content").click()
    picker = page.locator(".picker-dialog")
    picker.get_by_role("option", name="Wide view").click()
    for button in ("Cancel", "Adjust crop", "Use"):
        box = picker.get_by_role("button", name=button, exact=True).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
    picker.get_by_role("button", name="Adjust crop").click()
    editor = page.locator("#editor")
    expect(editor.locator(".panel.wide.spaced.framing")).to_be_visible()
    box = framed_photo(page)
    # Two pictures of 4:3 and 40 mm between them, of which one is 85 mm wide.
    assert abs(box["width"] / box["height"] - 4 / 3 * (2 + 40 / 85.3)) < 0.06
    page.locator("#close-editor").click()
    picker.get_by_role("button", name="Use", exact=True).click()
    expect(panel).to_contain_text("Wide view, split over 2 screens")
    devices = page.request.get(app_url + "/api/devices").json()
    parts = [
        (d["id"], d["assignment"]["slice"]["index"], d["assignment"]["slice"]["gap_mm"]) for d in devices[:2]
    ]
    assert parts == [("simulator-red", 0, 40), ("simulator", 1, 40)]
    assert press("simulator") == "next_item"  # the window is closed, so the button does its own work

    # One screen of the group can still be looked at alone, and leads back to the group.
    page.locator("#screen-list .device").nth(1).click()
    expect(panel).to_contain_text("Above the sofa, 2 of 2")
    panel.get_by_role("button", name="Select all").click()
    expect(panel.get_by_role("heading", name="Above the sofa")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors


@pytest.mark.parametrize("width", (1280, 375))
def test_two_frames_are_tapped_against_each_other(page, app_url, width):
    """The app proposes them, and you say which one hangs on the left: with its button or here. What the frames tell
    is imitated; eink_studio/tests/test_groups.py has frames that really tell it."""
    errors, told = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": width, "height": 860})

    def with_frames(route):
        rows = route.fetch().json()
        firmware = {"mode": "wifi", "version": "0.1.18"}
        route.fulfill(json=[{**row, "firmware": firmware, "feels_knocks": True} for row in rows])

    def listen(route):
        if route.request.method == "DELETE":
            return route.fulfill(status=204)
        after = route.request.post_data_json["after"]
        route.fulfill(json={"number": len(told), "heard": [] if after is None else told[after:]})

    def tell(kind, *ids):
        told.append({"kind": kind, "device_ids": list(ids)})

    page.route("**/api/devices", with_frames)
    page.route("**/api/groups/pairing", listen)
    page.goto(app_url)
    page.locator("[data-page=home]:visible").click()
    with page.expect_response("**/api/groups/pairing"):
        page.get_by_role("button", name="Group screens").click()
    window = page.locator(".group-dialog")
    say, row = window.get_by_role("status"), window.locator(".group-row li")
    which = window.get_by_role("group", name="Which one hangs on the left?")
    expect(say).to_contain_text("tap them gently against each other, twice")
    expect(which).to_be_hidden()

    tell("knock", "simulator")
    expect(say).to_contain_text("Living room felt a tap. Waiting for the other frame")
    tell("tap", "simulator", "simulator-red")
    expect(say).to_contain_text("Living room and Office were tapped together. Which one hangs on the left?")
    expect(which.get_by_role("button")).to_have_count(3)
    expect(row).to_have_count(0)
    others = window.get_by_role("group", name="Other screens")
    expect(others).to_be_hidden()  # one question at a time
    for button in which.get_by_role("button").all():
        box = button.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
    tell("press", "simulator-red")  # the button, as without tapping
    expect(row).to_have_text(["1Office", "2Living room"])
    expect(which).to_be_hidden()

    # Hanging them up is a knock too. That changes nothing.
    tell("knock", "simulator")
    tell("tap", "simulator-red", "simulator")
    # A third one against the left one of these: it gets its place beside that one.
    tell("tap", "simulator-white", "simulator-red")
    expect(say).to_contain_text("Kitchen and Office were tapped together.")
    which.get_by_role("button", name="Kitchen hangs on the left").click()
    expect(row).to_have_text(["1Kitchen", "2Office", "3Living room"])
    window.get_by_role("button", name="Take Kitchen out").click()
    tell("tap", "simulator-white", "simulator-red")
    which.get_by_role("button", name="Office hangs on the left").click()
    expect(row).to_have_text(["1Office", "2Kitchen", "3Living room"])
    # A slammed door, perhaps.
    tell("tap", "simulator-blue", "simulator")
    which.get_by_role("button", name="Not these two").click()
    expect(others.get_by_role("button", name="Add Bedroom")).to_be_visible()
    expect(row).to_have_count(3)
    window.get_by_role("button", name="Save").click()
    expect(window).to_have_count(0)
    groups = page.request.get(app_url + "/api/groups").json()
    assert [g["device_ids"] for g in groups] == [["simulator-red", "simulator-white", "simulator"]]
    assert not errors


@pytest.mark.parametrize("width", (1280, 375))
def test_a_group_goes_through_a_playlist_together(page, app_url, width):
    """Photos run over the screens, other items are whole, and going on or pausing is for all of them."""
    import io

    from PIL import Image

    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": width, "height": 860})
    ids = []
    for name in ("First", "Second"):
        buffer = io.BytesIO()
        Image.linear_gradient("L").rotate(90 if ids else 270).resize((800, 300)).save(buffer, format="PNG")
        photo = {"name": "p.png", "mimeType": "image/png", "buffer": buffer.getvalue()}
        r = page.request.post(app_url + "/api/designs", multipart={"name": name, "file": photo})
        assert r.status == 201, r.text()
        ids.append(r.json()["id"])
    words = {"name": "Words", "template_id": "text", "values": '{"text": "Hello"}'}
    ids.append(page.request.post(app_url + "/api/designs/template", multipart=words).json()["id"])
    playlist = {"name": "Mixed", "design_ids": ids, "interval_seconds": 3600, "target_device_ids": []}
    assert page.request.post(app_url + "/api/playlists", data=playlist).status == 201
    wall = {"name": "Above the sofa", "device_ids": ["simulator", "simulator-white"], "gap_mm": 20}
    assert page.request.post(app_url + "/api/groups", data=wall).status == 201

    page.goto(app_url)
    page.locator("[data-page=home]:visible").click()
    page.locator("#screen-list .group-bar").first.click()
    panel, picker = page.locator("#on-screen"), page.locator(".picker-dialog")
    panel.get_by_role("button", name="Change content").click()
    ways = picker.locator(".duration select")
    expect(picker).to_contain_text("A photo goes")
    expect(ways).to_have_value("across")
    picker.get_by_role("tab", name="Playlists").click()
    expect(picker.get_by_role("button", name="Adjust crop")).to_be_hidden()
    ways.select_option("each")
    expect(picker).to_contain_text("Every screen has its own place")
    ways.select_option("across")
    expect(picker).to_contain_text("All change together")
    picker.get_by_role("option", name="Mixed").click()
    use = picker.get_by_role("button", name="Use", exact=True)
    box = use.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width
    assert box["y"] + box["height"] <= 860
    use.click()
    expect(panel).to_contain_text("First, split over 2 screens")
    expect(panel).to_contain_text("A press on one moves all of them on.")

    def now():
        rows = page.request.get(app_url + "/api/devices").json()[:2]
        return [(d["current_item"]["name"], d["paused"]) for d in rows]

    # From the app, and with the button of one of them.
    panel.get_by_role("button", name="Jump to Words").click()
    expect(panel).to_contain_text("Words, whole on every screen")
    assert now() == [("Words", False)] * 2
    page.request.post(f"{app_url}/api/devices/simulator-white/press", data={"press": "single"})
    assert now() == [("First", False)] * 2
    page.reload()  # it opens on the screens again
    page.locator("#screen-list .group-bar").first.click()
    panel.get_by_role("button", name="Pause").click()
    expect(panel.get_by_role("button", name="Resume")).to_be_visible()
    assert now() == [("First", True)] * 2
    page.locator("#toast").get_by_role("button", name="Undo").click()
    expect(panel.get_by_role("button", name="Pause")).to_be_visible()
    assert now() == [("First", False)] * 2

    # One of them alone says which part it has, and that it goes along.
    page.locator("#screen-list .device").nth(1).click()
    expect(panel).to_contain_text("Part 2 of 2 of one photo")
    expect(panel).to_contain_text("in one playlist together")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors


def test_a_group_is_put_in_order_by_hand_and_ended(page, app_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 860})
    page.goto(app_url)
    page.locator("[data-page=home]:visible").click()
    page.get_by_role("button", name="Group screens").click()
    window = page.locator(".group-dialog")
    row = window.locator(".group-row li")
    for name in ("Living room", "Kitchen", "Bedroom"):
        window.get_by_role("button", name="Add " + name).click()
    expect(window.locator("[name=name]")).to_have_value("Living room + Kitchen + Bedroom")
    window.get_by_role("button", name="Move Bedroom to the left").click()
    window.get_by_role("button", name="Take Living room out").click()
    expect(row).to_have_text(["1Bedroom", "2Kitchen"])
    # Closing it asks first, because there is something to lose.
    page.once("dialog", lambda dialog: dialog.dismiss())
    window.get_by_role("button", name="Cancel").click()
    expect(window).to_be_visible()
    window.get_by_role("button", name="Save").click()
    names = page.locator("#screen-list .device .nm")
    expect(names).to_have_text(["Living room", "Bedroom", "Kitchen", "Office"])

    # The whole group moves, also when you move one of its screens.
    page.locator("#screen-list .device").nth(2).press("Alt+ArrowUp")
    expect(names).to_have_text(["Bedroom", "Kitchen", "Living room", "Office"])

    bar = page.get_by_role("button", name="Select the group Bedroom + Kitchen, this is screen 2 of 2")
    bar.click()
    expect(bar).to_have_attribute("aria-pressed", "true")
    page.locator("#on-screen").get_by_role("button", name="Group settings").click()
    window.get_by_role("button", name="Move Kitchen to the left").click()
    window.get_by_role("button", name="Save").click()
    expect(names).to_have_text(["Kitchen", "Bedroom", "Living room", "Office"])
    page.locator("#on-screen").get_by_role("button", name="Group settings").click()
    page.once("dialog", lambda dialog: dialog.accept())
    window.get_by_role("button", name="End group").click()
    expect(page.locator(".group-bar")).to_have_count(0)
    expect(names).to_have_count(4)
    assert not errors


@pytest.mark.parametrize("width", (1280, 375))
def test_a_photo_split_over_screens_gets_a_crop_of_its_own(page, app_url, width):
    """Picked for two screens, cropped for the two together before it is sent, and adjusted again afterwards."""
    import io

    from PIL import Image

    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": width, "height": 860})
    buffer = io.BytesIO()
    Image.new("RGB", (1200, 800), (200, 40, 40)).save(buffer, format="JPEG")
    photo = {"name": "p.jpg", "mimeType": "image/jpeg", "buffer": buffer.getvalue()}
    r = page.request.post(app_url + "/api/designs", multipart={"name": "Wide view", "file": photo})
    assert r.status == 201, r.text()
    item = r.json()["id"]

    def framing(saved):
        return (saved.get("crop") or {}).get("landscape-2", {})

    page.goto(app_url)
    page.locator("[data-page=home]:visible").click()
    screens = page.locator("#screen-list .device")
    expect(screens.nth(1)).to_be_visible()
    screens.nth(0).click()
    screens.nth(1).click(modifiers=["Shift"])
    panel = page.locator("#on-screen")
    panel.get_by_role("button", name="Split a photo").click()
    picker = page.locator(".picker-dialog")
    adjust = picker.get_by_role("button", name="Adjust crop")
    expect(adjust).to_be_disabled()
    picker.get_by_role("option", name="Wide view").click()
    adjust.click()

    editor = page.locator("#editor")
    expect(editor.locator(".panel.wide.framing")).to_be_visible()
    expect(editor.get_by_role("radio", name="Over 2 landscape screens together")).to_be_checked()
    box = framed_photo(page)
    assert abs(box["width"] / box["height"] - 8 / 3) < 0.05
    page.locator("#photo-zoom").fill("200")
    wait_saved(page, app_url, item, lambda d: framing(d).get("zoom") == 2)
    box = framed_photo(page)
    middle = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(*middle)
    page.mouse.down()
    page.mouse.move(middle[0] + 40, middle[1], steps=4)
    page.mouse.up()
    wait_saved(page, app_url, item, lambda d: framing(d)["cx"] < 0.5)
    editor.get_by_role("button", name="Save", exact=True).click()
    expect(editor).to_be_hidden()
    # The picker is still there; what it puts on the screens is the crop just made.
    picker.get_by_role("button", name="Use", exact=True).click()
    expect(picker).to_have_count(0)
    expect(panel).to_contain_text("Wide view, split over 2 screens")
    panel.get_by_role("button", name="Adjust crop").click()
    expect(page.locator("#photo-zoom")).to_have_value("200")
    page.locator("#preview-shape [data-shape=landscape]").click()
    expect(page.locator("#photo-zoom")).to_have_value("100")  # one screen keeps its own
    expect(editor.locator(".panel.wide")).to_have_count(0)
    page.locator("#preview-shape .wide").click()
    page.locator("#photo-centre").click()
    wait_saved(page, app_url, item, lambda d: not framing(d))
    # Closing without saving brings the crop back, also the one of several screens.
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("#close-editor").click()
    expect(editor).to_be_hidden()
    wait_saved(page, app_url, item, lambda d: framing(d).get("zoom") == 2 and framing(d)["cx"] < 0.5)
    assert not errors, errors


@pytest.fixture
def feed_url(tmp_path):
    """A calendar feed on this computer, with ten events from an hour from now on."""
    folder = tmp_path / "feed"
    folder.mkdir()
    start = datetime.now().replace(second=0, microsecond=0)
    events = "".join(
        f"BEGIN:VEVENT\r\nUID:{i}\r\nDTSTART:{start + timedelta(hours=1 + i):%Y%m%dT%H%M%S}\r\n"
        f"SUMMARY:Sample {i + 1}\r\nEND:VEVENT\r\n"
        for i in range(10)
    )
    (folder / "cal.ics").write_bytes(f"BEGIN:VCALENDAR\r\n{events}END:VCALENDAR\r\n".encode())
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/cal.ics"
    server.shutdown()
    server.server_close()


def _open_editor(page, template):
    page.evaluate(
        """async t => { const { state } = await import('/ui/state.js');
          while (!state.templates?.length) await new Promise(r => setTimeout(r, 50));
          await (await import('/ui/editor.js')).openItemEditor(null, t); }""",
        template,
    )


def test_agenda_from_a_calendar_feed(page, app_url, feed_url):
    """Without Home Assistant: choose the feed, connect it without leaving the editor, and keep it on save."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    _open_editor(page, "agenda")
    source, events = page.locator("#item-fields [name=source]"), page.locator("#item-fields [name=events]")
    expect(source).to_have_value("manual")
    expect(page.locator("#item-fields [name=show]")).to_be_hidden()
    expect(page.locator("#live-options")).to_be_hidden()
    source.select_option("ICS feed", force=True)
    page.get_by_role("button", name="Connect a feed").click()
    row = page.locator("#source-settings .source-row").filter(has_text="Calendar feed")
    row.get_by_role("button", name="Connect…").click()
    row.locator("input[type=url]").fill(feed_url)
    row.get_by_role("button", name="Connect", exact=True).click()
    expect(row.locator(".source-state")).to_have_text("Connected")
    page.get_by_role("button", name="Close settings").click()
    expect(events).to_have_value(re.compile("Sample 1"))
    expect(page.locator("#feed-missing")).to_be_hidden()
    expect(page.locator("#live-refresh")).to_be_checked()
    page.locator("#item-name").fill("Feed agenda")
    page.locator("#editor button[type=submit]").click()
    page.locator("#place-dialog").get_by_role("button", name="Keep in library").click()
    read = "async () => (await (await fetch('/api/designs')).json()).find(d => d.name === 'Feed agenda')"
    assert page.evaluate(read)["source_refresh"]["ics"] is True
    # Opening and saving it again keeps the feed.
    page.evaluate(f"async () => (await import('/ui/editor.js')).openItemEditor(await ({read})())")
    expect(source).to_have_value("ICS feed")
    expect(page.locator("#live-options")).to_be_visible()
    page.locator("#editor button[type=submit]").click()
    expect(page.locator("#editor")).not_to_be_visible()
    assert page.evaluate(read)["source_refresh"]["ics"] is True
    assert not errors, errors


def test_status_is_honest(page, app_url):
    """A screen with an item that is not being updated does not count as up to date, and the reason is in sight."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})

    def failing(route):
        items = route.fetch().json()
        shown = page.request.get(app_url + "/api/devices").json()[0]["current_item"]["id"]
        for item in items:
            if item["id"] == shown:
                item["source_refresh"] = {"enabled": True, "interval_minutes": 60, "ics": True}
                item["source_refresh_error"] = "No ICS feed is connected"
        route.fulfill(json=items)

    page.route("**/api/designs", failing)
    page.goto(app_url)
    count = len(page.request.get(app_url + "/api/devices").json())
    expect(page.locator("#dash-stats .stat").first).not_to_contain_text(f"{count} of {count}")
    page.locator("#dash-attention").get_by_role("button", name="Connect feed").click()
    expect(page.locator("#set-sources")).to_be_in_viewport()
    page.get_by_role("button", name="Close settings").click()
    page.locator(".side-nav [data-page=library]").click()
    card = page.locator("#library-items .item").filter(has_text="Not updating")
    expect(card).to_contain_text("No ICS feed is connected")
    expect(card.locator(".chip.ok")).to_have_count(0)
    assert not errors, errors


def test_phone_preview_stays_and_changes_are_kept(page, app_url):
    """On a phone the preview stays in sight while scrolling; closing asks before dropping what you typed."""
    errors, asked = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: (asked.append(dialog.message), dialog.dismiss()))
    page.set_viewport_size({"width": 375, "height": 667})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    _open_editor(page, "text")
    page.locator("#editor .sheet-body").evaluate("el => { el.scrollTop = el.scrollHeight; }")
    expect(page.locator("#item-preview")).to_be_in_viewport(ratio=0.99)
    assert page.locator("#item-preview").bounding_box()["height"] < 667 / 3
    page.locator("#cancel-editor").click()
    expect(page.locator("#editor")).not_to_be_visible()
    assert not asked
    _open_editor(page, "text")
    page.locator("#item-fields [name=text]").fill("Do not lose this")
    page.locator("#cancel-editor").click()
    expect(page.locator("#editor")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#editor")).to_be_visible()
    assert len(asked) == 2
    assert not errors, errors


def test_each_page_has_its_own_link(page, app_url):
    """Back, reload and a link work; back closes a dialog before it leaves the page."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.locator(".side-nav [data-page=library]").click()
    expect(page).to_have_url(app_url + "/#/library")
    expect(page).to_have_title("Library · E-Ink Studio")
    page.locator(".side-nav [data-page=rules]").click()
    page.go_back()
    expect(page.locator("#library-items")).to_be_visible()
    page.locator("#library-items .item .thumb").first.click()
    expect(page.locator("#editor")).to_be_visible()
    page.go_back()
    expect(page.locator("#editor")).not_to_be_visible()
    expect(page).to_have_url(app_url + "/#/library")
    page.go_back()
    expect(page.locator("#greeting")).to_be_visible()

    page.locator("#dash-screens .mini").first.click()
    detail = page.locator("#screen-detail")
    detail.get_by_role("tab", name="Display").click()
    expect(page).to_have_url(re.compile(r"#/screens/simulator/display$"))
    page.reload()
    expect(detail.get_by_role("tab", name="Display")).to_have_attribute("aria-selected", "true")
    page.go_back()
    expect(page.locator("#greeting")).to_be_visible()

    # A screen that is gone: typed into the open app, and as the first page in a new tab.
    page.goto(app_url + "/#/screens/gone")
    expect(page.locator("#toast")).to_contain_text("no longer here")
    expect(page).to_have_url(app_url + "/#/screens")
    page.goto("about:blank")
    page.goto(app_url + "/#/screens/gone")
    expect(page.locator("#toast")).to_contain_text("no longer here")
    expect(page).to_have_url(app_url + "/#/screens")
    assert not errors, errors


def _empty_screen(page, app_url):
    # The first visit puts examples on every screen there is; this one comes after.
    page.request.get(app_url + "/api/designs")
    page.request.put(app_url + "/api/settings/app-address", data={"url": "http://home.example/"})
    return page.request.post(app_url + "/api/devices", data={"name": "Hall"}).json()["id"]


def test_code_on_an_empty_screen(page, app_url):
    """An empty screen shows its code; the link in it asks at once what the screen should show."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 375, "height": 812})
    screen = _empty_screen(page, app_url)
    page.goto(app_url)
    expect(page.locator("#dash-screens .mini", has_text="Hall").locator("img")).to_have_attribute(
        "src", re.compile(r"preview\?start=")
    )
    page.goto(f"{app_url}/?open=screens/{screen}/choose")
    picker = page.get_by_role("dialog").filter(has=page.get_by_role("heading", name="Change content"))
    first = picker.locator(".choice-card:not(.choice-new)").first
    # However many choices there are, each tile keeps its picture and its name.
    card, name = first.bounding_box(), first.locator(".name").bounding_box()
    assert name["y"] + name["height"] <= card["y"] + card["height"]
    first.click()
    picker.get_by_role("button", name="Use", exact=True).click()
    expect(page).to_have_url(f"{app_url}/#/screens/{screen}")
    expect(page.locator("#screen-detail h1")).to_have_text("Hall")
    # The code may stay on the panel for a while: by then it just opens the screen.
    page.goto(f"{app_url}/?open=screens/{screen}/choose")
    expect(page.locator("#screen-detail h1")).to_have_text("Hall")
    expect(page.locator("dialog[open]")).to_have_count(0)
    assert not errors, errors


def test_links_inside_home_assistant(page, app_url):
    """Home Assistant shows the app in a frame and owns the address bar."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    screen = _empty_screen(page, app_url)
    html = '<!doctype html><iframe src="/" style="width:1240px;height:860px"></iframe>'
    page.route(re.compile(r"/panel(\?|$)"), lambda route: route.fulfill(content_type="text/html", body=html))
    page.goto(f"{app_url}/panel?open=screens/{screen}/choose")
    app = page.frame_locator("iframe")
    expect(app.locator("#screen-detail h1")).to_have_text("Hall")
    app.locator("dialog[open]").get_by_role("button", name="Close").first.click()
    app.locator(".side-nav [data-page=library]").click()
    expect(app.locator("#library-items")).to_be_visible()
    page.reload()
    expect(app.locator("#library-items")).to_be_visible()
    expect(app.locator("dialog[open]")).to_have_count(0)
    # Opened again from the Home Assistant sidebar, without a reload: start at Home.
    page.evaluate(
        "() => { const f = document.querySelector('iframe'), n = document.createElement('iframe');"
        " n.src = '/'; n.style.cssText = f.style.cssText; f.replaceWith(n); }"
    )
    expect(app.locator("#greeting")).to_be_visible()
    assert not errors, errors


def test_address_of_the_code_can_be_changed(page, app_url):
    """Settings replaces the address in the codes by the one the app is open at."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    _empty_screen(page, app_url)
    here = "http://studio.example/"
    page.route(
        here + "**",
        lambda route: route.fulfill(
            response=route.fetch(url=route.request.url.replace(here, app_url + "/", 1))
        ),
    )
    page.goto(here)
    picture = page.locator("#dash-screens .mini", has_text="Hall").locator("img")
    expect(picture).to_have_attribute("src", re.compile(r"preview\?start="))
    before = picture.get_attribute("src")
    page.locator("#settings-toggle").click()
    expect(page.locator("#app-address-now")).to_have_text("http://home.example/")
    page.locator("#app-address-use").click()
    expect(page.locator("#app-address-now")).to_have_text(here)
    expect(page.locator("#app-address-use")).to_be_hidden()
    expect(picture).not_to_have_attribute("src", before)
    assert page.request.get(app_url + "/api/info").json()["app_address"] == here
    assert not errors, errors


def test_a_frame_gets_its_wifi_from_add_screen(page, app_url):
    """Code, network and password; a mistake keeps what was typed, and nothing stays behind."""
    errors, sent = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1100, "height": 900})
    address = "02:00:00:00:33:9E"
    rows = [
        {"address": address, "name": "picpak-33:9E", "kind": "studio", "rssi": -58, "already_added": False}
    ]
    networks = [
        {"ssid": "Home <b>", "rssi": -50, "secure": True},
        {"ssid": "Café", "rssi": -78, "secure": False},
    ]
    page.route("**/api/devices/discovered", lambda route: route.fulfill(json=rows))

    def answer(route):
        body = route.request.post_data_json
        sent.append(body)
        if body["code"] != "482915":
            route.fulfill(json={"error": "That is not the code on the frame.", "field": "code"})
        elif "ssid" not in body:
            route.fulfill(json={"networks": networks, "server": "http://192.0.2.5:8766"})
        elif body["password"] != "correct horse":
            route.fulfill(json={"error": "Check the password.", "field": "password"})
        else:
            identity = {"kind": "wifi", "sw_version": "0.1.0"}
            rows[0] = {**rows[0], "address": "wifi:" + address, "kind": "wifi", "identity": identity}
            route.fulfill(json={"connected": True})

    page.route("**/api/devices/discovered/*/wifi", answer)
    page.goto(app_url)
    page.locator(".mini-add").first.click()
    page.locator("#screen-dialog").get_by_role("button", name="Set up picpak-33:9E").click()
    code, status, go = (
        page.locator("#wifi-code"),
        page.locator("#screen-status"),
        page.locator("#screen-next"),
    )
    code.fill("12")
    go.click()
    expect(status).to_have_text("Enter the six digits on the frame.")
    assert not sent
    code.fill("111 111")
    go.click()
    expect(status).to_have_text("That is not the code on the frame.")
    code.fill("482 915")
    code.press("Enter")
    expect(page.locator("#wifi-ssid")).to_be_visible()
    expect(page.locator("#wifi-found")).to_contain_text("Code accepted")
    expect(page.locator("#wifi-ssid option").first).to_contain_text("Home <b>")
    page.locator("#wifi-ssid").select_option("Café")
    expect(page.locator("#wifi-password")).to_be_hidden()
    page.locator("#wifi-ssid").select_option("Home <b>")
    page.locator("#wifi-password").fill("wrong horse")
    go.click()
    expect(status).to_have_text("Check the password.")
    expect(page.locator("#wifi-password")).to_have_value("wrong horse")
    page.locator("#wifi-password").fill("correct horse")
    go.click()
    expect(page.locator("#screen-name")).to_be_visible(timeout=10000)
    expect(page.locator("#flow-step")).to_have_text("Step 2 of 3 · Name and place")
    expect(page.locator("#setup-found")).to_contain_text("picpak-33:9E")
    assert page.locator("#wifi-password").input_value() == ""
    expected = {"code": "482915", "ssid": "Home <b>", "password": "correct horse"}
    assert sent[-1] == {**expected, "server": "http://192.0.2.5:8766"}
    assert not errors, errors


def test_playlist_rows_fit_and_two_items_on_one_screen(page, app_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.evaluate(
        """async () => { for (const [name, template_id, values] of [
          ['A very long name that never fits on one line of a narrow playlist window', 'text', { text: 'One' }],
          ['List', 'reminders', { items: 'Milk' }]]) {
          const body = new FormData();
          Object.entries({ name, template_id, values: JSON.stringify(values) }).forEach(e => body.append(...e));
          await fetch('/api/designs/template', { method: 'POST', body });
        } await (await import('/ui/navigation.js')).refresh('designs'); }"""
    )
    for width in (375, 1280):
        page.set_viewport_size({"width": width, "height": 812})
        page.evaluate(
            "async () => (await import('/ui/playlists.js')).openPlaylist(null, { items: "
            "(await import('/ui/state.js')).state.designs.map(d => d.id) })"
        )
        body = page.locator("#playlist-dialog .sheet-body")
        assert body.evaluate("el => el.scrollWidth <= el.clientWidth")
        edge = body.evaluate("el => el.getBoundingClientRect().right")
        for button in page.locator(
            "#playlist-items .pl-row button, #playlist-dialog .sheet-foot button"
        ).all():
            box = button.bounding_box()
            assert box["x"] + box["width"] <= edge
        page.locator("#playlist-dialog .close-playlist").first.click()
    _open_editor(page, "combo")
    first, second = page.locator("#item-fields [name=first]"), page.locator("#item-fields [name=second]")
    assert first.input_value() and first.input_value() != second.input_value()
    expect(page.locator("#item-name")).to_have_value(re.compile(r" \+ "))
    page.locator("#item-fields [name=layout]").select_option("stacked", force=True)
    page.locator("#item-name").fill("Two in one")
    page.locator("#editor button[type=submit]").click()
    page.locator("#place-dialog").get_by_role("button", name="Keep in library").click()
    read = "async () => (await (await fetch('/api/designs')).json()).find(d => d.name === 'Two in one')"
    assert page.evaluate(read)["config"]["layout"] == "stacked"
    assert not errors, errors


def test_weather_and_a_frame_that_hides_its_colour(page, app_url):
    """Home Assistant itself is faked in the browser: only the pages are under test here."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def info(route):
        answer = route.fetch()
        route.fulfill(response=answer, json={**answer.json(), "mode": "ha_app"})

    asked = []

    def fill(route):
        values = route.request.post_data_json["values"]
        asked.append(values["period"])
        route.fulfill(
            json={**values, "location": "Home", "temperature": "9°", "condition": "cloudy"}
            | {"forecast": "12:00|rainy|9°||40%", "weather_entity_id": "weather.home"}
        )

    weather = [{"entity_id": "weather.home", "name": "Home", "state": "cloudy", "attributes": {}}]
    frame = {"address": "wifi:02:00:00:00:00:01", "name": "picpak-00:01", "kind": "wifi"}
    frame |= {"already_added": False, "device_id": None}
    frame["identity"] = {"kind": "wifi", "sw_version": "0.1.0", "case_color": None}
    page.route("**/api/info", info)
    page.route("**/api/home-assistant/fill", fill)
    page.route("**/api/home-assistant/areas", lambda route: route.fulfill(json=[]))
    page.route("**/api/home-assistant/entities?domain=weather", lambda route: route.fulfill(json=weather))
    page.route("**/api/devices/discovered", lambda route: route.fulfill(json=[frame]))
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    _open_editor(page, "weather")
    expect(page.locator("#item-name")).to_have_value("Weather · day")
    expect(page.locator("#live-refresh")).to_be_checked()
    page.locator("#item-fields [name=period]").select_option("week", force=True)
    expect(page.locator("#item-name")).to_have_value("Weather · week")
    page.wait_for_function("() => document.querySelector('#item-status').textContent === ''")
    assert asked == ["day", "week"]
    # The rain of the next two hours: it says who gets the location, is read more often, and offers colours only.
    expect(page.locator("#rain-hint")).to_be_hidden()
    page.locator("#item-fields [name=period]").select_option("2 hours", force=True)
    expect(page.locator("#item-name")).to_have_value("Weather · rain")
    expect(page.locator("#rain-hint")).to_contain_text("rounded to about a kilometre")
    expect(page.locator("#place-missing")).to_be_hidden()
    expect(page.locator("#live-interval")).to_have_value("15")
    expect(page.locator(".design:visible")).to_have_count(6)
    expect(page.locator(".design[aria-checked=true]")).to_have_text("Follows the weather")
    page.locator("#item-fields [name=period]").select_option("week", force=True)
    expect(page.locator("#live-interval")).to_have_value("60")
    expect(page.locator("#rain-hint")).to_be_hidden()
    page.wait_for_function("() => document.querySelector('#item-status').textContent === ''")
    assert asked == ["day", "week", "2 hours", "week"]
    # New weather starts with a ready-made design, and each one shows the item's own forecast.
    chosen = page.locator(".design[aria-checked=true]")
    expect(chosen).to_have_text("Follows the weather")
    expect(page.locator(".design-pic img:not([hidden])")).to_have_count(8)
    page.locator(".design", has_text="Red cards").click()
    expect(chosen).to_have_text("Red cards")
    picked = page.evaluate(
        "() => ['design', 'header_colour', 'background_colour', 'accent_colour']"
        ".map(name => document.querySelector(`#item-fields [name=${name}]`).value)"
    )
    assert picked == ["cards", "white", "red", "white"]
    page.locator('[aria-label="Accent"] [aria-label="Yellow"]').click()
    expect(chosen).to_have_text("Sunny cards")
    page.locator(".design", has_text="Classic").click()
    expect(page.locator('[aria-label="Accent"]')).to_be_hidden()
    # Severe weather is red unless you say otherwise, and another design leaves that choice alone.
    severe = page.locator('[aria-label="Severe weather"]')
    expect(severe.locator("[aria-checked=true]")).to_have_attribute("aria-label", "Red")
    severe.locator('[aria-label="None"]').click()
    page.locator(".design", has_text="Poster").click()
    expect(chosen).to_have_text("Poster")
    expect(page.locator("#item-fields [name=warning_colour]")).to_have_value("none")
    page.locator("#close-editor").click()
    if page.locator("#editor").is_visible():
        page.evaluate("document.querySelector('#editor').close()")

    page.evaluate("async () => (await import('/ui/add-screen.js')).openScreenDialog()")
    page.locator("#nearby-results .fr-add").click()
    expect(page.locator("#screen-colors-field")).to_be_visible()
    expect(page.locator("#screen-colors-hint")).to_be_visible()
    assert page.locator("#screen-colors input:checked").count() == 0
    page.locator("#screen-next").click()
    expect(page.locator("#screen-status")).to_have_text("Choose the colour of the case.")
    page.locator("#screen-colors .tg", has_text="Blue").click()
    expect(page.locator("#screen-colors-hint")).to_be_hidden()
    assert not errors, errors


def test_the_temperature_of_every_room(page, app_url):
    """Home Assistant itself is faked in the browser: only the editor is under test here."""
    errors, asked = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})
    warm = {"sensor.attic": "15.5", "sensor.bed": "17.5", "sensor.hall": "14.5", "sensor.shed": "4"}
    house = [("sensor.attic", "Attic", "Top floor", 5, 26), ("sensor.bed", "Bedroom", "First floor", 16, 19)]
    house += [("sensor.hall", "Hall", "Ground floor", 15, 21)]

    def choice(source, room, floor, low, high, likely=True):
        named = {
            "entity_id": source,
            "name": f"{room} temperature",
            "area": room,
            "floor": floor,
            "room": room,
        }
        found = {"value": warm[source], "unit": "°C", "low": low, "high": high}
        return {**named, **found, "outside": False, "likely": likely}

    def info(route):
        answer = route.fetch()
        route.fulfill(response=answer, json={**answer.json(), "mode": "ha_app"})

    def choices(route):
        weather = {"entity_id": "weather.home", "name": "Home", "area": "", "value": "3", "unit": "°C"}
        found = [*(choice(*room) for room in house), choice("sensor.shed", "Shed", "", 5, 26, False)]
        route.fulfill(json={"unit": "°C", "rooms": found, "outdoor": [weather]})

    def fill(route):
        sent = route.request.post_data_json
        values = sent["values"]
        asked.append((sent["refresh"], sent["picked"]))
        if sent["picked"] and not values["rooms"]:
            values["rooms"] = "\n".join("|".join(map(str, room)) for room in house)
            values["outdoor"] = "weather.home"
        sources = [line.split("|")[0] for line in values["rooms"].splitlines()]
        said = [f"{source} {warm[source]}" for source in sources]
        said += ["weather.home 3"] if values["outdoor"] else []
        route.fulfill(json={**values, "unit": "°C", "readings": "\n".join(said)})

    page.route("**/api/info", info)
    page.route("**/api/home-assistant/rooms", choices)
    page.route("**/api/home-assistant/fill", fill)
    page.goto(app_url)
    _open_editor(page, "rooms")
    field, rows = page.locator(".rooms-field"), page.locator(".rooms-field .pl-item")
    expect(page.locator("#item-name")).to_have_value("Room temperatures")
    expect(rows.locator("b")).to_have_text(["Attic", "Bedroom", "Hall"])
    expect(rows.locator("small").nth(2)).to_have_text("14.5° · comfortable 15–21° · Ground floor")
    expect(field.locator("[data-outdoor] button")).to_have_text("Home")
    expect(page.locator("#live-refresh")).to_be_checked()
    expect(page.locator("#live-interval")).to_have_value("30")
    expect(page.locator("#live-hint")).to_contain_text("half a degree")
    assert asked == [({"rooms": True}, True)]
    # A name and a comfort zone of your own need no new temperatures.
    rows.nth(1).locator(".pl-open").click()
    rows.nth(1).get_by_label("Name").fill("Our | room")
    rows.nth(1).get_by_label("Comfortable to").fill("18.5")
    expect(rows.locator("b").nth(1)).to_have_text("Our room")
    expect(rows.locator("small").nth(1)).to_have_text("17.5° · comfortable 16–18.5° · First floor")
    expect(rows.nth(1).locator(".entity button")).to_have_text("Bedroom temperature")
    # Order: with the keys, and by dragging.
    rows.nth(1).locator(".pl-grip").press("ArrowUp")
    expect(rows.locator("b")).to_have_text(["Our room", "Attic", "Hall"])
    expect(rows.first.locator(".pl-grip")).to_be_focused()
    last = rows.nth(2).locator(".pl-grip")
    last.scroll_into_view_if_needed()  # the mouse does not scroll by itself
    grip, top = last.bounding_box(), rows.first.bounding_box()
    page.mouse.move(grip["x"] + 10, grip["y"] + 20)
    page.mouse.down()
    page.mouse.move(grip["x"] + 10, top["y"] + 4, steps=8)
    page.mouse.up()
    expect(rows.locator("b")).to_have_text(["Hall", "Our room", "Attic"])
    assert len(asked) == 1
    # Another room has a temperature to ask for, and the one that is there already is not offered again.
    rows.nth(2).locator(".pl-out").click()
    field.get_by_role("button", name="Add a room").click()
    menu = page.locator(".entity-menu")
    expect(menu.locator(".mi .t")).to_have_text(["Attic temperature", "Shed temperature"])
    expect(menu.locator(".mh")).to_have_text(["Of a room", "Other sensors"])
    menu.locator(".mi", has_text="Shed").click()
    expect(rows.locator("b")).to_have_text(["Hall", "Our room", "Shed"])
    expect(rows.locator("small").nth(2)).to_have_text("4° · comfortable 5–26°")
    field.locator("[data-outdoor] button").click()
    menu.locator(".mi", has_text="Not on the screen").click()
    expect(field.locator("[data-outdoor] button")).to_have_text("Not on the screen")
    page.wait_for_function("() => document.querySelector('#item-status').textContent === ''")
    assert asked[1:] == [({"rooms": True}, False)] * 2
    values = page.evaluate(
        "() => ['rooms', 'outdoor'].map(n => document.querySelector(`#item-fields [name=${n}]`).value)"
    )
    lines = ["sensor.hall|Hall|Ground floor|15|21", "sensor.bed|Our room|First floor|16|18.5"]
    assert values == ["\n".join([*lines, "sensor.shed|Shed||5|26"]), ""]
    # Closing asks first, because there is work of yours in it.
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.locator("#close-editor").click()
    expect(page.locator("#editor")).to_be_visible()
    # Without any room there is nothing to keep up to date.
    for _ in range(3):
        rows.first.locator(".pl-out").click()
    expect(field.locator("[data-none]")).to_be_visible()
    expect(page.locator("#live-refresh")).to_be_disabled()
    expect(field.get_by_role("button", name="Add a room")).to_be_focused()
    assert not errors, errors


def test_rain_without_home_assistant(page, app_url):
    """The location is typed once, without leaving the editor. Buienradar's answers are faked."""
    errors, place, sent = [], {"connected": False}, []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 1280, "height": 900})

    def connect(route):
        sent.append(route.request.post_data_json)
        if "52" not in sent[-1]["location"]:
            route.fulfill(status=422, json={"detail": "Buienradar covers the Netherlands and Belgium"})
            return
        place.update(connected=True, location="52.1, 5.18")
        route.fulfill(json=place)

    def fill(route):
        asked = route.request.post_data_json
        assert asked["refresh"] == {"rain": True}
        route.fulfill(json={**asked["values"], "rain": "13:00|0.0\n13:05|3.9\n13:10|0.0"})

    page.route("**/api/sources/rain/status", lambda route: route.fulfill(json=place))
    page.route("**/api/sources/rain/connect", connect)
    page.route("**/api/home-assistant/fill", fill)
    page.goto(app_url)
    _open_editor(page, "weather")
    expect(page.locator("#item-fields [name=period] option")).to_have_text(["Rain, next 2 hours"])
    expect(page.locator("#place-missing")).to_be_visible()
    expect(page.locator("#live-options")).to_be_hidden()
    page.locator("#place-set").click()
    row = page.locator("#source-settings .source-row").filter(has_text="Rain forecast")
    expect(row.locator(".source-state")).to_have_text("No location")
    row.get_by_role("button", name="Set…").click()
    row.locator("input").fill("40.71, -74.01")
    row.get_by_role("button", name="Save").click()
    expect(row.locator(".source-msg")).to_contain_text("Netherlands and Belgium")
    row.locator("input").fill("52.10123, 5.18456")
    row.get_by_role("button", name="Save").click()
    expect(row.locator(".source-state")).to_have_text("52.1, 5.18")
    page.locator("#settings-dialog .close-settings").first.click()
    expect(page.locator("#place-missing")).to_be_hidden()
    expect(page.locator("#live-refresh")).to_be_checked()
    expect(page.locator("#live-interval")).to_have_value("15")
    page.wait_for_function("() => document.querySelector('#item-status').textContent === ''")
    page.locator("#item-form [type=submit]").click()
    expect(page.locator("#editor")).to_be_hidden()
    saved = page.evaluate("() => fetch('api/designs').then(r => r.json())")[0]
    assert (saved["name"], saved["config"]["period"]) == ("Weather · rain", "2 hours")
    assert saved["config"]["rain"].splitlines()[1] == "13:05|3.9"
    refresh = saved["source_refresh"]
    assert (refresh["rain"], refresh["enabled"], refresh["interval_minutes"]) == (True, True, 15)
    assert not errors, errors


def test_install_firmware_over_usb(page, app_url):
    """The steps on screen, with the server's answers faked: nothing here touches a real USB port."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    address = "02:00:00:00:33:9E"
    status = {"version": "0.1.1", "connected": [], "backups": [], "job": None}
    started = []

    def start(route):
        started.append(route.request.url.rsplit("/", 1)[1])
        status["job"] = {"address": address, "action": "install", "state": "running"}
        status["job"] |= {"step": "backup", "percent": 40}
        route.fulfill(status=202, json=status["job"])

    page.route("**/api/firmware", lambda route: route.fulfill(json=status))
    page.route("**/api/firmware/**/install", start)
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    status["backups"] = [{"address": address, "made_at": None, "unfinished": True}]
    page.evaluate("async () => (await import('/ui/add-screen.js')).openScreenDialog()")
    page.locator("#fw-unfinished").get_by_role("button", name="Continue").click()
    go = page.locator("#fw-go")
    expect(page.locator("#fw-message")).to_have_text("Waiting for the frame on USB…")
    expect(go).to_be_disabled()
    status["connected"] = [address]
    expect(go).to_be_enabled()
    go.click()
    expect(page.locator("#fw-percent")).to_have_text("40%")
    expect(go).to_be_hidden()
    expect(page.locator("#screen-back")).to_be_hidden()
    page.keyboard.press("Escape")  # the work goes on; opening the dialog again shows it
    page.evaluate("async () => (await import('/ui/add-screen.js')).openScreenDialog()")
    expect(page.locator("#fw-message")).to_be_visible()  # before that it holds the old text
    expect(page.locator("#fw-message")).to_have_text("Making a backup…")
    status["job"] = {**status["job"], "state": "done", "step": "verify", "percent": 100}
    status["backups"][0]["unfinished"] = False
    expect(page.locator("#connect-title")).to_have_text("picpak-33:9E has new firmware")
    rows = [
        {"address": address, "name": "picpak-33:9E", "kind": "studio", "rssi": -60, "already_added": False}
    ]
    page.route("**/api/devices/discovered", lambda route: route.fulfill(json=rows))
    # Straight to the code of this frame: no list, no extra press.
    expect(page.locator("#wifi-code")).to_be_focused()
    expect(page.locator("#wifi-found")).to_contain_text("The new firmware is on it")
    expect(page.locator("#flow-step")).to_have_text("Step 3 of 5 · Wi-Fi")
    assert started == ["install"]
    assert not errors, errors


def test_a_new_frame_shows_itself(page, app_url):
    """Home and Screens name a frame nearby; its button goes straight to the next step for that frame."""
    errors, asked = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 375, "height": 812})
    address = "02:00:00:00:33:9E"
    frame = {"address": address, "name": "picpak-33:9E", "kind": "frame", "rssi": -67, "already_added": False}
    rows = [frame, {**frame, "address": "02:00:00:00:00:01", "name": "Old one", "already_added": True}]
    identity = {"kind": "frame", "hw_version": "v0.0.1", "sw_version": "1.1.26", "serial": "D6AB12R"}
    identity |= {"case_color": "red", "suggested_name": "picpak-red-33:9E", "device_info": {}}
    page.route("**/api/devices/discovered", lambda route: route.fulfill(json=rows))

    def identify(route):
        asked.append(route.request.url)
        route.fulfill(json=identity)

    page.route("**/api/devices/discovered/*/identify", identify)
    page.goto(app_url)
    found = page.locator("#page-dash .nearby-found")
    expect(found).to_contain_text("picpak-33:9E")
    expect(found).to_contain_text("Found nearby · Good signal")
    expect(found).not_to_contain_text("Old one")
    assert not asked  # only looking does not connect to the frame
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    page.locator(".tabbar [data-page=home]").click()
    page.locator("#page-home .nearby-found").get_by_role("button", name="Add picpak-33:9E").click()
    expect(page.locator("#choice-found")).to_contain_text("Red case")
    page.locator(".fw-choice", has=page.locator("[value=original]")).click()
    page.locator("#screen-next").click()
    expect(page.locator("#screen-name")).to_have_value("picpak-red-33:9E")
    expect(page.locator("#screen-colors input[value=red]")).to_be_checked()
    # The frame says its colour, so it is shown and not asked.
    expect(page.locator("#setup-found")).to_contain_text("Red case")
    expect(page.locator("#screen-colors-field")).to_be_hidden()
    assert len(asked) == 1
    # With new firmware the same frame asks for the next step.
    frame["kind"] = "studio"
    page.locator("#screen-dialog .close-screen").first.click()
    page.locator("#page-home .nearby-found").get_by_role("button", name="Set up picpak-33:9E").click()
    expect(page.locator("#wifi-code")).to_be_visible()
    page.locator("#screen-dialog .close-screen").first.click()
    page.locator("#page-home .nearby-found").get_by_role("button", name="Not now").click()
    expect(page.locator("#page-home .nearby-found")).to_be_hidden()
    page.reload()
    expect(page.locator("#screen-list .device").first).to_be_visible()
    page.wait_for_timeout(500)
    expect(page.locator("#page-home .nearby-found")).to_be_hidden()
    # The ordinary button still opens the whole list.
    page.locator("#screen-list .add-screen").click()
    expect(page.locator("#pick-lead")).to_be_visible()
    assert not errors, errors


def test_add_screen_asks_one_thing_at_a_time(page, app_url):
    """A stock frame: first which firmware, then its name, then what it shows. Going back keeps the answers."""
    errors, added = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 375, "height": 812})
    address = "02:00:00:00:33:9E"
    frame = {"address": address, "name": "picpak-33:9E", "kind": "frame", "rssi": -67, "already_added": False}
    identity = {"kind": "frame", "hw_version": "v0.0.1", "sw_version": "1.1.26", "battery_percent": 87}
    identity |= {"case_color": "red", "suggested_name": "picpak-red-33:9E", "device_info": {}}
    page.route("**/api/devices/discovered", lambda route: route.fulfill(json=[frame]))
    page.route("**/api/devices/discovered/*/identify", lambda route: route.fulfill(json=identity))

    def devices(route):
        if route.request.method != "POST":
            route.fallback()
            return
        added.append(route.request.post_data_json)
        route.fulfill(status=409, json={"detail": "Only a test."})

    page.route("**/api/devices", devices)
    page.goto(app_url)
    page.locator("#page-dash .nearby-found").get_by_role("button", name="Add picpak-33:9E").click()
    step, go, back = page.locator("#flow-step"), page.locator("#screen-next"), page.locator("#screen-back")
    expect(step).to_have_text("Step 1 · Firmware")
    expect(page.locator("#screen-name")).to_be_hidden()
    assert page.locator("input[name=firmware]:checked").count() == 0  # it is up to you
    go.click()
    expect(page.locator("#screen-status")).to_have_text("Choose one of the two.")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    own = page.locator(".fw-choice", has=page.locator("[value=own]"))
    own.click()
    go.click()
    expect(step).to_have_text("Step 2 of 5 · Install")
    expect(page.locator("#fw-message")).to_have_text("Battery 87%, enough to install.")
    back.click()
    expect(own.locator("input")).to_be_checked()

    page.locator(".fw-choice", has=page.locator("[value=original]")).click()
    go.click()
    expect(step).to_have_text("Step 2 of 3 · Name and place")
    page.locator("#screen-name").fill(" ")
    go.click()
    expect(page.locator("#screen-status")).to_have_text("Give the screen a name.")
    page.locator("#screen-name").fill("Kids")
    page.locator("#screen-name").press("Enter")
    expect(step).to_have_text("Step 3 of 3 · First content")
    expect(go).to_have_text("Finish")
    expect(page.locator("#content-hint")).to_be_visible()
    back.click()
    expect(page.locator("#screen-name")).to_have_value("Kids")
    assert not added
    go.click()
    go.click()
    expect(page.locator("#screen-status")).to_have_text("Only a test.")
    assert [(a["name"], a["case_color"], a["discovery_token"]) for a in added] == [("Kids", "red", address)]
    back.click()
    back.click()
    back.click()
    expect(page.locator("#pick-lead")).to_be_visible()
    expect(step).to_be_hidden()
    assert not errors, errors


def test_a_frame_with_a_low_battery_is_charged_first(page, app_url):
    """The window says so before anything starts, and checks again after charging."""
    errors, installs = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    address = "02:00:00:00:33:9E"
    frame = {"address": address, "name": "picpak-33:9E", "kind": "frame", "rssi": -67, "already_added": False}
    identity = {"kind": "frame", "hw_version": "v0.0.1", "sw_version": "1.1.26", "battery_percent": 25}
    identity |= {"case_color": "red", "suggested_name": "picpak-red-33:9E", "device_info": {}}
    out_of_reach = []
    page.route("**/api/devices/discovered", lambda route: route.fulfill(json=[frame]))

    def identify(route):
        if out_of_reach:
            route.fulfill(status=502, json={"detail": out_of_reach.pop()})
        else:
            route.fulfill(json=identity)

    page.route("**/api/devices/discovered/*/identify", identify)
    page.route("**/api/firmware/02*/bluetooth", lambda route: installs.append(route.request.url))
    page.goto(app_url)
    page.locator("#page-dash .nearby-found").get_by_role("button", name="Add picpak-33:9E").click()
    page.locator(".fw-choice", has=page.locator("[value=own]")).click()
    page.locator("#screen-next").click()
    message, go = page.locator("#fw-message"), page.locator("#fw-go")
    low = "Charge this frame first. It has 25% battery and needs at least 40%."
    expect(message).to_have_text(low)
    expect(go).to_have_text("Check battery again")
    expect(page.locator("#fw-usb")).to_be_visible()
    out_of_reach.append("The frame is not in reach.")
    go.click()
    expect(message).to_have_text("The frame is not in reach.")
    go.click()
    expect(message).to_have_text(low)
    identity["battery_percent"] = 40
    go.click()
    expect(message).to_have_text("Battery 40%, enough to install.")
    expect(go).to_have_text("Install over Bluetooth")
    assert not installs
    assert not errors, errors


def test_install_firmware_over_bluetooth(page, app_url):
    """The steps on screen, with Home Assistant's answers faked."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    address = "02:00:00:00:33:9E"
    job = {"address": address, "state": "connecting", "percent": 0, "message": None}
    answers = [
        {"status": 409, "json": {"detail": "The frame is not in reach."}},
        {"status": 202, "json": {"job": job}},
    ]
    page.route("**/api/firmware/bluetooth", lambda route: route.fulfill(json={"job": job}))
    page.route("**/api/firmware/02*/bluetooth", lambda route: route.fulfill(**answers.pop(0)))
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.evaluate("async () => (await import('/ui/add-screen.js')).openScreenDialog()")
    page.evaluate("async a => (await import('/ui/add-screen.js')).openBluetooth(a)", address)
    go = page.locator("#fw-go")
    expect(page.locator("#fw-how-ble")).to_be_visible()
    expect(page.locator("#fw-how-usb")).to_be_hidden()
    expect(page.locator("#fw-message")).to_have_text("The frame needs at least 40% battery.")
    go.click()
    expect(page.locator("#fw-message")).to_have_text("The frame is not in reach.")
    expect(go).to_have_text("Try again")
    go.click()
    expect(page.locator("#fw-message")).to_have_text("Connecting to the frame…")
    expect(page.locator("#screen-back")).to_be_hidden()
    job |= {"state": "sending", "percent": 40}
    expect(page.locator("#fw-percent")).to_have_text("40%")
    job |= {"state": "done", "percent": 100}
    expect(page.locator("#connect-title")).to_have_text("picpak-33:9E has new firmware")
    rows = [
        {"address": address, "name": "picpak-33:9E", "kind": "studio", "rssi": -60, "already_added": False}
    ]
    page.route("**/api/devices/discovered", lambda route: route.fulfill(json=rows))
    # Straight to the code of this frame: no list, no extra press.
    expect(page.locator("#wifi-code")).to_be_focused()
    expect(page.locator("#wifi-found")).to_contain_text("The new firmware is on it")
    expect(page.locator("#flow-step")).to_have_text("Step 3 of 5 · Wi-Fi")
    page.evaluate("async a => (await import('/ui/add-screen.js')).openBluetooth(a)", address)
    page.get_by_role("button", name="Use a USB cable instead").click()
    expect(page.locator("#fw-how-usb")).to_be_visible()
    expect(page.locator("#fw-how-ble")).to_be_hidden()
    assert not errors, errors


def test_install_on_several_frames(page, app_url):
    """Tick the frames, follow each of them, and go on with one that is ready."""
    errors, started = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 375, "height": 812})
    batteries = {"02:00:00:00:00:01": 87, "02:00:00:00:00:02": 64, "02:00:00:00:00:03": 25}
    batteries["02:00:00:00:00:04"] = 90
    rows = [
        {"address": a, "name": f"picpak-{a[-5:]}", "kind": "frame", "rssi": -60, "already_added": False}
        for a in batteries
    ]
    jobs = []

    def identify(route):
        address = unquote(route.request.url).split("/")[-2]
        identity = {"kind": "frame", "hw_version": "v0.0.1", "sw_version": "1.1.26", "device_info": {}}
        identity |= {"battery_percent": batteries[address], "case_color": "red"}
        route.fulfill(json=identity)

    def install(route):
        address = unquote(route.request.url).split("/")[-2]
        started.append(address)
        if address.endswith("04"):
            route.fulfill(status=409, json={"detail": "The frame is not in reach."})
            return
        jobs.append({"address": address, "state": "connecting", "percent": 0, "message": None})
        route.fulfill(status=202, json={"job": jobs[-1]})

    page.route("**/api/info", lambda r: r.fulfill(json=r.fetch().json() | {"mode": "ha_app"}))
    page.route("**/api/home-assistant/areas", lambda r: r.fulfill(json=[]))
    page.route("**/api/devices/discovered", lambda r: r.fulfill(json=rows))
    page.route("**/api/devices/discovered/*/identify", identify)
    page.route(
        "**/api/firmware/bluetooth",
        lambda r: r.fulfill(json={"job": jobs[-1] if jobs else None, "jobs": jobs}),
    )
    page.route("**/api/firmware/02*/bluetooth", install)
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.evaluate("async () => (await import('/ui/add-screen.js')).openScreenDialog()")
    page.locator("#several-open").click()
    go, frames = page.locator("#screen-next"), page.locator("#several-list .flow-row")
    expect(frames).to_have_count(4)
    expect(go).to_be_disabled()
    expect(frames.nth(3)).to_contain_text("Battery 90%")
    expect(frames.nth(2)).to_contain_text("Charge this frame first. It has 25% battery")
    expect(frames.nth(2).locator("input")).to_be_disabled()
    for n in (0, 1, 3):
        frames.nth(n).locator("input").check()
    expect(go).to_have_text("Install on 3 frames")
    assert not started
    go.click()
    expect(frames.nth(0)).to_contain_text("Connecting to the frame…")
    expect(frames.nth(3)).to_contain_text("The frame is not in reach.")
    expect(frames.nth(3).locator("input")).to_be_enabled()
    assert started == [a for a in batteries if not a.endswith("03")]
    jobs[0] |= {"state": "sending", "percent": 40}
    jobs[1] |= {"state": "button"}
    expect(frames.nth(0)).to_contain_text("Sending the firmware… 40%")
    expect(frames.nth(1)).to_contain_text("Hold its round button for about 3 seconds")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    # Closed and opened again: straight back to these frames.
    page.locator("#screen-dialog .close-screen").first.click()
    page.locator("#page-dash .nearby-found").get_by_role("button", name="View picpak-00:01").click()
    expect(frames.nth(0)).to_contain_text("40%")
    jobs[0] |= {"state": "done", "percent": 100}
    rows[0]["kind"] = "studio"
    page.get_by_role("button", name="Set up picpak-00:01").click()
    expect(page.locator("#wifi-code")).to_be_focused()
    # Back leads to these frames, and once more to the list, which still knows about the other one.
    page.locator("#screen-back").click()
    expect(frames.nth(1)).to_contain_text("Hold its round button")
    page.locator("#screen-back").click()
    expect(page.locator("#fw-unfinished")).to_contain_text("On 1 frame")
    page.locator("#fw-unfinished").get_by_role("button", name="View").click()
    expect(frames.nth(1)).to_contain_text("Hold its round button")

    # Installed again, with its screen still in the app: it only has to go back on Wi-Fi.
    def join(route):
        code_only = set(route.request.post_data_json) == {"code"}
        networks = {"networks": [{"ssid": "Home", "rssi": -50, "open": True}]}
        route.fulfill(json=networks if code_only else {"connected": True})

    page.route("**/api/devices/discovered/*/wifi", join)
    rows[0]["already_added"] = True
    page.locator("#screen-back").click()
    page.locator("#fw-unfinished").get_by_role("button", name="View").click()
    expect(frames.nth(0)).to_contain_text("Installed. Now connect it to your Wi-Fi.")
    page.get_by_role("button", name="Set up picpak-00:01").click()
    page.locator("#wifi-code").fill("123456")
    go.click()
    expect(page.locator("#wifi-ssid")).to_be_visible()
    rows.pop(0)
    go.click()
    expect(page.locator("#toast")).to_contain_text("shows its content again")
    expect(frames.nth(0)).to_contain_text("Hold its round button")
    assert not errors, errors


def test_several_new_frames_are_added_in_one_go(page, app_url):
    """One message for all of them. Every frame returns to the overview, and the last one closes it."""
    errors, added = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 375, "height": 812})
    code, stock = "02:00:00:00:FE:3A", "02:00:00:00:19:5A"
    identity = {"kind": "frame", "hw_version": "v0.0.1", "sw_version": "1.1.26", "device_info": {}}
    identity |= {"battery_percent": 87, "case_color": "red", "suggested_name": "picpak-red-33:9E"}
    on_wifi = {"kind": "wifi", "sw_version": "0.1.4", "case_color": "black", "device_info": {}}
    rows = [
        {"address": code, "name": "picpak-FE:3A", "kind": "studio", "rssi": -67, "already_added": False},
        {"address": stock, "name": "picpak-19:5A", "kind": "frame", "rssi": -60, "already_added": False},
    ]

    def devices(route):
        if route.request.method != "POST":
            route.fallback()
            return
        body = route.request.post_data_json
        added.append(body["name"])
        rows[:] = [r for r in rows if r["address"] != body["discovery_token"]]
        simulated = {"kind": "simulator", "name": body["name"], "case_color": "black", "panel": "picpak_42"}
        route.fulfill(response=route.fetch(post_data=simulated))

    page.route("**/api/devices/discovered", lambda r: r.fulfill(json=rows))
    page.route("**/api/devices/discovered/*/identify", lambda r: r.fulfill(json=identity))
    page.route("**/api/devices/*/send-frame", lambda r: r.fulfill(json={}))
    page.route("**/api/firmware/bluetooth", lambda r: r.fulfill(json={"job": None, "jobs": []}))
    page.route("**/api/devices", devices)
    page.goto(app_url)
    box = page.locator("#page-dash .nearby-found")
    expect(box).to_contain_text("2 PicPaks found")
    expect(box).to_contain_text("picpak-FE:3A · picpak-19:5A")
    expect(box.locator(".flow-row")).to_have_count(1)
    box.get_by_role("button", name="Start adding").click()
    frames = page.locator("#several-list .flow-row")
    expect(frames).to_have_count(2)
    expect(frames.nth(0)).to_contain_text("Battery 87%")
    expect(frames.nth(1)).to_contain_text("Ready to connect to Wi-Fi.")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    frames.nth(1).get_by_role("button", name="Set up picpak-FE:3A").click()
    expect(page.locator("#wifi-code")).to_be_focused()
    page.locator("#screen-back").click()
    expect(frames).to_have_count(2)

    # One keeps its original firmware.
    frames.nth(0).get_by_role("button", name="Add picpak-19:5A").click()
    page.locator(".fw-choice", has=page.locator("[value=original]")).click()
    go = page.locator("#screen-next")
    go.click()
    page.locator("#screen-name").fill("Kitchen")
    go.click()
    go.click()
    expect(frames).to_have_count(1)
    # The other is on Wi-Fi by now.
    rows[:] = [
        {
            "address": "wifi:" + code,
            "name": "picpak-FE:3A",
            "kind": "wifi",
            "rssi": -60,
            "already_added": False,
        }
        | {"identity": on_wifi}
    ]
    page.get_by_role("button", name="Add picpak-FE:3A").click()
    page.locator("#screen-name").fill("Hall")
    go.click()
    go.click()
    expect(page.locator("#screen-dialog")).to_be_hidden()
    assert added == ["Kitchen", "Hall"]
    assert not errors, errors


def test_update_firmware_over_wifi(page, app_url):
    """The button on Home and on the screen's page, waiting, cancelling and what went wrong."""
    errors, asked = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    update = {"version": "0.1.9", "how": "wifi", "state": None, "problem": None, "charge_first": False}

    def devices(route):
        rows = route.fetch().json()
        rows[0] |= {
            "firmware": {"mode": "wifi", "version": "0.1.5"},
            "update": dict(update),
            "removing": False,
        }
        rows[0] |= {"battery_percent": 80, "available": True}
        route.fulfill(json=rows)

    def ask(route):
        asked.append(route.request.method)
        update.update(state="waiting" if route.request.method == "POST" else None, problem=None)
        route.fulfill(json=update)

    page.route("**/api/devices", devices)
    page.route("**/api/devices/*/firmware-update", ask)
    page.goto(app_url)
    row = page.locator(".att-row", has_text="Firmware 0.1.9 for")
    row.get_by_role("button", name="Update").click()
    expect(row).to_have_count(0)
    page.goto(app_url + "/#/screens")
    page.reload()
    screen = page.evaluate("fetch('api/devices').then(r => r.json()).then(d => d[0].id)")
    page.goto(f"{app_url}/#/screens/{screen}")
    note = page.locator(".sdp-update")
    expect(note).to_contain_text("fetches it at its next check-in")
    note.get_by_role("button", name="Cancel").click()
    expect(note).to_contain_text("This frame has 0.1.5")
    note.get_by_role("button", name="Update firmware").click()
    expect(note).to_contain_text("fetches it at its next check-in")
    assert asked == ["POST", "DELETE", "POST"]
    for change, text in (
        ({"state": "installing", "progress": 40}, "takes a few minutes"),
        ({"progress": None}, "stopped halfway"),
        ({"state": "failed", "problem": "Nothing <b>changed</b>."}, "Nothing <b>changed</b>."),
        ({"state": None, "charge_first": True}, "at least 40%"),
        ({"how": "again"}, "Install it once more"),
    ):
        update.update(change)
        page.reload()
        expect(note).to_contain_text(text)
    expect(note.get_by_role("button")).to_have_count(0)
    assert not errors


def test_an_open_page_follows_the_frame(page, app_url):
    """Nobody reloads the page while a frame updates, so what it says has to change by itself."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    row = {
        "update": {"version": "0.1.9", "how": "wifi", "state": "waiting", "problem": None}
        | {"charge_first": False, "progress": None},
        "firmware": {"mode": "wifi", "version": "0.1.5"},
        "battery_percent": 80,
        "last_seen": "2026-12-31T09:00:00+00:00",
        "next_checkin": "2099-01-01T10:30:00+00:00",
        "waiting_for_checkin": True,
    }

    def devices(route):
        rows = route.fetch().json()
        rows[0] |= row
        route.fulfill(json=rows)

    page.route("**/api/devices", devices)
    page.clock.install(time=datetime(2026, 12, 31, 9, 30, tzinfo=timezone.utc))  # the day of its check-ins
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    screen = page.evaluate("fetch('api/devices').then(r => r.json()).then(d => d[0].id)")
    page.evaluate(f"location.hash = '#/screens/{screen}'")
    note = page.locator(".sdp-update")
    expect(note).to_contain_text("fetches it at its next check-in")

    expect(page.locator(".sdp-meta")).to_contain_text("next at")

    # It checked in: the page says so within seconds, and the button with the focus keeps it.
    page.get_by_role("button", name="Identify").focus()
    row["update"] |= {"progress": 0}
    page.clock.run_for(6000)
    expect(note).to_contain_text("Installing firmware 0.1.9.")
    expect(note.get_by_role("button")).to_have_count(0)
    expect(page.get_by_role("button", name="Identify")).to_be_focused()
    expect(page.locator("#screen-detail")).to_contain_text("gets this after its firmware update")
    expect(page.locator("#screen-detail")).not_to_contain_text("Tap its button")
    expect(page.locator(".sdp-meta")).not_to_contain_text("next at")
    row["update"] |= {"state": "installing", "progress": 40}
    page.clock.run_for(6000)
    expect(note).to_contain_text("40%")
    expect(note.get_by_role("progressbar")).to_have_attribute("value", "40")
    row["update"] |= {"progress": 100}
    page.clock.run_for(6000)
    expect(note).to_contain_text("restarts by itself")

    # An open menu stays; the page follows once it is closed.
    page.get_by_role("button", name=re.compile("^More for")).click()
    row |= {"update": None, "firmware": {"mode": "wifi", "version": "0.1.9"}}
    page.clock.run_for(6000)
    expect(page.locator(".menu")).to_be_visible()
    expect(note).to_be_visible()
    page.keyboard.press("Escape")
    page.clock.run_for(31000)
    expect(note).to_have_count(0)
    expect(page.locator("#screen-detail")).to_contain_text("E-Ink Studio 0.1.9")

    # A form keeps what is in it, while the line above it follows.
    page.get_by_role("tab", name="Display").click()
    form = page.locator("#screen-detail form")
    form.evaluate("form => { form.mark = true; }")
    row["last_seen"] = "2026-12-31T10:15:00+00:00"
    minutes = page.evaluate("new Date('2026-12-31T10:15:00Z').getMinutes()")
    page.clock.run_for(31000)
    # On a later day than that the page names the day first, as in "checked in at yesterday 11:15".
    expect(page.locator(".sdp-meta")).to_contain_text(re.compile(rf"checked in at [^·]*\d\d:{minutes:02d}"))
    assert form.evaluate("form => form.mark === true")

    # Home follows too.
    page.evaluate("location.hash = '#/home'")
    page.locator("[data-page=dash]").first.click()
    row["update"] = {"version": "0.2.0", "how": "wifi", "state": "failed", "problem": "Nothing changed."}
    page.clock.run_for(31000)
    expect(page.locator(".att-row", has_text="was not updated")).to_be_visible()
    assert not errors


def test_photos_in_16_shades(page, app_url):
    """Only a frame that can draw them gets the setting, and its page tells which of the two images it shows."""
    errors, saved, previews = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda r: previews.append(r.url) if "/preview?updated=" in r.url else None)
    frame = {"photo16": False, "photo16_stopped": False, "photo16_shown": False}

    def devices(route):
        rows = route.fetch().json()
        rows[0] |= {"firmware": {"mode": "wifi", "version": "0.1.14"}, **frame}
        rows[0] |= {"updated_at": "2026-12-30T12:00:00+00:00"}
        route.fulfill(json=rows)

    def settings(route):
        saved.append(route.request.post_data_json["photo16"])
        route.fallback()

    page.route("**/api/devices", devices)
    page.route("**/api/devices/*/settings", settings)
    page.goto(app_url)
    screen = page.evaluate("fetch('api/devices').then(r => r.json()).then(d => d[0].id)")

    def open_display():
        page.goto(f"{app_url}/#/screens/{screen}/display")
        page.reload()
        expect(page.locator("#screen-detail [name=rotate_180]")).to_be_visible()

    choice = page.locator("#screen-detail").get_by_label("Photos in 16 shades (experimental)")
    open_display()
    expect(choice).to_have_count(0)
    frame["photo16"] = True
    open_display()
    expect(choice).not_to_be_checked()
    choice.check()
    page.locator("#screen-detail").get_by_role("button", name="Save").click()
    expect(page.locator("#toast")).to_contain_text("aved")
    assert saved == [True]
    open_display()
    expect(choice).to_be_checked()
    frame["photo16_stopped"] = True
    open_display()
    expect(page.locator("#screen-detail")).to_contain_text("uses four colours again")

    page.goto(f"{app_url}/#/screens/{screen}")
    page.reload()
    caption = page.locator("#screen-detail .sdp-cap")
    expect(caption).to_have_text("As on the panel · 4 colours, dithered")
    assert not any("photo16" in url for url in previews)
    frame["photo16_shown"] = True
    page.reload()
    expect(caption).to_have_text("As on the panel · 16 shades, dithered")
    page.wait_for_function("performance.getEntriesByType('resource').some(e => e.name.includes('photo16=1'))")
    assert not errors


def test_the_child_lock(page, app_url):
    """Only a frame that can do it gets a switch that works, and its picture is fetched again with the border."""
    errors, saved = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    frame = {"child_lock": False, "child_lock_shown": False}

    def devices(route):
        rows = route.fetch().json()
        rows[0] |= {"firmware": {"mode": "wifi", "version": "0.1.16"}, "double_press": True, **frame}
        rows[0] |= {"updated_at": "2026-12-31T12:00:00+00:00"}
        route.fulfill(json=rows)

    def settings(route):
        saved.append(route.request.post_data_json["child_lock"])
        route.fallback()

    page.route("**/api/devices", devices)
    page.route("**/api/devices/*/settings", settings)
    page.goto(app_url)
    screen = page.evaluate("fetch('api/devices').then(r => r.json()).then(d => d[0].id)")
    detail = page.locator("#screen-detail")
    lock = detail.get_by_label("Lock this button for children")

    def open_button():
        page.goto(f"{app_url}/#/screens/{screen}/button")
        page.reload()
        expect(lock).to_be_visible()

    open_button()
    expect(lock).to_be_disabled()
    expect(detail).to_contain_text("Needs newer firmware on this frame.")
    frame["child_lock"] = True
    open_button()
    expect(lock).not_to_be_checked()
    expect(detail).to_contain_text("A thin yellow border on the screen shows that the lock is on.")
    lock.check()
    detail.get_by_role("button", name="Save").click()
    expect(page.locator("#toast")).to_contain_text("aved")
    assert saved == [True]
    frame["child_lock_shown"] = True
    open_button()
    expect(lock).to_be_checked()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    page.goto(f"{app_url}/#/screens/{screen}")
    page.reload()
    expect(page.locator("#screen-detail .sdp-panel img")).to_have_attribute("src", re.compile("&lock=1$"))
    frame["child_lock"] = False  # it went back to older firmware: turning it off still works
    open_button()
    lock.uncheck()
    detail.get_by_role("button", name="Save").click()
    expect(page.locator("#toast")).to_contain_text("aved")
    assert saved == [True, False]
    assert not errors


def test_update_all_frames(page, app_url):
    """One button for every frame that can update now, on Home and on Screens; the others say what they need."""
    errors, asked = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    base = {"version": "0.1.9", "how": "wifi", "state": None, "problem": None, "charge_first": False}
    updates = [dict(base), dict(base), {**base, "charge_first": True}, {**base, "how": "again"}]

    def devices(route):
        rows = route.fetch().json()
        for row, name, update in zip(rows, ("One", "Two", "Low", "Old"), updates):
            row |= {"name": name, "update": dict(update), "removing": False, "available": True}
        route.fulfill(json=rows)

    def ask(route):
        asked.append(route.request.method)
        ready = [u for u in updates if u["how"] == "wifi" and not u["state"] and not u["charge_first"]]
        for update in ready:
            update["state"] = "waiting"
        route.fulfill(json={"asked": ["x"] * len(ready)})

    page.route("**/api/devices", devices)
    page.route("**/api/firmware-updates", ask)
    page.goto(app_url)
    row = page.locator(".att-row", has_text="Firmware 0.1.9 for 2 frames")
    expect(row.get_by_role("button", name="Update all")).to_be_visible()
    expect(page.locator(".att-row", has_text="Firmware 0.1.9 for One")).to_have_count(0)
    page.evaluate("location.hash = '#/screens'")
    note = page.locator("#frame-updates")
    expect(note).to_contain_text("Ready to update: One and Two.")
    expect(note).to_contain_text("Charge to at least 40% first: Low.")
    expect(note).to_contain_text("one more installation by hand: Old.")
    note.get_by_role("button", name="Update 2 frames").click()
    expect(note).to_contain_text("Starts at the next check-in: One and Two.")
    expect(note.get_by_role("button")).to_have_count(0)
    expect(page.locator("#toast")).to_contain_text("2 frames will update at the next check-in.")
    assert asked == ["POST"]
    updates[0]["progress"] = 0
    page.reload()
    expect(note).to_contain_text("Installing now: One.")
    expect(note).to_contain_text("Starts at the next check-in: Two.")
    assert not errors


def test_an_item_shows_its_colours_without_and_with(page, app_url):
    """A new item starts true to the panel; the editor shows it without and with, for both screen shapes."""
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.evaluate(
        """async () => { const body = new FormData(); body.append("name", "Colours"); body.append("template_id", "text");
          body.append("values", JSON.stringify({ title: "Hello" }));
          const item = await (await fetch("api/designs/template", { method: "POST", body })).json();
          await (await import('/ui/editor.js')).openItemEditor(item); }"""
    )
    expect(page.locator('[data-item-style="measured"]')).to_have_attribute("aria-checked", "true")
    expect(page.locator("#item-compare-view")).to_be_hidden()
    page.locator("#item-compare").click()
    without, corrected = (page.locator(f'[data-item-compare="{side}"]') for side in ("without", "with"))
    expect(without).to_have_js_property("naturalWidth", 400)
    expect(corrected).to_have_js_property("naturalWidth", 400)
    expect(page.locator("#item-compare-name")).to_have_text("With: true to the panel")
    page.locator('#preview-shape [data-shape="portrait"]').click()
    expect(corrected).to_have_js_property("naturalWidth", 300)
    page.locator('[data-item-style="better"]').click()
    expect(page.locator("#item-compare-name")).to_have_text("With: richer colours")


@pytest.mark.parametrize("width", [1280, 375])
def test_a_photo_item_from_an_icloud_album(page, app_url, tmp_path, width):
    """The link makes one photo item; its order and pace are in the editor. Apple itself is not asked here."""
    import io
    import json

    from PIL import Image

    errors, asked = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": width, "height": 812})
    buffer = io.BytesIO()
    Image.linear_gradient("L").resize((800, 600)).convert("RGB").save(buffer, format="JPEG")
    photo = {"name": "p.jpg", "mimeType": "image/jpeg", "buffer": buffer.getvalue()}

    def add(route):
        asked.append(route.request.post_data_json)
        if len(asked) == 1:
            route.fulfill(status=422, json={"detail": "This album is only for invited people."})
            return
        item = page.request.post(
            app_url + "/api/designs", multipart={"name": "Holiday", "file": photo}
        ).json()
        item["album"] = {"order": "shuffle", "interval_minutes": 360, "title": "Holiday", "count": 12}
        item["source_refresh_attempt_at"] = (
            datetime.now().astimezone().isoformat()
        )  # not due: Apple is not asked
        (tmp_path / "designs" / item["id"] / "design.json").write_text(json.dumps(item))
        (tmp_path / "designs" / item["id"] / "album.json").write_text(json.dumps({"link": link}))
        route.fulfill(status=201, json=item)

    def following(route):
        asked.append("next")
        item = page.request.get(route.request.url.replace("/next", "").replace("albums", "designs")).json()
        route.fulfill(json=item)

    page.route("**/api/albums", add)
    page.route("**/api/albums/*/next", following)

    def change(route):
        body = route.request.post_data_json
        if "link" not in body:
            return route.fallback()
        asked.append(body)
        folder = tmp_path / "designs" / route.request.url.split("/")[-1]
        item = json.loads((folder / "design.json").read_text())
        item["name"], item["album"] = "Garden", {**item["album"], "title": "Garden", "count": 5}
        (folder / "design.json").write_text(json.dumps(item))
        route.fulfill(json=item)

    page.route(re.compile(r"/api/albums/[0-9a-f]{32}$"), change)
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    if width < 500:
        page.locator(".tabbar .tab-add").click()
        page.locator("#add-sheet").get_by_role("button", name="iCloud shared album").click()
    else:
        page.evaluate("location.hash = '#/add'")
        page.locator("#page-add").get_by_role("button", name="iCloud shared album").click()
    form = page.locator("#album-dialog")
    link = "https://photos.icloud.com/shared/album/08cAbCdEfGhIjKlMnOp-QrS_t"
    form.locator("#album-link").fill(link)
    form.locator("#album-interval").select_option("360", force=True)
    form.get_by_role("button", name="Add album").click()
    expect(form.locator("#album-status")).to_have_text("This album is only for invited people.")
    form.get_by_role("button", name="Add album").click()
    expect(form).to_be_hidden()
    assert asked[1] == {"link": link, "name": None, "order": "shuffle", "interval_minutes": 360}
    place = page.locator("#place-dialog")
    expect(place).to_contain_text("Holiday")
    place.get_by_role("button", name="Keep in library").click()
    page.evaluate("location.hash = '#/library'")
    card = page.locator("#library-items .item", has_text="Holiday")
    expect(card).to_contain_text("Live")
    card.get_by_role("button", name="Edit Holiday").click()
    options = page.locator("#album-options")
    expect(options).to_contain_text("12 photos in “Holiday”")
    expect(options.locator("#item-album-interval")).to_have_value("360")
    options.locator("#item-album-order").select_option("newest", force=True)
    options.get_by_role("button", name="Show the next photo now").click()
    expect(page.locator("#item-status")).to_have_text("There is no other photo to show.")
    options.locator("#item-album-interval").select_option("60", force=True)
    expect(options.get_by_role("button", name="Use this album")).to_be_hidden()
    options.locator("#item-album-link").fill(link + "x")
    options.get_by_role("button", name="Use this album").click()
    expect(options).to_contain_text("5 photos in “Garden”")
    expect(page.locator("#item-name")).to_have_value("Garden")
    expect(options.locator("#item-album-link")).to_have_value("")
    assert asked.pop() == {"order": "newest", "interval_minutes": 60, "link": link + "x"}
    options.locator("#item-album-interval").select_option("60", force=True)
    page.locator("#editor button[type=submit]").click()
    expect(page.locator("#editor")).to_be_hidden()
    saved = next(d for d in page.request.get(app_url + "/api/designs").json() if d.get("album"))
    assert (saved["album"]["order"], saved["album"]["interval_minutes"]) == ("newest", 60)
    assert asked[2:] == ["next"]
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors


def test_how_a_frame_connects(page, app_url):
    """Bluetooth is a choice only on a frame that can do it, inside Home Assistant."""
    errors, saved = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    extra = {"bluetooth": False, "firmware": {"mode": "wifi", "version": "0.1.5"}}

    def devices(route):
        rows = route.fetch().json()
        row = next(d for d in rows if d["id"] == "simulator")
        row |= extra | {"name": "Wall", "rssi": -71, "last_link": "bluetooth"}
        row["settings"]["connection"] = "ble_wifi"
        route.fulfill(json=rows)

    def settings(route):
        saved.append(route.request.post_data_json["connection"])
        route.fulfill(json={})

    page.route("**/api/info", lambda r: r.fulfill(json=r.fetch().json() | {"mode": "ha_app"}))
    page.route("**/api/devices", devices)
    page.route("**/api/devices/*/settings", settings)

    page.goto(app_url + "/#/screens/simulator/display")
    choice = page.locator('#screen-detail select[name="connection"]')
    expect(choice.locator("option")).to_have_text(["Wi-Fi"])
    expect(page.locator("body")).to_contain_text("needs newer firmware on this frame")
    extra.update(bluetooth=True, firmware={"mode": "wifi", "version": "0.1.6"})
    page.reload()
    expect(choice.locator("option")).to_have_text(["Wi-Fi, with Bluetooth as backup", "Bluetooth only"])
    choice.select_option("ble", force=True)
    page.locator("#screen-detail").get_by_role("button", name="Save", exact=True).click()
    page.wait_for_timeout(300)
    assert saved == ["ble"]
    page.goto(app_url + "/#/screens/simulator")
    expect(page.locator("#screen-detail")).to_contain_text("-71 dBm · Bluetooth")
    assert not errors


def test_double_press_needs_firmware_that_knows_it(page, app_url):
    errors, extra = [], {"firmware": {"mode": "wifi", "version": "0.1.6"}}
    page.on("pageerror", lambda error: errors.append(str(error)))

    def devices(route):
        rows = route.fetch().json()
        next(d for d in rows if d["id"] == "simulator").update(extra)
        route.fulfill(json=rows)

    page.route("**/api/devices", devices)
    page.goto(app_url + "/#/screens/simulator/button")
    detail = page.locator("#screen-detail")
    expect(detail.locator('select[name="long"]')).to_have_count(1)
    expect(detail.locator(".sdp-gesture:visible")).to_have_count(2)
    expect(detail).to_contain_text("A double press needs newer firmware on this frame.")
    extra.update(double_press=True, firmware={"mode": "wifi", "version": "0.1.7"})
    page.reload()
    expect(detail.locator(".sdp-gesture:visible")).to_have_count(3)
    expect(detail).to_contain_text("For a double press, press twice")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors


def test_playlist_items_get_their_own_times(page, app_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.evaluate(
        """async () => {
          for (const old of await (await fetch('/api/designs')).json()) await fetch('/api/designs/' + old.id, { method: 'DELETE' });
          for (const [name, template_id, values] of [
          ['Weather today', 'text', { text: 'Sun' }], ['Groceries', 'reminders', { items: 'Milk' }], ['Note', 'text', { text: 'Hi' }]]) {
          const body = new FormData();
          Object.entries({ name, template_id, values: JSON.stringify(values) }).forEach(e => body.append(...e));
          await fetch('/api/designs/template', { method: 'POST', body });
        } await (await import('/ui/navigation.js')).refresh('designs', 'playlists');
        (await import('/ui/playlists.js')).openPlaylist(); }"""
    )
    dialog = page.locator("#playlist-dialog")
    # Only the kitchen example finds something in this library.
    expect(dialog.locator(".pl-starter", has_text="Photo frame")).to_be_disabled()
    expect(dialog.locator(".pl-starter", has_text="Kitchen")).to_be_enabled()
    page.locator("#playlist-name").fill("My day")
    dialog.get_by_role("button", name="Add items").click()
    for name in ("Weather today", "Groceries", "Note"):
        dialog.get_by_role("button", name=f"Add {name}", exact=True).click()
    rows = page.locator("#playlist-items .pl-item")
    expect(rows).to_have_count(3)
    expect(rows.nth(1)).to_contain_text("skipped when empty")
    expect(page.locator("#playlist-gap")).to_have_text("")

    # An item can be edited from here; the playlist keeps what was not saved yet.
    rows.nth(2).get_by_role("button", name="Edit Note").click()
    expect(page.locator("#editor-title")).to_have_text("Note")
    page.locator("#item-name").fill("Our note")
    page.locator("#editor button[type=submit]").click()
    expect(page.locator("#editor")).to_be_hidden()
    expect(rows.nth(2)).to_contain_text("Our note")
    expect(page.locator("#playlist-name")).to_have_value("My day")
    rows.nth(2).get_by_role("button", name="Edit Our note").click()
    page.locator("#item-name").fill("Note")
    page.locator("#editor button[type=submit]").click()
    expect(rows.nth(2).get_by_role("button", name="Edit Note")).to_be_focused()
    expect(rows).to_have_count(3)

    # Everything in the morning leaves the rest of the day open, and the window says so.
    for index in range(3):
        rows.nth(index).locator(".pl-open").click()
        rows.nth(index).locator("[data-when]").select_option("morning", force=True)
        expect(rows.nth(index).locator(".pl-open small")).to_contain_text("Morning")
    expect(page.locator("#playlist-gap")).to_contain_text("Every day has hours without an item")
    expect(page.locator(".pl-parts li")).to_have_count(3)
    expect(page.locator(".pl-parts li").nth(1)).to_contain_text("06:00–11:00")
    rows.nth(2).locator("[data-when]").select_option("always", force=True)
    rows.nth(2).locator("[data-stay]").select_option("10800", force=True)
    expect(page.locator("#playlist-gap")).to_have_text("")
    rows.nth(0).locator(".pl-open").click()
    rows.nth(0).locator("[data-when]").select_option("custom", force=True)
    rows.nth(0).locator(".pl-days label", has_text="Sun").click()
    rows.nth(0).locator("[data-to]").fill("09:30")
    rows.nth(0).locator("[data-to]").dispatch_event("change")

    # Order: with the arrow keys, and by dragging the last one to the top.
    rows.nth(0).locator(".pl-open").click()
    rows.nth(0).locator(".pl-grip").press("ArrowDown")
    expect(rows.nth(1)).to_contain_text("Weather today")
    grip, top = rows.nth(2).locator(".pl-grip"), rows.nth(0)
    grip.scroll_into_view_if_needed()
    start, end = grip.bounding_box(), top.bounding_box()
    page.mouse.move(start["x"] + 10, start["y"] + 10)
    page.mouse.down()
    page.mouse.move(start["x"] + 10, end["y"] + 30, steps=5)
    page.mouse.move(start["x"] + 10, end["y"] + 2, steps=5)
    page.mouse.up()
    expect(rows.nth(0)).to_contain_text("Note")
    dialog.get_by_role("button", name="Save playlist").click()
    expect(dialog).to_be_hidden()
    saved = next(p for p in page.request.get(app_url + "/api/playlists").json() if p["name"] == "My day")
    names = {d["id"]: d["name"] for d in page.request.get(app_url + "/api/designs").json()}
    assert [names[i] for i in saved["design_ids"]] == ["Note", "Groceries", "Weather today"]
    own = {names[key]: value for key, value in saved["item_settings"].items()}
    assert own == {
        "Note": {"seconds": 10800},
        "Groceries": {
            "when": {"days": [0, 1, 2, 3, 4, 5, 6], "from": "06:00", "to": "11:00"},
            "skip_empty": True,
        },
        "Weather today": {"when": {"days": [0, 1, 2, 3, 4, 5], "from": "06:00", "to": "09:30"}},
    }
    # Changing it again keeps what was set.
    page.locator(".pl", has_text="My day").get_by_role("button", name="Edit").click()
    expect(rows.nth(2)).to_contain_text("Mon, Tue, Wed, Thu, Fri, Sat 06:00–09:30")
    assert not errors, errors


def test_obsidian_item(page, app_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(app_url)
    # Without a vault the editor says where to connect one.
    expect(page.locator("#greeting")).to_be_visible()
    _open_editor(page, "obsidian")
    status = page.locator("#item-status")
    expect(status).to_contain_text("Connect your Obsidian vault first")
    status.get_by_role("button", name="Open Settings").click()
    row = page.locator(".source-row", has_text="Obsidian")
    row.locator("summary").click()
    row.get_by_role("button", name="Today's recipe").click()
    expect(row.locator("textarea")).to_have_value(re.compile("eink: today"))
    row.get_by_role("button", name="Connect…").click()
    row.get_by_role("button", name="Home Assistant folder").click()
    folders = row.locator(".folder-list")
    folders.get_by_role("button", name=re.compile("share$")).click()
    folders.get_by_role("button", name="notes", exact=True).click()
    expect(row.locator("input[name=folder]")).to_have_value(re.compile("notes$"))
    expect(row.locator(".vault-hint")).to_contain_text("has notes")
    row.get_by_role("button", name="Connect", exact=True).click()
    expect(row.locator(".source-state")).to_have_text("Connected")
    expect(row.locator(".vault-line")).to_contain_text("2 notes copied")
    page.locator(".close-settings").first.click()
    # The new item fills itself from the first screen note, and follows it.
    expect(page.locator("#item-name")).to_have_value("Chores")
    expect(page.locator("#live-refresh")).to_be_checked()
    page.locator("#item-fields .sel-btn").click()
    page.locator(".entity-menu .mi", has_text="House rules").click()
    expect(page.locator("#item-name")).to_have_value("House rules")
    expect(page.locator("#item-status")).to_be_empty()
    page.locator("#item-form button[type=submit]").click()
    expect(page.locator("#editor")).not_to_be_visible()
    items = page.evaluate("fetch('api/designs').then(r => r.json())")
    item = next(i for i in items if i["name"] == "House rules")
    assert item["source_refresh"]["obsidian"] == "House.md"
    assert item["config"]["layout"] == "note"
    assert not errors


def test_obsidian_from_the_add_page_and_in_a_weekly_menu(page, app_url):
    """Screen notes are ready to add, and a weekly menu can take its dishes from the note for a week."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    notes = [
        {"path": "Chores.md", "title": "Chores", "layout": "list"},
        {"path": "Screens/Dinner.md", "title": "Dinner", "layout": "week"},
        {"path": "Tonight.md", "title": "Tonight", "layout": "today"},
    ]
    connected = False

    def fill(route):
        body = route.request.post_data_json
        assert body["refresh"] == {"obsidian": body["values"]["obsidian_note"]}
        if body["template_id"] == "weekly_menu":
            days = "Soup\nPie\nCurry\nPizza\nRice\nTacos\n—"
            route.fulfill(json={**body["values"], "title": "Dinner", "days": days})
        else:
            shown = {"title": "Tonight", "layout": "today", "content": '{"today": ["Soup", ""]}'}
            route.fulfill(json={**body["values"], **shown})

    page.route("**/api/sources/obsidian/status", lambda r: r.fulfill(json={"connected": connected}))
    page.route("**/api/sources/obsidian/sync", lambda r: r.fulfill(json={}))
    page.route("**/api/sources/obsidian/screens", lambda r: r.fulfill(json=notes))
    page.route("**/api/home-assistant/fill", fill)
    page.goto(app_url + "/#/add")
    tile = page.locator("#create-tiles").get_by_role("button", name="Obsidian")
    cards = page.locator("#vault-cards button")
    status = page.locator("#item-status")
    source = page.locator("#item-fields [name=source]")
    expect(tile).to_be_visible()
    expect(page.locator("#add-vault")).to_be_hidden()
    # Without a vault the weekly menu says where to connect one, and typing it yourself still works.
    page.locator("#create-tiles").get_by_role("button", name="Weekly menu").click()
    source.select_option("Obsidian")
    expect(status).to_contain_text("Connect your Obsidian vault first")
    source.select_option("manual")
    expect(status).to_be_empty()
    expect(page.locator("#item-fields [data-entity-key=obsidian_note]")).to_be_hidden()

    connected = True
    page.reload()
    expect(cards).to_have_count(3)
    expect(tile).to_be_hidden()
    cards.filter(has_text="Tonight").click()
    expect(page.locator("#item-name")).to_have_value("Tonight")
    expect(page.locator("#item-fields [name=obsidian_note]")).to_have_value("Tonight.md")

    page.reload()
    page.locator("#create-tiles").get_by_role("button", name="Weekly menu").click()
    source.select_option("Obsidian")
    days = page.locator("#item-fields [name=days]")
    expect(days).to_have_value(re.compile("Curry"))
    expect(days).not_to_be_editable()
    expect(page.locator("#live-refresh")).to_be_checked()
    expect(page.locator("#live-hint")).to_contain_text("“Dinner”")
    page.locator("#item-fields [data-entity-key=obsidian_note] .sel-btn").click()
    expect(page.locator(".entity-menu .mi")).to_have_count(1)  # only notes for a week
    page.locator(".entity-menu .mi").click()
    expect(status).to_be_empty()
    page.locator("#item-form button[type=submit]").click()
    expect(page.locator("#editor")).not_to_be_visible()
    items = page.evaluate("fetch('api/designs').then(r => r.json())")
    item = next(i for i in items if (i.get("source_refresh") or {}).get("obsidian"))
    assert (item["template"], item["source_refresh"]["obsidian"]) == ("weekly_menu", "Screens/Dinner.md")
    assert item["config"]["source"] == "Obsidian"
    # Opened again it still knows its source.
    reopen = """async id => { const { state } = await import('/ui/state.js');
      await (await import('/ui/navigation.js')).refresh('designs');
      await (await import('/ui/editor.js')).openItemEditor(state.designs.find(d => d.id === id)); }"""
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d => d.close())")
    page.evaluate(reopen, item["id"])
    expect(source).to_have_value("Obsidian")
    expect(page.locator("#item-fields [data-entity-key=obsidian_note] .sel-btn")).to_have_text("Dinner")
    assert not errors


def test_a_rule_can_watch_several_lights(page, app_url):
    """All lights off: pick several, choose all of them, and find the same rule back in the editor."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def info(route):
        route.fulfill(json={**route.fetch().json(), "mode": "ha_app"})

    lights = [
        {"entity_id": f"light.{key}", "name": name, "state": "on", "attributes": {}}
        for key, name in (("kitchen", "Kitchen"), ("sofa", "Sofa"))
    ]
    page.route("**/api/info", info)
    page.route("**/api/home-assistant/entities?domain=light", lambda route: route.fulfill(json=lights))
    page.route("**/api/home-assistant/sensors", lambda route: route.fulfill(json=[]))
    page.route("**/api/home-assistant/areas", lambda route: route.fulfill(json=[]))
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(app_url + "/#/rules")
    page.locator("#new-rule").click()
    page.locator("#rule-name").fill("Night")
    rows = page.locator("#rule-entities input")
    expect(page.locator("#rule-match-field")).to_be_hidden()
    rows.first.fill("light.kitchen")
    expect(page.locator(".trigger-hint")).to_contain_text("Kitchen is now “on”")
    page.get_by_role("button", name="Add another").click()
    rows.nth(1).fill("light.sofa")
    page.locator("#rule-match").select_option("all")
    page.locator("#rule-to-state").fill("off")
    page.locator("#rule-duration").select_option("until_change")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.get_by_role("button", name="Save rule").click()
    card = page.locator("#rule-list .rule", has_text="Night")
    expect(card).to_contain_text("Kitchen and Sofa are all off")
    card.get_by_role("button", name="Edit").click()
    expect(rows).to_have_count(2)
    expect(page.locator("#rule-match")).to_have_value("all")
    page.locator("#rule-entities .re-out").nth(1).click()
    expect(page.locator("#rule-match-field")).to_be_hidden()
    page.get_by_role("button", name="Save rule").click()
    expect(card).to_contain_text("Kitchen turns off")
    assert not errors, errors


def test_a_message_made_from_an_entity(page, app_url):
    """From a starting point to a message on the screen, and away with a press."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    sensors = [
        {
            "entity_id": "sensor.washer",
            "name": "Washing machine",
            "state": "1.2",
            "value": "1.2",
            "unit": "W",
        },
        {"entity_id": "sensor.dryer", "name": "Dryer", "state": "0", "value": "0", "unit": "W"},
    ]
    page.route("**/api/info", lambda route: route.fulfill(json={**route.fetch().json(), "mode": "ha_app"}))
    page.route("**/api/home-assistant/**", lambda route: route.fulfill(json=[]))
    page.route("**/api/home-assistant/sensors", lambda route: route.fulfill(json=sensors))
    previews = []
    page.on(
        "request", lambda r: previews.append(r.post_data or "") if "notification/preview" in r.url else None
    )
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(app_url + "/#/rules")
    page.locator("#new-rule").click()
    title, entities = page.locator("#rule-title"), page.locator("#rule-entities input")
    expect(title).to_be_hidden()  # an item from the library says it all
    # A rule at a time has no entity to name.
    page.get_by_role("button", name="A chore at a fixed time").click()
    expect(title).to_have_value("Put the bins out")
    expect(page.locator("#rule-places")).to_be_hidden()
    page.get_by_role("button", name="An appliance is done").click()
    expect(title).to_have_value("The laundry is done")
    expect(page.locator("#rule-for")).to_have_value("3")
    expect(page.locator("#rule-duration")).to_have_value("until_press")
    entities.first.fill("sensor.washer")
    expect(page.locator(".trigger-hint")).to_contain_text("goes off the next time")
    title.fill("Done: ")
    page.get_by_role("button", name="Insert the name").click()
    expect(title).to_have_value("Done: {name}")
    expect(page.locator("#rule-preview")).to_have_js_property("naturalWidth", 400)
    page.wait_for_function("document.querySelector('#rule-preview').src.startsWith('blob:')")
    for _ in range(50):
        if previews and "Washing machine" in previews[-1]:
            break
        page.wait_for_timeout(50)
    assert "Washing machine" in previews[-1]
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.get_by_role("button", name="Save rule").click()
    card = page.locator("#rule-list .rule", has_text="Laundry done")
    expect(card).to_contain_text("Washing machine goes below 5 and stays so for 3 minutes")
    expect(card).to_contain_text("until someone presses the button")
    # Found back in the form, and the words go in the same item.
    card.get_by_role("button", name="Edit").click()
    expect(title).to_have_value("Done: {name}")
    expect(page.locator("#rule-starts")).to_be_hidden()
    expect(page.locator("#rule-for")).to_have_value("3")
    title.fill("The laundry is done")
    page.locator("#rule-colour").select_option("yellow")
    page.get_by_role("button", name="Save rule").click()
    expect(page.locator("#rule-editor")).to_be_hidden()
    items = [i for i in page.request.get(app_url + "/api/designs").json() if i["name"] == "Laundry done"]
    assert [i["config"]["title"] for i in items] == ["The laundry is done"]
    assert items[0]["config"]["header_colour"] == "yellow"
    # On the screen it waits for someone.
    card.get_by_role("button", name="Test now").click()
    expect(page.locator("#toast")).to_contain_text("until someone presses the button")
    shown = page.evaluate(
        """async () => { const { api, json } = await import('/ui/api.js');
          const on = async () => (await api('devices')).find(d => d.id === 'simulator').current_item?.name;
          const before = await on(), press = await api('devices/simulator/press', json('POST', { press: 'single' }));
          return [before, press.action, await on()]; }"""
    )
    assert shown[:2] == ["Laundry done", "dismiss"] and shown[2] != "Laundry done"
    assert not errors, errors


def test_a_bin_shows_only_when_it_goes_out(page, app_url):
    """After saving a waste item one choice makes the rule, and the rule form can change it."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(app_url)
    expect(page.locator("#dash-screens .mini").first).to_be_visible()
    page.evaluate("""async () => (await import('/ui/navigation.js')).setPage('add')""")
    page.locator("#create-tiles [data-type=waste]").click()
    editor = page.locator("#editor")
    editor.locator("[name=events]").fill("every Tuesday Organic")
    editor.locator("#item-name").fill("Organic bin")
    editor.get_by_role("button", name="Save", exact=True).click()
    place = page.locator("#place-dialog")
    expect(place.locator("[data-mode=bin]")).to_have_attribute("aria-checked", "true")
    expect(place.locator("#place-summary")).to_contain_text("only when a bin goes out")
    place.get_by_role("button", name="Save rule").click()
    expect(place.locator("#place-done")).to_contain_text("From 17:00 the day before a collection until 09:00")
    place.get_by_role("button", name="Done").click()

    page.goto(app_url + "/#/rules")
    card = page.locator("#rule-list .rule", has_text="Organic bin when a bin goes out")
    expect(card).to_contain_text("The day before a bin goes out, at 17:00")
    expect(card).to_contain_text("until 09:00")
    card.get_by_role("button", name="Edit").click()
    expect(page.locator("#rule-waste")).to_have_value("day_before")
    expect(page.locator("#rule-days-field")).to_be_hidden()
    expect(page.locator("#rule-until")).to_have_value("09:00")
    # Days of the week instead, and until the same time it begins: that cannot be.
    page.locator("#rule-waste").select_option("")
    for day in (0, 2, 3, 4, 5, 6):
        page.locator(f"#rule-days label:has(input[value='{day}'])").click()
    page.locator("#rule-until").fill("17:00")
    page.get_by_role("button", name="Save rule").click()
    expect(page.locator("#rule-save-status")).to_contain_text("another time for it to end")
    page.locator("#rule-until").fill("21:00")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.get_by_role("button", name="Save rule").click()
    expect(card).to_contain_text("Tue at 17:00")
    expect(card).to_contain_text("until 21:00")
    card.get_by_role("button", name="Edit").click()
    page.locator("#rule-duration").select_option("3600")
    expect(page.locator("#rule-until-field")).to_be_hidden()
    page.get_by_role("button", name="Save rule").click()
    expect(card).to_contain_text("for 1 hour")

    # A new rule for a waste item starts with the same times; another item has only days of the week.
    page.locator("#new-rule").click()
    page.locator("#rule-item").select_option(label="Organic bin")
    expect(page.locator("#rule-waste")).to_have_value("day_before")
    other = page.locator("#rule-item option").filter(has_not_text="Organic bin").first.get_attribute("value")
    page.locator("#rule-item").select_option(other)
    expect(page.locator("#rule-waste-field")).to_be_hidden()
    expect(page.locator("#rule-days-field")).to_be_visible()
    expect(page.locator("#rule-at")).to_have_value("17:00")
    expect(page.locator("#rule-until")).to_have_value("09:00")
    assert not errors, errors


def test_obsidian_on_a_nas_or_with_an_account(page, app_url):
    errors, sent, connected = [], [], {}
    page.on("pageerror", lambda error: errors.append(str(error)))

    def answer(route):
        request, path = route.request, route.request.url.split("/api/sources/obsidian/")[1]
        body = request.post_data_json if request.method == "POST" else None
        sent.append((request.method, path, body))
        status, reply = 200, {}
        if path == "status":
            reply = connected or {"connected": False, "type": None, "folder": None, "notes": 0}
        elif path == "nas":
            reply = [
                {"address": "192.168.1.20", "name": "ATTIC"},
                {"address": "192.168.1.30", "name": "192.168.1.30"},
            ]
        elif path == "nas/browse" and body["address"].strip("/") == "192.168.1.20":
            reply = {"folder": "//192.168.1.20", "parent": None, "folders": ["//nas/notes"], "vault": False}
        elif path == "nas/browse" and not body["username"]:
            reply = {"needs": "login", "reason": "Your NAS asks for a user name and password"}
        elif (
            path == "nas/browse" and body["password"] != "secret" and not (connected and not body["password"])
        ):
            status, reply = 422, {"detail": "Your NAS does not accept this user name and password"}
        elif path == "nas/browse":
            top = body["address"].strip("/") == "nas/notes"
            reply = {
                "folder": "//nas/notes" if top else "//nas/notes/Vault",
                "parent": "//192.168.1.20" if top else "//nas/notes",
                "folders": ["//nas/notes/Vault"] if top else [],
                "vault": not top,
            }
        elif path == "account" and request.method == "GET":
            reply = {"available": True, "signed_in": False}
        elif path == "account" and request.method == "POST":
            reply = {"signed_in": bool(body["code"]), "needs": None if body["code"] else "code"}
        elif path == "account/vaults":
            reply = [{"id": "a1", "name": "Home"}, {"id": "b2", "name": "Work"}]
        elif path == "connect" and body["type"] == "account" and not body["password"]:
            reply = {"needs": "password"}
        elif path == "connect":
            folder = "Work" if body["type"] == "account" else body["address"]
            connected.update(connected=True, type=body["type"], folder=folder, username="reader", notes=3)
            connected.update(checked_at="2026-12-28T08:00:00+01:00", error=None)
        route.fulfill(status=status, json=reply)

    page.route("**/api/sources/obsidian/**", answer)
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    page.locator("#side-sources").get_by_role("button", name="Obsidian").click()
    row = page.locator(".source-row", has_text="Obsidian")
    hint, go = row.locator(".vault-hint"), row.locator(".btn.pri")
    row.get_by_role("button", name="Connect…").click()
    # The NAS is found; it wants a password only for the shared folder. A wrong one first.
    folders = row.locator(".folder-list")
    expect(row.locator("[name=password]")).to_be_hidden()
    expect(folders.get_by_role("button", name="192.168.1.30", exact=True)).to_be_visible()
    folders.get_by_role("button", name="ATTIC · 192.168.1.20").click()
    expect(hint).to_contain_text("Choose the shared folder")
    expect(go).to_be_disabled()
    folders.get_by_role("button", name="notes").click()
    expect(hint).to_contain_text("asks for a user name and password")
    row.get_by_label("User name on the NAS").fill("reader")
    row.locator("[name=password]").fill("wrong")
    go.click()
    expect(hint).to_contain_text("does not accept")
    row.locator("[name=password]").fill("secret")
    expect(go).to_have_text("Open")
    go.click()
    row.locator(".folder-list").get_by_role("button", name="Vault").click()
    expect(row.get_by_label("Address of your NAS")).to_have_value("nas/notes/Vault")
    expect(hint).to_contain_text("has notes")
    expect(go).to_have_text("Connect")
    go.click()
    expect(row.locator(".vault-line")).to_contain_text("3 notes copied from nas/notes/Vault")
    login = {"type": "nas", "address": "//nas/notes/Vault", "username": "reader", "password": "secret"}
    assert ("POST", "connect", login) in sent
    # Later the password can stay empty; the form does not show it.
    row.get_by_role("button", name="Change…").click()
    expect(row.get_by_label("Address of your NAS")).to_have_value("nas/notes/Vault")
    expect(row.locator("[name=password]")).to_have_value("")
    # Back, past the shared folders, are the computers again.
    for _ in range(3):
        folders.get_by_role("button", name="‹ Back").click()
    expect(folders.get_by_role("button", name="ATTIC")).to_be_visible()
    expect(row.locator("[name=password]")).to_be_hidden()
    # An account: the password, the code, the vault, and the password of the vault.
    row.get_by_role("button", name="Obsidian account").click()
    expect(row.get_by_label("Address of your NAS")).to_be_hidden()
    expect(row.get_by_label("Code from your authenticator app")).to_be_hidden()
    row.get_by_label("Email address of your Obsidian account").fill("someone@example.com")
    row.locator("[name=account_password]").fill("right")
    expect(go).to_have_text("Sign in")
    go.click()
    row.get_by_label("Code from your authenticator app").fill("123456")
    go.click()
    row.locator(".folder-list").get_by_role("button", name="Work").click()
    expect(go).to_have_text("Connect")
    go.click()
    row.get_by_label("Encryption password of this vault").fill("key")
    go.click()
    expect(row.locator(".vault-line")).to_contain_text("the vault Work in Obsidian Sync")
    assert sent.count(("POST", "connect", {"type": "account", "vault": "b2", "password": "key"})) == 1
    assert not errors, errors


def test_delete_warns_and_cleans_up(page, app_url):
    """Deleting names what goes with the item; Cancel changes nothing, Delete removes all of it."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": 375, "height": 667})
    page.goto(app_url)
    expect(page.locator("#greeting")).to_be_visible()
    made = page.evaluate(
        """async () => {
          const { api, json } = await import('/ui/api.js');
          const item = (name, template, values) => { const f = new FormData();
            f.set('name', name); f.set('template_id', template); f.set('values', JSON.stringify(values));
            return api('designs/template', { method: 'POST', body: f }); };
          const a = await item('Going', 'text', { text: 'A' }), b = await item('Staying', 'text', { text: 'B' });
          const c = await item('Pair', 'combo', { first: a.id, second: b.id });
          const both = await api('playlists', json('POST', { name: 'Both of them', design_ids: [a.id, b.id] }));
          const only = await api('playlists', json('POST', { name: 'Just one', design_ids: [a.id] }));
          const [screen] = await api('devices');
          const rule = await api('rules', json('POST', { name: 'Evening', design_id: a.id,
            trigger: { type: 'time', at: '18:00' }, target_device_ids: [screen.id], enabled: false }));
          return { a: a.id, b: b.id, c: c.id, both: both.id, only: only.id, rule: rule.id }; }"""
    )
    page.reload()
    page.locator("[data-page=library]:visible").first.click()
    dialog = page.locator("#delete-item-dialog")

    def ask():
        page.get_by_role("button", name="More actions for Going", exact=True).click()
        page.get_by_role("menuitem", name="Delete").click()
        expect(dialog).to_be_visible()

    ask()
    expect(dialog).to_contain_text("For 30 days you can bring it back")
    expect(dialog.locator("li")).to_have_text(
        [
            "It is also removed from playlist “Both of them”.",
            "Playlist “Just one” has nothing else to show and is deleted too.",
            "Rule “Evening” is deleted too.",
            "Combination “Pair” is deleted too.",
        ]
    )
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).not_to_be_visible()
    left = """async () => { const { api } = await import('/ui/api.js');
      return Object.fromEntries(await Promise.all(['designs', 'playlists', 'rules'].map(
        async k => [k, (await api(k)).map(x => x.id)]))); }"""
    assert made["a"] in page.evaluate(left)["designs"]
    ask()
    dialog.get_by_role("button", name="Delete", exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(page.get_by_role("button", name="More actions for Going", exact=True)).to_have_count(0)
    now = page.evaluate(left)
    assert made["b"] in now["designs"] and not {made["a"], made["c"]} & set(now["designs"])
    assert made["both"] in now["playlists"] and made["only"] not in now["playlists"]
    assert made["rule"] not in now["rules"]

    # Undo right away, and later from the bin: everything is back both times.
    everything = {"designs": {made["a"], made["b"], made["c"]}, "rules": {made["rule"]}}
    everything["playlists"] = {made["both"], made["only"]}

    def expect_all_back():
        expect(page.get_by_role("button", name="More actions for Going", exact=True)).to_be_visible()
        now = page.evaluate(left)
        assert all(ids <= set(now[kind]) for kind, ids in everything.items()), now
        expect(page.locator("#page-home [data-bin]")).not_to_be_visible()

    page.locator("#toast").get_by_role("button", name="Undo").click()
    expect(page.locator("#toast")).to_have_text("Change undone.")
    expect_all_back()
    ask()
    dialog.get_by_role("button", name="Delete", exact=True).click()
    page.locator("#page-home [data-bin]").click()
    box = page.locator("#bin-dialog")
    expect(box.locator("li")).to_have_count(1)
    expect(box.locator("li")).to_contain_text("30 days left")
    assert box.evaluate("el => el.scrollWidth <= el.clientWidth")
    box.get_by_role("button", name="Bring back Going").click()
    expect(box).not_to_be_visible()
    expect_all_back()

    # Deleting for good asks once more.
    ask()
    dialog.get_by_role("button", name="Delete", exact=True).click()
    page.locator("#page-home [data-bin]").click()
    page.once("dialog", lambda asked: asked.dismiss())
    box.get_by_role("button", name="Delete Going for good").click()
    expect(box.locator("li")).to_have_count(1)
    page.once("dialog", lambda asked: asked.accept())
    box.get_by_role("button", name="Delete Going for good").click()
    expect(box.locator("#bin-empty")).to_be_visible()
    assert not errors, errors


def _use(tmp_path, page, app_url):
    """Two months of use, as the app would have counted it."""
    text = {"template_id": "text", "values": "{}"}
    names = ("Family photo", "Weather today", "Chores", "Old poster", "Opening hours", "Train times")
    made = [
        page.request.post(f"{app_url}/api/designs/template", form={"name": n, **text}).json() for n in names
    ]
    items = [item["id"] for item in made]
    screens = [device["id"] for device in page.request.get(f"{app_url}/api/devices").json()]
    playlist = page.request.post(
        f"{app_url}/api/playlists",
        data={"name": "Kitchen loop", "design_ids": items[:3], "target_device_ids": screens[:1]},
    ).json()["id"]
    now, folder = datetime.now().astimezone(), tmp_path / "insights"
    folder.mkdir(exist_ok=True)
    for ago in range(1, 70):
        on = {items[0]: {"shown": 6, "seconds": 40000}, items[1]: {"shown": 5, "seconds": 30000}}
        day = {
            "causes": {"playlist": 9 + ago % 5, "data": 4 + ago % 3, "rule": ago % 2, "hand": ago % 4 // 3},
            "screens": {
                screens[0]: {
                    "refreshes": 14,
                    "items": on,
                    "playlists": {playlist: 9},
                    "presses": 4,
                    "buttons": {"single": {"next_item": 2}, "double": {"none": 1}},
                }
            },
            "items": {items[1]: {"updates": 24}},
            "playlists": {playlist: {"items": {key: {**row, "skipped": 1} for key, row in on.items()}}},
            "sources": {"weather": {"ok": 22, "failed": 2}},
        }
        (folder / f"{(now - timedelta(days=ago)).date()}.json").write_text(json.dumps(day))
    since = (now - timedelta(days=70)).isoformat()
    seen = {items[0]: 1, items[1]: 1, items[2]: 9}
    last = {
        "items": {key: [(now - timedelta(days=ago)).isoformat(), screens[0]] for key, ago in seen.items()}
    }
    last["failures"] = {"weather": [(now - timedelta(days=1)).isoformat()]}
    state = {"since": since, "first": {"items": dict.fromkeys(items, since), "rules": {}}, "last": last}
    (folder / "state.json").write_text(json.dumps(state))
    return dict(zip(names, items, strict=True))


def test_insights(page, app_url, tmp_path):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    items = _use(tmp_path, page, app_url)
    page.goto(app_url)
    page.locator(".side-nav [data-page=insights]").click()
    body = page.locator("#insights-body")
    expect(body.locator(".stat").first).to_contain_text("Screen refreshes")
    expect(body.locator(".ins-col")).to_have_count(30)
    page.locator("#insights-days [data-days='7']").click()
    expect(body.locator(".ins-col")).to_have_count(7)
    expect(page.locator("#insights-days [data-days='7']")).to_have_attribute("aria-pressed", "true")
    presses = body.locator(".ins-card", has=page.get_by_role("heading", name="Button"))
    expect(presses.locator(".ins-row")).to_have_count(3)
    expect(presses.locator(".ins-row", has_text="single press")).to_contain_text("Next item")
    expect(presses.locator(".ins-row", has_text="double press")).to_contain_text("Does nothing")
    # A tip opens what it is about, and nothing is removed.
    body.locator(".ins-tip", has_text="not shown for 60 days").get_by_role("button", name="Review").click()
    content = page.locator("#ins-content")
    expect(content.locator(".ins-row")).to_have_count(3)
    expect(content).to_contain_text("Old poster")
    content.get_by_role("button", name="Show everything").click()
    expect(content.locator(".ins-row").first).to_contain_text("Family photo")
    # The same item tells it in its editor.
    content.locator(".ins-row", has_text="Family photo").click()
    expect(page.locator("#item-use")).to_contain_text("In 1 playlist")
    page.locator("#editor").evaluate("dialog => dialog.close()")
    assert len(page.request.get(f"{app_url}/api/designs").json()) >= len(items)
    # On a phone it is reached from Home, and fits.
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(app_url)
    page.locator(".dash-insights").click()
    expect(body.locator(".stat")).to_have_count(4)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors


def test_save_what_is_on_the_panel(page, app_url):
    """A frame can have something else on its panel than the screen should show, and the page says so."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    now = datetime.now(timezone.utc).isoformat()
    frame = {"on_panel": None, "waiting_for_checkin": False}

    def devices(route):
        rows = route.fetch().json()
        row = next(d for d in rows if d["id"] == "simulator")
        row |= frame | {"name": "Wall", "firmware": {"mode": "wifi", "version": "0.1.13"}}
        route.fulfill(json=rows)

    page.goto(app_url + "/#/screens/simulator-red")
    detail = page.locator("#screen-detail")
    save = detail.get_by_role("link", name="Save as PNG")
    # A simulated panel shows everything at once, so there is nothing to tell.
    detail.get_by_role("button", name="Change content").first.click()
    picker = page.get_by_role("dialog").filter(has=page.get_by_role("heading", name="Change content"))
    picker.locator(".choice-card:not(.choice-new)").first.click()
    picker.get_by_role("button", name="Use", exact=True).click()
    expect(save).to_be_visible()
    expect(detail.locator(".sdp-there")).to_have_count(0)
    with page.expect_download() as download:
        save.click()
    assert re.fullmatch(r"Office \d{4}-\d\d-\d\d \d\d\.\d\d\.png", download.value.suggested_filename)
    assert Path(download.value.path()).read_bytes().startswith(b"\x89PNG")

    page.route("**/api/devices", devices)
    page.goto(app_url + "/#/screens/simulator")
    page.reload()
    there = detail.locator(".sdp-there")
    expect(there).to_have_text("The app hears at the next check-in what is on the panel.")
    expect(save).to_have_count(0)
    image = {"screen": None, "etag": '"0"', "at": now, "confirmed": True}
    for on_panel, waiting, text in (
        (
            image | {"confirmed": False},
            False,
            "On the panel: this image, sent just now. The frame confirms it",
        ),
        (image, False, "On the panel: this image, reported just now."),
        (image, True, "On the panel: another image, reported just now."),
        (image | {"screen": "charging"}, False, "the frame’s own screen “Charging”, reported just now."),
    ):
        frame.update(on_panel=on_panel, waiting_for_checkin=waiting)
        page.reload()
        expect(there).to_contain_text(text)
        later = waiting or on_panel["screen"]
        expect(detail.locator(".sdp-cap")).to_contain_text("Next on" if later else "As on")
        expect(save).to_have_attribute("href", "api/devices/simulator/panel-image")
    frame.update(on_panel=image | {"screen": "unknown"})
    page.reload()
    expect(there).to_contain_text("does not know what is on its panel")
    expect(save).to_have_count(0)
    assert not errors


def test_ai_control_is_off_until_the_user_allows_it(page, app_url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def saved():
        with urlopen(app_url + "/api/settings/ai", timeout=5) as answer:
            return json.load(answer)

    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(app_url)
    expect(page.locator("#screen-list .device").first).to_be_attached()  # the app has loaded
    page.evaluate("document.querySelector('#settings-toggle').click()")
    card = page.locator("#set-ai")
    expect(card.locator("#ai-enabled")).not_to_be_checked()
    expect(card.locator("#ai-options")).to_be_hidden()
    card.locator("#ai-enabled").check()
    expect(card.locator("#ai-options")).to_be_visible()
    expect(card.locator("#ai-parts input:checked")).to_have_count(0)
    expect(card.locator("#ai-screens input:checked")).to_have_count(0)
    expect(card.locator("#ai-screens-hint")).to_contain_text("Choose at least one screen")
    expect(card.locator("#ai-assist-row")).to_be_hidden()  # there is no Home Assistant here
    expect(card.locator("#ai-new")).to_be_hidden()
    card.get_by_label("Name of the AI app").fill("Claude <b>")
    card.get_by_role("button", name="Make a key").click()
    command = card.locator("#ai-command")
    expect(command).to_contain_text(app_url + "/api/mcp")
    key = command.inner_text().split("Bearer ")[1].rstrip('"')
    app = card.locator("#ai-apps li")
    expect(app).to_contain_text("Claude <b>")
    expect(app).to_contain_text("Not used yet")
    card.locator("[data-ai-part=show]").check()
    card.locator("[data-ai-part=items]").check()
    card.locator("[data-ai-screen]").first.check()
    expect(card.locator("#ai-screens-hint")).to_contain_text("New screens start off")
    now = saved()
    assert [part for part, on in now["permissions"].items() if on] == ["show", "items"]
    expect(command).to_contain_text(key)  # still there after other choices

    def tools():
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        try:
            with urlopen(Request(app_url + "/api/mcp", body, headers), timeout=5) as answer:
                return answer.status
        except HTTPError as error:
            return error.code

    assert tools() == 200
    page.get_by_role("button", name="Close settings").click()
    page.evaluate("document.querySelector('#settings-toggle').click()")
    expect(app).to_contain_text("Last used")
    expect(card.locator("#ai-new")).to_be_hidden()  # the key is shown once
    assert key not in page.content()
    assert now["enabled"] and len(now["screens"]) == 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.once("dialog", lambda dialog: dialog.accept())
    app.get_by_role("button", name="Remove").click()
    expect(card.locator("#ai-apps")).to_contain_text("None yet")
    assert tools() == 401
    card.locator("#ai-enabled").uncheck()
    expect(card.locator("#ai-options")).to_be_hidden()
    assert saved()["enabled"] is False
    assert errors == []


def test_language_on_the_screens(page, app_url):
    page.goto(app_url)
    expect(page.locator("#dash-screens .mini").first).to_be_visible()
    page.locator("#settings-toggle").click()
    card = page.locator("#set-language")
    expect(card.get_by_role("radio", name="English")).to_have_attribute("aria-checked", "true")
    card.get_by_role("radio", name="Nederlands").click()
    expect(page.locator("#language-status")).to_contain_text("Saved")
    page.reload()
    expect(page.locator("#dash-screens .mini").first).to_be_visible()
    page.locator("#settings-toggle").click()
    expect(card.get_by_role("radio", name="Nederlands")).to_have_attribute("aria-checked", "true")


def test_new_wifi_for_the_frames(page, app_url):
    """A network is typed once; the page follows which frames have it."""
    screens = [
        {"id": "a", "name": "Kitchen", "state": "waiting", "next_checkin": "2099-01-01T10:30:00+00:00"}
    ]
    screens.append({"id": "b", "name": "Hall", "state": "needs_update", "next_checkin": None})
    now, sent = {"ssid": None, "frames": 2, "screens": []}, []

    def answer(route):
        if route.request.method == "PUT":
            sent.append(route.request.post_data_json)
            now.update(ssid=sent[-1]["ssid"], screens=screens)
        if route.request.method == "DELETE":
            now.update(ssid=None, screens=[])
            return route.fulfill(status=204)
        return route.fulfill(json=now)

    page.route("**/api/settings/frame-network", answer)
    page.goto(app_url)
    expect(page.locator("#dash-screens .mini").first).to_be_visible()
    page.locator("#settings-toggle").click()
    card = page.locator("#set-network")
    card.get_by_label("Network name").fill("Thuis 5G")
    card.get_by_label("Password").fill("nieuw-wachtwoord")
    card.get_by_role("button", name="Give to my frames").click()
    expect(card.locator("li").first).to_contain_text("Gets it at its next check-in, around")
    expect(card.locator("li").nth(1)).to_contain_text("Update its firmware first")
    assert sent == [{"ssid": "Thuis 5G", "password": "nieuw-wachtwoord"}]
    assert card.get_by_label("Password").input_value() == ""
    for screen in screens:
        screen["state"] = "has_it"
    page.reload()
    expect(page.locator("#dash-screens .mini").first).to_be_visible()
    page.locator("#settings-toggle").click()
    expect(card).to_contain_text("You can change the router now")
    card.get_by_role("button", name="Enter another network").click()
    expect(card.get_by_label("Network name")).to_be_visible()


def test_a_frame_that_restarts_by_itself_says_so(page, app_url):
    def with_restarts(route):
        rows = route.fetch().json()
        at = page.evaluate("new Date().toISOString()")
        rows[0] |= {"firmware": {"mode": "wifi", "version": "0.1.15"}, "awake_ms": 4210}
        rows[0]["ahead"] = {"images": 12, "last": "2099-01-01T10:30:00+00:00"}
        rows[0]["restarts"] = [
            {"at": at, "why": "panic", "doing": "app", "times": 1},
            {"at": at, "why": "power", "doing": "draw", "times": 2},
        ]
        route.fulfill(json=rows)

    page.route("**/api/devices", with_restarts)
    page.goto(app_url)
    page.locator("#dash-screens .mini").first.click()
    detail = page.locator("#screen-detail")
    expect(detail.locator(".sdp-restarts")).to_contain_text("restarted by itself 3 times in the past week")
    expect(detail.locator(".sdp-restarts")).to_contain_text("the battery voltage dropped, while drawing")
    expect(detail).to_contain_text("4.2 s awake")
    expect(detail).to_contain_text("12 images on the frame")


def test_items_about_days(page, app_url, tmp_path):
    """A countdown, birthdays and waste start with something to see, and can be changed and saved."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(app_url)
    expect(page.locator("#dash-screens .mini").first).to_be_visible()
    editor = page.locator("#editor")

    def new(kind):
        page.evaluate("""async type => (await import('/ui/navigation.js')).setPage('add')""")
        page.locator(f"#create-tiles [data-type={kind}]").click()
        expect(editor).to_be_visible()
        page.wait_for_function("document.querySelector('#item-preview').naturalWidth === 400")

    def save():
        with page.expect_response(lambda r: "/api/designs" in r.url and r.request.method == "POST") as sent:
            editor.get_by_role("button", name="Save", exact=True).click()
        assert sent.value.status == 201, sent.value.text()
        return sent.value.json()

    new("countdown")
    until = editor.locator("[name=until]")
    assert until.get_attribute("type") == "date" and until.input_value()
    editor.locator("[name=title]").fill("Grandma comes")
    until.fill("2031-07-18")
    editor.locator("[name=count]").select_option("days")
    saved = save()
    assert saved["name"] == "Grandma comes"
    assert (saved["config"]["until"], saved["config"]["count"]) == ("2031-07-18", "days")

    page.goto(app_url)
    expect(page.locator("#dash-screens .mini").first).to_be_visible()
    new("birthdays")
    expect(editor.locator(".fld", has=page.locator("[name=people]"))).to_contain_text("day first")
    assert "Emma" in save()["config"]["people"]

    page.goto(app_url)
    expect(page.locator("#dash-screens .mini").first).to_be_visible()
    new("waste")
    expect(editor.locator("[name=events]")).to_have_value(re.compile("^every [A-Z][a-z]+day Garden waste$"))
    expect(editor.locator("[name=source] option")).to_have_count(2)  # a feed, or typed
    assert save()["config"]["source"] == "manual"
    # Prices need Home Assistant.
    page.evaluate("async () => (await import('/ui/navigation.js')).setPage('add')")
    expect(page.locator("#create-tiles [data-type=waste]")).to_be_visible()
    expect(page.locator("#create-tiles [data-type=prices]")).to_have_count(0)
    assert not errors, errors
