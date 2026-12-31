"""What a screen says about itself, and work that is not lost: windows that ask, undo, and an app that is away."""

import io
import re
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image
from playwright.sync_api import expect
from test_workspace import app_url  # noqa: F401 - the running app

WIFI = {
    "firmware": {"mode": "wifi", "version": "0.1.16"},
    "battery_percent": 80,
    "charging": False,
    "available": True,
    "waiting_for_checkin": False,
}


@pytest.fixture
def quiet(page):
    """A page that may not raise an error, with every question it asks on a list: answers decides what it hears."""
    errors, page.asked, page.answers = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def answer(dialog):
        page.asked.append(dialog.message)
        dialog.accept() if (page.answers.pop(0) if page.answers else True) else dialog.dismiss()

    page.on("dialog", answer)
    page.set_viewport_size({"width": 1280, "height": 860})
    yield page
    assert not errors, errors


def ago(**time):
    return (datetime.now(timezone.utc) - timedelta(**time)).isoformat()


def as_frame(page, row):
    """The first screen looks like a frame on Wi-Fi; row can change while the page is open."""

    def devices(route):
        rows = route.fetch().json()
        rows[0] |= WIFI | row
        route.fulfill(json=rows)

    page.route("**/api/devices", devices)


def first_screen(page, app_url, tab=""):  # noqa: F811
    screen = page.request.get(app_url + "/api/devices").json()[0]
    page.goto(f"{app_url}/#/screens/{screen['id']}{tab}")
    expect(page.locator("#screen-detail h1")).to_be_visible()
    return screen


def library(page, app_url, kind="designs"):  # noqa: F811
    return page.request.get(f"{app_url}/api/{kind}").json()


def picture(colour=(200, 40, 40), size=(600, 400)):
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG")
    return out.getvalue()


def test_screen_settings_lead_to_the_page(quiet, app_url):  # noqa: F811
    page = quiet
    first_screen(page, app_url)
    page.get_by_role("button", name=re.compile("^More for")).click()
    expect(
        page.get_by_role("menuitem", name="Check in now")
    ).to_be_visible()  # simulated: it comes when called
    page.get_by_role("menuitem", name="Name, area and more…").click()
    sheet = page.locator("#manage-dialog")
    expect(sheet.locator("[name=minutes], [name=single], [name=led]")).to_have_count(0)
    sheet.locator("[name=screenName]").fill("Hall")
    page.answers = [False]
    sheet.locator("[data-tab=button]").click()
    expect(sheet).to_be_visible()
    assert page.asked == ["Discard unsaved changes?"]
    sheet.get_by_role("button", name="Save changes").click()
    expect(page.locator("#screen-detail h1")).to_have_text("Hall")
    page.get_by_role("button", name=re.compile("^More for")).click()
    page.get_by_role("menuitem", name="Name, area and more…").click()
    sheet.locator("[data-tab=button]").click()
    expect(page.get_by_role("tab", name="Button")).to_have_attribute("aria-selected", "true")
    form = page.locator("#screen-detail form")
    form.locator("[name=single]").select_option("none", force=True)
    form.get_by_role("button", name="Use defaults").click()
    expect(form.locator("[name=single]")).to_have_value("next_item")
    page.answers = [True]
    page.get_by_role("tab", name="Display").click()
    expect(form).to_contain_text("Night mode")
    expect(form).not_to_contain_text("Status light")


def test_a_frame_says_when_it_hears_the_app(quiet, app_url):  # noqa: F811
    page, row = quiet, {"last_seen": ago(minutes=5)}
    row["next_checkin"] = (datetime.now(timezone.utc) + timedelta(hours=9)).isoformat()
    as_frame(page, row)
    first_screen(page, app_url)
    card = page.locator(".sdp-asleep")
    expect(card).to_contain_text("Tap its button to wake it now.")
    expect(card).to_contain_text("sleeps longer than usual")
    page.get_by_role("button", name=re.compile("^More for")).click()
    expect(page.get_by_role("menuitem", name="Name, area and more…")).to_be_visible()
    expect(page.get_by_role("menuitem", name="Check in now")).to_have_count(0)
    page.get_by_role("menuitem", name="Name, area and more…").click()
    expect(page.locator("#manage-dialog")).to_contain_text("asleep until its next check-in")
    page.locator("#manage-dialog [data-dismiss]").first.click()

    # Gone for days: that comes first, with the day it was last here, and nothing is promised for a next check-in.
    row |= {"available": False, "last_seen": ago(days=3), "battery_percent": 6, "waiting_for_checkin": True}
    row["next_checkin"] = ago(days=3, minutes=-30)
    page.reload()
    day = (datetime.now() - timedelta(days=3)).day
    expect(page.locator(".sdp-name")).to_contain_text("Out of reach")
    expect(page.locator(".sdp-meta")).to_contain_text(re.compile(rf"last seen .*\b{day}\b.* \d\d:\d\d"))
    expect(page.locator(".sdp-gone")).to_contain_text("with 6% battery. It is probably empty now.")
    expect(page.locator("#screen-detail")).not_to_contain_text("at its next check-in")
    page.locator(".side-nav [data-page=dash]").click()
    expect(page.locator(".mini").first).to_contain_text("Out of reach · last seen")
    expect(page.locator(".att-row", has_text="is out of reach")).to_contain_text("probably empty")


def test_battery_advice_fits_the_battery(quiet, app_url):  # noqa: F811
    page, row = quiet, {"battery_percent": 15, "last_seen": ago(minutes=5)}
    update = {"version": "0.2.0", "how": "wifi", "state": None, "problem": None, "charge_first": True}
    row["update"] = {**update, "state": "failed", "problem": "Nothing changed.", "progress": None}
    as_frame(page, row)
    page.goto(app_url)
    battery = page.locator(".att-row", has_text="battery at")
    expect(battery).to_contain_text("Charge it now.")
    expect(battery.get_by_role("button", name="Check in hourly")).to_have_count(0)
    expect(page.locator(".att-row", has_text="was not updated")).to_be_visible()  # not hidden by the battery
    row["battery_percent"] = 35
    page.reload()
    expect(battery.get_by_role("button", name="Check in hourly")).to_be_visible()
    row["charging"] = True
    page.reload()
    expect(page.locator(".att-row", has_text="was not updated")).to_be_visible()
    expect(battery).to_have_count(0)


@pytest.mark.parametrize("width", [375, 1280])
def test_the_app_does_not_answer(quiet, app_url, width):  # noqa: F811
    page = quiet
    page.set_viewport_size({"width": width, "height": 812})
    page.clock.install()
    page.goto(app_url)
    expect(page.locator(".mini").first).to_be_visible()
    line = page.locator("#offline")
    page.route("**/api/**", lambda route: route.abort())
    page.clock.run_for(31000)
    expect(line).to_be_hidden()  # once can be bad luck
    page.clock.run_for(4000)
    expect(line).to_contain_text("E-Ink Studio does not answer.")
    box = line.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width
    line.get_by_role("button", name="Try again").click()
    expect(line).to_be_visible()
    page.unroute("**/api/**")
    page.clock.run_for(12000)
    expect(line).to_be_hidden()
    expect(page.locator("#toast")).to_have_text("E-Ink Studio answers again.")


def test_the_app_is_away_from_the_start(quiet, app_url):  # noqa: F811
    page = quiet
    page.clock.install()
    page.route("**/api/**", lambda route: route.fulfill(status=502, body="Bad gateway"))
    page.goto(app_url)
    expect(page.locator("#offline")).to_contain_text("does not answer")
    page.unroute("**/api/**")
    page.clock.run_for(6000)
    expect(page.locator("#offline")).to_be_hidden()
    expect(page.locator(".mini").first).to_be_visible()


def test_a_new_version_asks_for_a_reload(quiet, app_url):  # noqa: F811
    page = quiet
    page.clock.install()
    page.goto(app_url)
    expect(page.locator(".mini").first).to_be_visible()
    page.route("**/api/devices", lambda route: route.abort())
    page.clock.run_for(35000)
    expect(page.locator("#offline")).to_be_visible()
    page.unroute("**/api/devices")
    page.route("**/api/info", lambda route: route.fulfill(json={**route.fetch().json(), "version": "9.9.9"}))
    page.clock.run_for(8000)
    expect(page.locator("#offline")).to_contain_text("E-Ink Studio was updated.")
    expect(page.locator("#offline").get_by_role("button")).to_have_text("Reload")


def test_unsaved_settings_are_not_lost(quiet, app_url):  # noqa: F811
    page = quiet
    page.goto(app_url + "/#/library")
    screen = page.request.get(app_url + "/api/devices").json()[0]["id"]
    expect(page.locator("#library-items .item").first).to_be_visible()
    page.evaluate(f"location.hash = '#/screens/{screen}/display'")
    form = page.locator("#screen-detail form")
    form.locator("[name=quietFrom]").fill("22:00")
    page.answers = [False, False, True]
    page.locator(".side-nav [data-page=library]").click()
    expect(form.locator("[name=quietFrom]")).to_have_value("22:00")
    page.go_back()
    expect(form.locator("[name=quietFrom]")).to_have_value("22:00")
    page.locator(".side-nav [data-page=library]").click()
    expect(page.locator("#library-items")).to_be_visible()
    assert page.asked == ["Discard unsaved changes?"] * 3  # one question per way out


def test_a_window_asks_before_it_drops_a_playlist(quiet, app_url):  # noqa: F811
    page = quiet
    page.goto(app_url + "/#/playlists")
    window = page.locator("#playlist-dialog")
    page.get_by_role("button", name="New playlist").click()
    page.mouse.click(5, 400)  # nothing typed, nothing asked
    expect(window).to_be_hidden()
    assert not page.asked
    page.get_by_role("button", name="New playlist").click()
    name = page.locator("#playlist-name")
    name.fill("Do not lose this")
    box = name.bounding_box()
    page.mouse.move(box["x"] + 30, box["y"] + 10)
    page.mouse.down()  # selecting text and letting go beside the window is not a click beside it
    page.mouse.move(5, 400)
    page.mouse.up()
    expect(window).to_be_visible()
    assert not page.asked
    page.answers = [False, False, False, True]
    page.mouse.click(5, 400)
    page.keyboard.press("Escape")
    window.get_by_role("button", name="Cancel").click()
    expect(name).to_have_value("Do not lose this")
    window.get_by_role("button", name="Cancel").click()
    expect(window).to_be_hidden()
    assert len(page.asked) == 4


def test_deleting_a_playlist_or_a_rule_can_be_undone(quiet, app_url):  # noqa: F811
    page = quiet
    first_screen(page, app_url)
    page.evaluate(
        """async () => { const { api, json } = await import('/ui/api.js');
          const [item] = await api('designs'), [screen] = await api('devices');
          await api('playlists', json('POST', { name: 'Going', design_ids: [item.id] }));
          await api('rules', json('POST', { name: 'Leaving', design_id: item.id, enabled: true,
            trigger: { type: 'time', at: '18:00' }, target_device_ids: [screen.id] })); }"""
    )
    page.goto(app_url + "/#/playlists")
    page.reload()
    card = page.locator("#library-playlists .pl", has_text="Going")
    card.get_by_role("button", name="Playlist actions").click()
    page.get_by_role("menuitem", name="Delete").click()
    expect(card).to_have_count(0)
    page.locator("#toast").get_by_role("button", name="Undo").click()
    expect(card).to_have_count(1)
    page.locator(".side-nav [data-page=rules]").click()
    rule = page.locator("#rule-list .rule", has_text="Leaving")
    rule.get_by_role("button", name="Delete").click()
    expect(rule).to_have_count(0)
    page.locator("#toast").get_by_role("button", name="Undo").click()
    expect(rule).to_have_count(1)
    assert "stay in your library" in page.asked[0] and "no longer takes over" in page.asked[1]


def test_rules_on_days_with_numbers_and_people(quiet, app_url):  # noqa: F811
    page = quiet
    found = {
        "person": [{"entity_id": "person.sam", "name": "Sam", "state": "home", "attributes": {}}],
        "light": [{"entity_id": "light.hall", "name": "Hall", "state": "on", "attributes": {}}],
    }
    page.route("**/api/info", lambda r: r.fulfill(json={**r.fetch().json(), "mode": "ha_app"}))
    page.route("**/api/home-assistant/**", lambda r: r.fulfill(json=[]))
    page.route(
        "**/api/home-assistant/entities?*",
        lambda r: r.fulfill(json=found.get(r.request.url.split("domain=")[1], [])),
    )
    warm = {"entity_id": "sensor.warm", "name": "Living room", "state": "21.4", "value": "21.4 °C"}
    page.route("**/api/home-assistant/sensors", lambda r: r.fulfill(json=[warm]))
    page.goto(app_url + "/#/rules")

    def new(name):
        page.locator("#new-rule").click()
        page.locator("#rule-name").fill(name)

    def save(name):
        page.get_by_role("button", name="Save rule").click()
        return page.locator("#rule-list .rule", has_text=name)

    new("School")
    page.locator("#rule-trigger-type").select_option("time", force=True)
    page.locator("#rule-at").fill("07:30")
    for day in ("Sat", "Sun"):
        page.locator("#rule-days .tg", has_text=day).click()
    page.locator("#rule-duration").select_option("7200", force=True)
    for box in page.locator("#rule-targets .tg:has(input:checked)").all():
        box.click()
    page.get_by_role("button", name="Save rule").click()
    expect(page.locator("#rule-save-status")).to_have_text("Choose at least one screen.")
    page.locator("#rule-targets .tg").first.click()
    page.locator("#rule-form details summary").click()
    page.locator("#rule-quiet-start").fill("22:00")
    page.get_by_role("button", name="Save rule").click()
    expect(page.locator("#rule-save-status")).to_contain_text("both quiet hours")
    page.locator("#rule-quiet-start").fill("")
    card = save("School")
    expect(card).to_contain_text("Weekdays at 07:30")
    expect(card).to_contain_text("for 2 hours")

    new("Warm")
    page.locator("#rule-entities input").fill("sensor.warm")
    page.locator("#rule-change").select_option("above", force=True)
    expect(page.locator(".trigger-hint")).to_contain_text("Living room is now “21.4”")
    page.locator("#rule-to-state").fill("24.5")
    card = save("Warm")
    expect(card).to_contain_text("Living room goes above 24.5")
    card.get_by_role("button", name="Edit").click()
    expect(page.locator("#rule-to-state")).to_have_value("24.5")
    page.locator("#rule-to-state").fill("20")
    page.answers = [False, True]
    page.locator("#rule-form").get_by_role("button", name="Cancel").click()
    expect(page.locator("#rule-to-state")).to_have_value("20")
    page.locator("#rule-form").get_by_role("button", name="Cancel").click()
    expect(page.locator("#rule-editor")).to_be_hidden()

    new("Away")
    page.locator("#rule-entities input").fill("person.sam")
    page.locator("#rule-to-state").fill("not_home")
    expect(save("Away")).to_contain_text("Sam leaves home")


def test_cancel_puts_a_photo_back(quiet, app_url):  # noqa: F811
    page = quiet
    file = {"name": "p.jpg", "mimeType": "image/jpeg", "buffer": picture(size=(1200, 800))}
    item = page.request.post(app_url + "/api/designs", multipart={"name": "Framed", "file": file}).json()
    look = {
        "mat": {"colour": "black", "size": {"landscape": 0.7}},
        "adjust": {"brightness": 10, "contrast": 5},
    }
    page.request.put(f"{app_url}/api/designs/{item['id']}", data=look)
    kept = ("adjust", "crop", "mat", "colour_style")

    def now():
        saved = next(d for d in library(page, app_url) if d["id"] == item["id"])
        return {key: saved.get(key) for key in kept}

    before = now()
    page.goto(app_url + "/#/library")
    page.locator("#library-items .item", has_text="Framed").locator("img").first.click()
    editor = page.locator("#editor")
    expect(page.locator("#photo-zoom")).to_be_visible()
    editor.get_by_role("button", name="Cancel").click()
    expect(editor).to_be_hidden()
    assert not page.asked  # looking is not changing

    page.locator("#library-items .item", has_text="Framed").locator("img").first.click()
    page.locator("#photo-zoom").fill("200")
    page.locator("#photo-brightness").fill("40")
    page.locator("#mat-colour [data-colour=red]").click()
    page.wait_for_function(
        """async id => { const d = (await (await fetch('/api/designs')).json()).find(d => d.id === id);
          return d.crop?.landscape?.zoom === 2 && d.adjust.brightness === 40 && d.mat.colour === 'red'; }""",
        arg=item["id"],
    )
    page.answers = [False, True]
    page.keyboard.press("Escape")
    expect(editor).to_be_visible()
    editor.get_by_role("button", name="Cancel").click()
    expect(editor).to_be_hidden()
    assert now() == before
    assert page.asked == ["Close without saving your changes?"] * 2


def test_several_photos_become_a_playlist(quiet, app_url):  # noqa: F811
    page = quiet
    page.goto(app_url + "/#/library")
    expect(page.locator("#library-items .item").first).to_be_visible()
    before = len(library(page, app_url))
    files = [
        {"name": f"Trip {i}.jpg", "mimeType": "image/jpeg", "buffer": picture((40 * i, 90, 160))}
        for i in (1, 2, 3)
    ]
    broken = {"name": "Broken.jpg", "mimeType": "image/jpeg", "buffer": b"no picture"}
    page.locator("#quick-upload").set_input_files([*files, broken])
    toast = page.locator("#toast")
    expect(toast).to_contain_text("3 photos added to your library. Not added: Broken.jpg.")
    assert len(library(page, app_url)) == before + 3
    toast.get_by_role("button", name="Make a playlist").click()
    expect(page.locator("#playlist-items .pl-item")).to_have_count(3)
    page.locator("#playlist-name").fill("Trip")
    page.locator("#playlist-dialog").get_by_role("button", name="Save playlist").click()
    expect(page.locator("#library-playlists .pl", has_text="Trip")).to_contain_text("3 items")


def test_the_library_goes_out_and_in(quiet, app_url, tmp_path):  # noqa: F811
    page = quiet
    page.goto(app_url)
    expect(page.locator(".mini").first).to_be_visible()
    items = len(library(page, app_url))
    page.locator("#settings-toggle").click()
    with page.expect_download() as saving:
        page.locator("#library-export").click()
    copy = tmp_path / saving.value.suggested_filename
    assert re.fullmatch(r"eink-studio-library-\d{4}-\d\d-\d\d\.zip", copy.name)
    saving.value.save_as(copy)
    page.locator("#library-file").set_input_files(copy)
    status = page.locator("#library-status")
    expect(status).to_contain_text(f"Added {items} items", timeout=60000)
    assert "Nothing you have is replaced." in page.asked[0]
    assert len(library(page, app_url)) == 2 * items
    other = tmp_path / "other.zip"
    other.write_bytes(b"something else")
    page.locator("#library-file").set_input_files(other)
    expect(status).to_have_text("This is not a library file of E-Ink Studio")


def test_find_a_choice_and_hear_what_went_wrong(quiet, app_url):  # noqa: F811
    page = quiet
    page.goto(app_url)
    expect(page.locator(".mini").first).to_be_visible()
    page.evaluate(
        """async () => { const { api } = await import('/ui/api.js');
          for (const n of 'ABCDEFGHI') { const f = new FormData(); f.set('name', 'Note ' + n);
            f.set('template_id', 'text'); f.set('values', JSON.stringify({ text: n }));
            await api('designs/template', { method: 'POST', body: f }); } }"""
    )
    first_screen(page, app_url)
    page.reload()
    page.get_by_role("button", name="Change content").first.click()
    choices = page.locator(".picker-dialog")
    choices.get_by_role("searchbox").fill("note g")
    expect(choices.locator(".choice-card:visible")).to_have_count(1)
    choices.locator(".choice-card:visible").click()
    page.route("**/api/devices/assign", lambda route: route.fulfill(status=409, json={"detail": "Not now"}))
    choices.get_by_role("button", name="Use", exact=True).click()
    toast = page.locator("#toast")
    expect(toast).to_have_text("Not now")
    box = toast.bounding_box()  # drawn over the open window, not behind it
    spot = [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2]
    page.evaluate("document.querySelector('#toast').style.pointerEvents = 'auto'")
    assert page.evaluate(
        "([x, y]) => { const n = document.elementsFromPoint(x, y); return n[0]?.id }", spot
    ) in (
        "toast",
        "",
    )
    choices.get_by_role("searchbox").fill("nothing like it")
    expect(choices).to_contain_text("Nothing with that name.")


def test_disconnecting_a_source_names_what_stops(quiet, app_url):  # noqa: F811
    page = quiet
    page.route("**/api/sources/ics/status", lambda route: route.fulfill(json={"connected": True}))

    def designs(route):
        rows = route.fetch().json()
        rows[0] |= {"name": "Family", "source_refresh": {"enabled": True, "ics": True}}
        route.fulfill(json=rows)

    page.route("**/api/designs", designs)
    page.goto(app_url)
    expect(page.locator(".mini").first).to_be_visible()
    page.locator("#settings-toggle").click()
    page.answers = [False]
    page.locator(".source-row", has_text="Calendar feed").get_by_role("button", name="Disconnect").click()
    assert "“Family” is no longer updated." in page.asked[0]


def test_a_tap_selects_one_screen(browser, app_url):  # noqa: F811
    context = browser.new_context(viewport={"width": 375, "height": 812}, has_touch=True, is_mobile=True)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(app_url)
    expect(page.locator(".mini").first).to_be_visible()
    names = [screen["name"] for screen in page.request.get(app_url + "/api/devices").json()]
    page.locator(".tabbar [data-page=home]").tap()
    screens, selected = page.locator("#screen-list .device"), page.locator("#screen-list .device.sel")
    expect(screens).to_have_count(len(names))

    def tap(index):  # on the part in sight; the row does not scroll for it
        box = screens.nth(index).bounding_box()
        page.touchscreen.tap(max(box["x"], 0) + 30, box["y"] + 60)

    tap(1)
    expect(selected).to_have_count(1)
    expect(selected).to_contain_text(names[1])
    page.get_by_role("button", name="Select several").tap()
    tap(0)
    expect(selected).to_have_count(2)
    expect(page.locator("#on-screen")).to_contain_text("2 screens")
    page.get_by_role("button", name="Done").tap()
    expect(selected).to_have_count(1)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    context.close()
    assert not errors, errors
