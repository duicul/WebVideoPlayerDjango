import json
import os
from html.parser import HTMLParser
from typing import Literal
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


def _request_internal_json(url, params, timeout=10):
    token = os.environ.get("INTERNAL_SERVICE_TOKEN")
    if not token or not url:
        raise RuntimeError("Internal media service is not configured")

    query = urlencode(params)
    request = Request(
        url + "?" + query,
        headers={
            "Accept": "application/json",
            "X-Internal-Service-Token": token,
        },
    )

    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def get_media_description(
    uuid: str,
    type: Literal["movie", "episode"],
) -> dict:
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
    type: Literal["movie", "show", "season"] | None = None,
    category: str = "",
    uuid: str = "",
    contains: str = "",
) -> dict | list:
    if type is None:
        payload = _request_internal_json(
            os.environ.get("INTERNAL_LIST_ITEMS_URL"),
            {"contains": contains} if contains else {},
        )
        if not isinstance(payload, dict):
            raise RuntimeError("List items endpoint returned invalid JSON")
        return payload

    normalized_type = {
        "movies": "movie",
        "tv": "show",
        "tv show": "show",
        "tv shows": "show",
        "shows": "show",
        "seasons": "season",
    }.get(type.lower(), type)

    if normalized_type not in ("movie", "show", "season"):
        raise ValueError("type must be 'movie', 'show', or 'season'")
    type = normalized_type

    if type in ("movie", "show") and not category:
        raise ValueError("category is required for movies and shows")
    if type == "season" and not uuid:
        raise ValueError("uuid is required for seasons")

    params = {"type": type}
    if category:
        params["category"] = category
    if uuid:
        params["uuid"] = uuid
    if contains:
        params["contains"] = contains

    payload = _request_internal_json(
        os.environ.get("INTERNAL_LIST_ITEMS_URL"),
        params,
    )
    if not isinstance(payload, (list, dict)):
        raise RuntimeError("List items endpoint returned invalid JSON")
    return payload


def search_descriptions(contains: str) -> list:
    if not contains or not contains.strip():
        raise ValueError("contains is required")

    payload = _request_internal_json(
        os.environ.get("INTERNAL_SEARCH_DESCRIPTIONS_URL"),
        {"contains": contains.strip()},
    )
    if not isinstance(payload, list):
        raise RuntimeError("Description search endpoint returned invalid JSON")
    return payload


def semantic_search(query: str, limit: int = 5) -> list:
    if not query or not query.strip():
        raise ValueError("query is required")
    if not 1 <= limit <= 10:
        raise ValueError("limit must be between 1 and 10")

    payload = _request_internal_json(
        os.environ.get("INTERNAL_SEMANTIC_SEARCH_URL"),
        {"query": query.strip(), "limit": limit},
        timeout=150,
    )
    if isinstance(payload, dict) and payload.get("error"):
        raise RuntimeError("Semantic search failed: %s" % payload["error"])
    if not isinstance(payload, list):
        raise RuntimeError("Semantic search endpoint returned invalid JSON")
    return payload


mcp.tool(
    name="get_media_description",
    description="Get the stored description for a movie or episode.",
)(get_media_description)

#mcp.tool(
#    name="list_media_items",
#    description=(
#        "Browse movies, shows, or seasons by title, category, or hierarchy. "
#        "Use semantic_search for free-text media characteristics."
#    ),
#)(list_media_items)

#mcp.tool(
#    name="search_descriptions",
#    description=(
#        "Search movie and episode descriptions for literal keywords or an "
#        "exact phrase. Use semantic_search first for descriptive media "
#        "characteristics."
#    ),
#)(search_descriptions)

mcp.tool(
    name="semantic_search",
    description=(
        "Primary tool for finding movies and episodes by characteristics "
        "such as genre, tone, mood, era, setting, themes, plot, characters, "
        "or combinations of traits. Prefer this over literal keyword search "
        "for natural-language descriptions."
    ),
)(semantic_search)


if __name__ == "__main__":
    mcp.run(transport="stdio")
