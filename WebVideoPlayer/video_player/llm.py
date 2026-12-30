import asyncio
import json
import os
import tempfile
import traceback
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


class LLMError(Exception):
    pass


def _ollama_request(payload):
    request = Request(
        settings.OLLAMA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=120) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise LLMError("Ollama returned HTTP %s: %s" % (error.code, detail))
    except URLError as error:
        raise LLMError("Unable to reach Ollama: %s" % error.reason)
    except json.JSONDecodeError as error:
        raise LLMError("Ollama returned invalid JSON: %s" % error)


async def _ollama_chat(messages, tools):
    payload = {
        "model": settings.OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
    }
    if tools:
        payload["tools"] = tools
    return await asyncio.to_thread(_ollama_request, payload)


def _ollama_tools(mcp_tools):
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.inputSchema,
            },
        }
        for tool in mcp_tools
    ]


def _tool_result_text(result):
    if result.structuredContent:
        return json.dumps(result.structuredContent)
    return "\n".join(
        item.text
        for item in result.content
        if getattr(item, "type", None) == "text"
    )


def _format_exception(error):
    if isinstance(error, BaseExceptionGroup):
        parts = [
            "%s: %s" % (type(error).__name__, str(error))
        ]
        for sub_error in error.exceptions:
            parts.append(_format_exception(sub_error))
        return " | ".join(parts)

    detail = "%s: %s" % (type(error).__name__, str(error))
    trace = "".join(traceback.format_exception(error)).strip()
    if trace:
        detail += " | " + trace
    return detail


def _increment_mcp_tool_call_count(count):
    if count >= settings.MCP_TOOL_CALL_LIMIT:
        raise LLMError(
            "MCP tool-call limit reached (%s)"
            % settings.MCP_TOOL_CALL_LIMIT
        )
    return count + 1


async def generate_chat_response(prompt, media_uuid=None, media_type=None):
    if not settings.INTERNAL_SERVICE_TOKEN:
        raise LLMError("INTERNAL_SERVICE_TOKEN is not configured")

    server_path = Path(settings.BASE_DIR) / "mcp_description_server.py"
    if not server_path.is_file():
        raise LLMError("MCP server script does not exist: %s" % server_path)
    server_env = os.environ.copy()
    server_env["INTERNAL_SERVICE_TOKEN"] = settings.INTERNAL_SERVICE_TOKEN
    server_env["INTERNAL_DESCRIPTION_URL"] = settings.INTERNAL_DESCRIPTION_URL
    server_env["INTERNAL_LIST_ITEMS_URL"] = settings.INTERNAL_LIST_ITEMS_URL
    server_env["INTERNAL_SEARCH_DESCRIPTIONS_URL"] = (
        settings.INTERNAL_SEARCH_DESCRIPTIONS_URL
    )
    server_env["INTERNAL_SEMANTIC_SEARCH_URL"] = (
        settings.INTERNAL_SEMANTIC_SEARCH_URL
    )
    server_params = StdioServerParameters(
        command=settings.MCP_PYTHON_EXECUTABLE,
        args=[str(server_path)],
        env=server_env,
    )

    system_prompt = (
        "You are a concise assistant for the Web Video Player. "
        "Use get_media_description when the user asks about the current media "
        "and its description. "
        "Use semantic_search when the user asks to find or recommend a "
        "movie or episode by plot, premise, theme, character, setting, mood, "
        "scene, or another description, even when they do not know the title. "
        "For semantic_search, turn the user's request into a focused search "
        "string "
        "with multiple meaningful words. Use context to add likely synonyms "
        "and related concepts, not only exact words from the request. For "
        "example, a request about a lonely robot on Mars can search for "
        "'lonely robot Mars space exploration'. If semantic results are not "
        "useful, try search_descriptions with concise literal terms. "
        "Use list_media_items for title lookup or browsing movies, shows, or "
        "seasons. Its contains argument searches titles, while "
        "search_descriptions searches movie and episode descriptions by "
        "literal terms. "
        "If the user does not specify a media type for list_media_items, call "
        "it without the type argument to search everywhere. "
        "For list_media_items, type must be exactly 'movie', 'show', or "
        "'season'. Do not call a search tool for general knowledge questions "
        "or for requests that can be answered without looking in the media "
        "library."
    )
    if media_uuid and media_type:
        system_prompt += (
            " Current media context: uuid=%s, type=%s."
            % (media_uuid, media_type)
        )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]

    with tempfile.TemporaryFile(
        mode="w+",
        encoding="utf-8",
    ) as server_stderr:
        try:
            async with stdio_client(
                server_params,
                errlog=server_stderr,
            ) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    tool_list = await session.list_tools()
                    ollama_tools = _ollama_tools(tool_list.tools)
                    mcp_tool_call_count = 0

                    for _ in range(settings.OLLAMA_MODEL_ROUNDS):
                        response = await _ollama_chat(messages, ollama_tools)
                        message = response.get("message", {})
                        tool_calls = message.get("tool_calls", [])
                        if not tool_calls:
                            content = message.get("content", "").strip()
                            if not content:
                                raise LLMError("Ollama returned an empty response")
                            return content

                        messages.append(message)
                        for tool_call in tool_calls:
                            function = tool_call.get("function", {})
                            tool_name = function.get("name")
                            arguments = function.get("arguments", {})
                            if isinstance(arguments, str):
                                arguments = json.loads(arguments)
                            if tool_name not in (
                                "get_media_description",
                                "list_media_items",
                                "search_descriptions",
                                "semantic_search",
                            ):
                                raise LLMError("Ollama requested an unknown tool")

                            mcp_tool_call_count = _increment_mcp_tool_call_count(
                                mcp_tool_call_count
                            )
                            result = await session.call_tool(tool_name, arguments)
                            if result.isError:
                                raise LLMError(
                                    "MCP tool %s returned an error: %s"
                                    % (tool_name, _tool_result_text(result))
                                )
                            messages.append({
                                "role": "tool",
                                "tool_name": tool_name,
                                "content": _tool_result_text(result),
                            })
        except LLMError:
            raise
        except Exception as error:
            server_stderr.flush()
            server_stderr.seek(0)
            stderr = server_stderr.read().strip()
            exception_detail = _format_exception(error)
            stderr_detail = stderr[-2000:]
            detail = exception_detail
            if stderr_detail:
                detail += "; MCP stderr: " + stderr_detail
            raise LLMError(
                "MCP server failed to start or initialize: %s" % detail
            ) from error

    raise LLMError("Ollama exceeded the model round limit")
