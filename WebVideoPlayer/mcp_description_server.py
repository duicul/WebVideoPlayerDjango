import json
import os
from html.parser import HTMLParser
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from mcp.server.fastmcp import FastMCP


mcp = FastMCP("web-video-player-data")


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _html_to_text(html):
    parser = _HTMLTextExtractor()
    parser.feed(html)
    return " ".join(part.strip() for part in parser.parts if part.strip())


def _request_internal_json(url, params):
    token = os.environ.get("INTERNAL_SERVICE_TOKEN")
    if not token or not url:
        raise RuntimeError("Internal description service is not configured")

    query = urlencode(params)
    request = Request(
        url + "?" + query,
        headers={
            "Accept": "application/json",
            "X-Internal-Service-Token": token,
        },
    )

    with urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def get_media_description(uuid: str, type: str) -> dict:
    if type not in ("movie", "episode"):
        raise ValueError("type must be 'movie' or 'episode'")
    if not uuid:
        raise ValueError("uuid is required")

    payload = _request_internal_json(
        os.environ.get("INTERNAL_DESCRIPTION_URL"),
        {"uuid": uuid, "type": type},
    )

    if not isinstance(payload, list) or len(payload) != 1:
        raise RuntimeError("Description endpoint returned no media description")

    item = payload[0]
    return {
        "name": item.get("name", ""),
        "description": _html_to_text(item.get("descript_html", "")),
    }


def list_media_items(
    type: str,
    category: str = "",
    uuid: str = "",
) -> list:
    if type not in ("movie", "show", "season"):
        raise ValueError("type must be 'movie', 'show', or 'season'")
    if type in ("movie", "show") and not category:
        raise ValueError("category is required for movies and shows")
    if type == "season" and not uuid:
        raise ValueError("uuid is required for seasons")

    params = {"type": type}
    if category:
        params["category"] = category
    if uuid:
        params["uuid"] = uuid

    payload = _request_internal_json(
        os.environ.get("INTERNAL_LIST_ITEMS_URL"),
        params,
    )
    if not isinstance(payload, (list, dict)):
        raise RuntimeError("List items endpoint returned invalid JSON")
    return payload


mcp.tool(
    name="get_media_description",
    description="Get the stored description for a movie or episode.",
)(get_media_description)

mcp.tool(
    name="list_media_items",
    description="List movies, shows, or episodes using the media library.",
)(list_media_items)


if __name__ == "__main__":
    mcp.run(transport="stdio")
