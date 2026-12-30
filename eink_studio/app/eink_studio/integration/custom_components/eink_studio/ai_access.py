"""The way in for AI: an MCP address behind the login of Home Assistant, and a few tools for Assist.

Nothing is decided here. The app checks at every call whether the user has AI switched on, and for what.
"""

from __future__ import annotations

import logging

from homeassistant.components.http import HomeAssistantView
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm

# Tools are described with the library this version of Home Assistant itself uses for them.
vol = getattr(llm, "probatio", None) or llm.vol
_LOGGER = logging.getLogger(__name__)
MAX_REQUEST = 512 * 1024


class McpView(HomeAssistantView):
    """POST: one MCP request, passed on to the app. Home Assistant has checked the token before."""

    url = "/api/eink_studio/mcp"
    name = "api:eink_studio:mcp"
    requires_auth = True

    def __init__(self, hass, domain: str) -> None:
        self._hass, self._domain = hass, domain

    async def post(self, request):
        if not request["hass_user"].is_admin:
            return self.json({"error": "Only an administrator can connect AI to E-Ink Studio."}, 403)
        if (request.content_length or 0) > MAX_REQUEST:
            return self.json({"error": "Request too large."}, 413)
        coordinator = next(iter(self._hass.data.get(self._domain, {}).values()), None)
        if coordinator is None:
            return self.json({"error": "E-Ink Studio is not set up."}, 503)
        body = await request.read()
        if len(body) > MAX_REQUEST:
            return self.json({"error": "Request too large."}, 413)
        try:
            status, answer = await coordinator.api.async_mcp(body)
        except HomeAssistantError as err:
            return self.json({"error": str(err)}, 502)
        return respond(status, answer)


def respond(status: int, body: bytes):
    from aiohttp import web

    return web.Response(status=status, body=body, content_type="application/json" if body else None)


def _validator(schema: dict):
    if "enum" in schema:
        return vol.In(schema["enum"])
    if schema["type"] == "array":
        return [_validator(schema["items"])]
    return {"string": str, "integer": int, "boolean": bool}[schema["type"]]


def parameters(schema: dict):
    """The input of a tool as Home Assistant wants it. Assist only gets tools with plain fields."""
    fields = {}
    for key, value in schema["properties"].items():
        marker = vol.Required if key in schema["required"] else vol.Optional
        fields[marker(key, description=value.get("description"))] = _validator(value)
    return vol.Schema(fields)


class StudioTool(llm.Tool):
    integration = "eink_studio"

    def __init__(self, api, described: dict) -> None:
        self._api = api
        self.name = "eink_" + described["name"]
        self.title = described["title"]
        self.description = described["description"]
        self.parameters = parameters(described["inputSchema"])
        self._name = described["name"]
        if hasattr(llm, "ToolAnnotations"):
            hints = described["annotations"]
            self.annotations = llm.ToolAnnotations(
                read_only=hints["readOnlyHint"], destructive=hints["destructiveHint"], open_world=False
            )

    async def async_call(self, hass, tool_input, llm_context):
        answer = await self._api.async_assist_call(self._name, tool_input.tool_args)
        if hasattr(llm, "ToolResult"):
            return llm.ToolResult(data=answer, error="error" in answer)
        return answer


class StudioApi(llm.API):
    """What a conversation agent can choose besides Assist itself."""

    def __init__(self, hass, domain: str, api) -> None:
        super().__init__(hass=hass, id=domain, name="E-Ink Studio")
        self._studio = api

    async def async_get_api_instance(self, llm_context):
        try:
            found = await self._studio.async_assist_tools()
        except HomeAssistantError as err:
            # The assistant goes on without the screens.
            _LOGGER.debug("No tools for Assist: %s", err)
            found = {"tools": [], "note": "E-Ink Studio cannot be reached now."}
        return llm.APIInstance(
            api=self,
            api_prompt=found["note"],
            llm_context=llm_context,
            tools=[StudioTool(self._studio, described) for described in found["tools"]],
        )


def register_assist(hass, domain: str, api):
    """Offer the tools to conversation agents; returns how to take them away again."""
    try:
        return llm.async_register_api(hass, StudioApi(hass, domain, api))
    except (HomeAssistantError, TypeError, AttributeError):
        # A version of Home Assistant without this, or that does it differently: the screens still work.
        _LOGGER.warning("E-Ink Studio could not offer its tools to Assist", exc_info=True)
        return None
