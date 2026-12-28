"""Content-based path parameters retain their JSON representation on the wire."""

import json
from typing import Any
from urllib.parse import unquote

import httpx2
import pytest

from fastmcp import Client, FastMCP
from fastmcp.server.providers.openapi.routing import MCPType, RouteMap


def make_spec(
    version: str,
    content_type: str = "application/json",
    schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "openapi": version,
        "info": {"title": "JSON path parameters", "version": "1"},
        "paths": {
            "/stock/{key}": {
                "get": {
                    "operationId": "lookup",
                    "parameters": [
                        {
                            "name": "key",
                            "in": "path",
                            "required": True,
                            "content": {content_type: {"schema": schema or {}}},
                        }
                    ],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }


async def capture_paths(
    spec: dict[str, Any], arguments: list[dict[str, Any]]
) -> list[str]:
    paths: list[str] = []

    def capture(request: httpx2.Request) -> httpx2.Response:
        paths.append(unquote(request.url.raw_path.decode()))
        return httpx2.Response(200, json={"ok": True})

    async with httpx2.AsyncClient(
        base_url="https://example.test",
        transport=httpx2.MockTransport(capture),
    ) as http:
        async with Client(
            FastMCP.from_openapi(openapi_spec=spec, client=http)
        ) as client:
            for args in arguments:
                await client.call_tool("lookup", args)
    return paths


@pytest.mark.parametrize("version", ["3.0.3", "3.1.0"])
@pytest.mark.parametrize(
    "value",
    [
        "42",
        [2, 3],
        {"zone": "A", "bin": 3},
        "é & =?",
        "..",
        True,
        42,
    ],
)
async def test_json_path_is_one_encoded_value(version: str, value: Any) -> None:
    paths = await capture_paths(make_spec(version), [{"key": value}])
    assert paths[0].startswith("/stock/")
    decoded = json.loads(paths[0].removeprefix("/stock/"))
    assert decoded == value
    assert type(decoded) is type(value)


@pytest.mark.parametrize(
    "content_type", ["application/problem+json", "application/json; charset=utf-8"]
)
async def test_json_media_types(content_type: str) -> None:
    paths = await capture_paths(make_spec("3.1.0", content_type), [{"key": {"q": 1}}])
    assert json.loads(paths[0].removeprefix("/stock/")) == {"q": 1}


async def test_plain_text_content_is_unchanged() -> None:
    paths = await capture_paths(make_spec("3.1.0", "text/plain"), [{"key": "42"}])
    assert paths[0] == "/stock/42"


async def test_schema_path_parameter_is_unchanged() -> None:
    spec = make_spec("3.1.0")
    parameter = spec["paths"]["/stock/{key}"]["get"]["parameters"][0]
    del parameter["content"]
    parameter["schema"] = {"type": "string"}
    paths = await capture_paths(spec, [{"key": "42"}])
    assert paths[0] == "/stock/42"


async def capture_template_paths(spec: dict[str, Any], uris: list[str]) -> list[str]:
    paths: list[str] = []

    def capture(request: httpx2.Request) -> httpx2.Response:
        paths.append(unquote(request.url.raw_path.decode()))
        return httpx2.Response(200, json={"ok": True})

    async with httpx2.AsyncClient(
        base_url="https://example.test",
        transport=httpx2.MockTransport(capture),
    ) as http:
        async with Client(
            FastMCP.from_openapi(
                openapi_spec=spec,
                client=http,
                route_maps=[
                    RouteMap(methods=["GET"], mcp_type=MCPType.RESOURCE_TEMPLATE)
                ],
            )
        ) as client:
            for uri in uris:
                await client.read_resource(uri)
    return paths


@pytest.mark.parametrize("version", ["3.0.3", "3.1.0"])
async def test_resource_template_integer_param_stays_a_json_number(
    version: str,
) -> None:
    spec = make_spec(version, schema={"type": "integer"})
    [path] = await capture_template_paths(spec, ["resource://lookup/42"])
    assert path == "/stock/42"
    assert json.loads(path.removeprefix("/stock/")) == 42


async def test_resource_template_number_param_stays_a_json_number() -> None:
    spec = make_spec("3.1.0", schema={"type": "number"})
    [path] = await capture_template_paths(spec, ["resource://lookup/1.5"])
    assert path == "/stock/1.5"
    assert json.loads(path.removeprefix("/stock/")) == 1.5


async def test_resource_template_string_param_is_json_encoded() -> None:
    spec = make_spec("3.1.0", schema={"type": "string"})
    [path] = await capture_template_paths(spec, ["resource://lookup/42"])
    assert path == '/stock/"42"'
    assert json.loads(path.removeprefix("/stock/")) == "42"
