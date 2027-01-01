# AI control

An AI app such as Claude can help with E-Ink Studio: "put the weekly menu in the kitchen", "make a playlist for the morning", "is that text large enough?". It is **off** until you switch it on under **Settings → AI control**.

## What you choose

| Switch | What AI can then do |
| --- | --- |
| Allow AI control | Look at the library, playlists and rules, and at the screens you choose. Nothing else |
| Show items and playlists | Put something on a screen, for an hour or until it changes; pause, resume, next |
| Send messages | A short message on a screen, for an hour |
| Make and change items | Texts, agendas, lists, menus, sensors, room temperatures, weather, notes and combinations. No photos or drawings |
| Make and change playlists | Items, order and times |
| Prepare rules | A rule that AI saves is always off, until you switch it on |
| Change screen settings | Name, check-in interval, orientation, quiet hours and night mode |
| Look up your data | Names and current values of sensors, lights, calendars, to-do lists, weather and screen notes |
| On which screens | One switch per screen. New screens start off, and AI does not get the names of the others |
| Also for Assist | Only in Home Assistant, see below |

The app checks this at every call, so a switch works at once. An item or playlist that is also used by a screen AI may not control (on it, in its playlist, in a rule or under its button) cannot be changed by AI.

There are no tools for deleting, firmware, Wi-Fi, passwords, connecting sources, button actions or these settings. What AI did is listed under the switches, and marked *By AI* in the Activity of a screen.

What AI looks at goes to the AI app you connect and to the company behind it. That includes what your items show, such as the appointments in an agenda.

## Connect an AI app

Under **Connected AI apps**, give the app a name and press **Make a key**. Every app gets its own key. You see it once, with the full command for Claude Code; other apps need the address and the key (MCP over streamable HTTP, with the key as bearer token).

- The key opens this address and nothing else: not the rest of E-Ink Studio, and not Home Assistant. A token of Home Assistant does not work here.
- The switches above hold for all connected apps alike.
- The list shows when each key was last used. **Remove** stops a key at once and leaves the others.
- Whoever has the key and can reach the address can do what you allow. E-Ink Studio keeps only a hash of it, so a lost key cannot be shown again: remove the app and make a new one.

**In Home Assistant:** `https://<your Home Assistant>/api/eink_studio/mcp`. Restart Home Assistant once after the update, for the new integration. A wrong key counts as a failed login, so [IP banning](https://www.home-assistant.io/integrations/http/#ip-filtering-and-banning) works here too, if you use it. An app that goes on with a removed key can then get its own computer blocked, so remove the key in that app as well.

**Standalone:** `http://127.0.0.1:8099/api/mcp`. The app itself has no login in this mode, so every program that can reach it can also make a key. Requests from web pages are refused.

**Connected in 0.1.70 or 0.1.71?** That used a token of Home Assistant, which no longer works here. Make a key, connect the app again, and delete the token in Home Assistant.

An AI app asks for its tools when it connects. Connect again after you allowed something new.

## Assist

With *Also for Assist* on, a conversation agent in Home Assistant can get an overview, show an item or playlist, pause or go on, and send a message, within the same switches. Choose **E-Ink Studio** in the settings of the agent, under what it may control. Everyone who can talk to that agent can then do this, also through a voice device without a login.

## For developers

- `ai.py`: the settings, and which screens a change would touch.
- `ai_keys.py`: the keys of the connected apps.
- `ai_tools.py`: the tools. They use the app's own API, so its checks apply too.
- `routes/ai.py`: the MCP server and the address for Assist.
- `ai_access.py` in the integration: the address in Home Assistant. It passes the key on; the app checks it.
