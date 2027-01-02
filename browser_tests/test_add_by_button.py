"""A new frame is added with the button of one that is in the app, and the app offers to group the two.

The frames here are imitated, but they call the port for frames of the running app, as real ones do.
"""

import socket
import time

import pytest
from playwright.sync_api import expect
from test_workspace import free_port, running

ASKS = "On your Wi-Fi. Add it here, or press the button on a frame you already have."


class Frame:
    """A frame on the Wi-Fi: it announces itself until it has a key, and tells what is on its panel."""

    def __init__(self, http, door, mac, serial="D6AB12R"):
        self.http, self.door, self.mac, self.serial = http, door, mac, serial
        self.id, self.token, self.etag, self.presses = "picpak-" + mac[-5:], "", "", 0

    def call(self):
        body = {"device_id": self.id, "mac": self.mac, "kind": "picpak_studio", "fw_version": "0.1.17"}
        reply = self.http.post(f"{self.door}/discover", data={**body, "serial": self.serial}).json()
        if reply["registered"]:
            self.id, self.token = reply["device_id"], reply["device_token"]
        return reply["registered"]

    def press(self):
        """One press: fetch, and paint what came back. Returns whether there was something to paint."""
        self.presses += 1
        query = {"button": "right", "button_event_id": self.presses}
        headers = {"Authorization": "Bearer " + self.token}
        if self.etag:
            headers["If-None-Match"] = self.etag
        reply = self.http.get(f"{self.door}/{self.id}/frame", params=query, headers=headers)
        assert reply.status in (200, 304), reply.text()
        if reply.status == 200:
            self.etag = reply.headers["etag"]
        return reply.status == 200

    def knock(self):
        """It felt a tap just now, as from firmware 0.1.18, and tells that."""
        body = {"knock_ms": 300, "knock_mg": 1800}
        headers = {"Authorization": "Bearer " + self.token}
        assert self.http.post(f"{self.door}/{self.id}/status", data=body, headers=headers).ok


def opened(port):
    """The port for frames is a process of its own, which starts a little later than the app."""
    for _ in range(100):
        try:
            return socket.create_connection(("127.0.0.1", port), 1).close()
        except OSError:
            time.sleep(0.1)
    pytest.fail("The port for frames did not open")


@pytest.fixture
def house(page, tmp_path):
    """The app with the port for frames open, one frame on the wall, and a page that may not raise an error."""
    errors, port = [], free_port()
    page.on("pageerror", lambda error: errors.append(str(error)))
    with running(tmp_path, "--frame-port", str(port)) as url:
        opened(port)
        door = f"http://127.0.0.1:{port}/api/v1/device"
        page.new_frame = lambda mac: Frame(page.request, door, mac)
        page.wall, page.app = page.new_frame("02:00:00:00:33:9E"), url
        # An empty screen shows a code that leads to the app, so each frame has an image of its own.
        home = {"url": "http://192.168.1.20:8765/"}
        assert page.request.put(url + "/api/settings/app-address", data=home).ok
        page.wall.call()
        sofa = {"kind": "wifi", "discovery_token": "wifi:02:00:00:00:33:9E", "name": "Sofa"}
        assert page.request.post(url + "/api/devices", data=sofa).status == 201
        assert page.wall.call()
        yield page
    assert not errors, errors


def screens(page):
    return {d["name"]: d for d in page.request.get(page.app + "/api/devices").json()}


def added_with_the_button(page, mac):
    frame = page.new_frame(mac)
    frame.call()
    assert page.wall.press() and page.wall.press()
    assert frame.call()
    return frame


def fits(page):
    return page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


@pytest.mark.parametrize("width", (1280, 375))
def test_the_button_adds_a_frame_and_the_app_offers_to_group_the_two(house, width):
    page = house
    page.set_viewport_size({"width": width, "height": 860})
    new = page.new_frame("02:00:00:00:41:0B")
    new.call()
    page.goto(page.app)
    found = page.locator(".nearby-found:visible")
    expect(found).to_contain_text("picpak-red-41:0B")
    expect(found).to_contain_text(ASKS)
    assert fits(page)

    # The first press brings the question, the second one is the yes. The page follows by itself.
    assert page.wall.press()
    expect(found).to_contain_text(ASKS)
    page.wall.press()
    expect(found).to_contain_text("picpak-red-41:0B is added", timeout=15000)
    expect(found).to_contain_text("With the button of Sofa. Do they hang side by side?")
    expect(found).not_to_contain_text("On your Wi-Fi")
    assert new.call()
    assert fits(page)

    page.locator("[data-page=home]:visible").click()
    expect(page.locator("#screen-list .device .nm").filter(has_text="picpak-red-41:0B")).to_be_visible()
    with page.expect_response("**/api/groups/pairing"):  # from here on it listens
        found.get_by_role("button", name="Group them: Sofa and picpak-red-41:0B").click()
    window = page.locator(".group-dialog")
    say, row = window.get_by_role("status"), window.locator(".group-row li")
    question = "Which one hangs on the left, Sofa or picpak-red-41:0B? Press its button, or choose it below."
    expect(say).to_have_text(question)
    expect(window.get_by_role("button", name="Add ")).to_have_count(2)
    expect(window.get_by_role("button", name="Save")).to_be_disabled()
    assert window.evaluate("d => d.scrollWidth <= d.clientWidth")
    if width == 375:
        window.get_by_role("button", name="Add Sofa").click()
        expect(row).to_have_text(["1Sofa", "2picpak-red-41:0B"])
        window.get_by_role("button", name="Move picpak-red-41:0B to the left").click()
    else:
        new.knock()  # bumped on the way to its button, so the question stays
        page.wait_for_timeout(1500)
        expect(say).to_have_text(question)
        page.wall.knock()  # and now they are tapped against each other
        expect(say).to_contain_text("were tapped together. Which one hangs on the left?")
        new.press()  # it answers in the window, and the other one comes to its right
    expect(row).to_have_text(["1picpak-red-41:0B", "2Sofa"])
    window.get_by_role("button", name="Save").click()
    expect(window).to_have_count(0)
    expect(page.locator(".group-bar").first).to_be_visible()
    expect(page.locator(".nearby-found:visible")).to_have_count(0)
    now = screens(page)
    assert [now[name]["group"]["index"] for name in ("picpak-red-41:0B", "Sofa")] == [0, 1]
    assert now["picpak-red-41:0B"]["added_with"] is None


def test_no_is_kept_and_a_frame_can_come_into_a_group_that_is_there(house):
    page = house
    page.set_viewport_size({"width": 1280, "height": 860})
    added_with_the_button(page, "02:00:00:00:41:0B")
    page.goto(page.app)
    found = page.locator(".nearby-found:visible")
    found.get_by_role("button", name="No, do not group picpak-red-41:0B").click()
    expect(found).to_have_count(0)
    assert screens(page)["picpak-red-41:0B"]["added_with"] is None

    ids = [screens(page)[name]["id"] for name in ("Sofa", "Kitchen")]
    body = {"name": "Long wall", "device_ids": ids, "gap_mm": 20}
    assert page.request.post(page.app + "/api/groups", data=body).status == 201
    added_with_the_button(page, "02:00:00:00:41:0C")
    page.reload()
    expect(found).to_contain_text("picpak-red-41:0C is added")
    expect(found).not_to_contain_text("41:0B")  # the answer about the other one is kept
    expect(found).to_contain_text("With the button of Sofa. Does it hang next to the group Long wall?")
    found.get_by_role("button", name="Add to group: Long wall and picpak-red-41:0C").click()
    window = page.locator(".group-dialog")
    row = window.locator(".group-row li")
    expect(row).to_have_text(["1Sofa", "2Kitchen"])
    expect(window.get_by_role("status")).to_contain_text("Press the button on picpak-red-41:0C, or choose it")
    window.get_by_role("button", name="Add picpak-red-41:0C").click()
    expect(row).to_have_text(["1Sofa", "2Kitchen", "3picpak-red-41:0C"])
    window.get_by_role("button", name="Save").click()
    expect(window).to_have_count(0)
    expect(found).to_have_count(0)
    assert screens(page)["picpak-red-41:0C"]["group"]["index"] == 2

    # What the button did is in the activity of the frame.
    page.goto(f"{page.app}/#/screens/{screens(page)['Sofa']['id']}/activity")
    expect(page.locator("#screen-detail")).to_contain_text("Added the new frame")
    expect(page.locator("#screen-detail")).to_contain_text("Asked whether to add a new frame")
