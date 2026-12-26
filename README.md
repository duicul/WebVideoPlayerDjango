# WebVideoPlayerDjango

## Local Ollama chat

The chat page uses a local Ollama model and an internal stdio MCP server. The MCP
server is spawned automatically by Django and is not exposed as a browser-
accessible endpoint. Do not start it separately.

Set these environment variables before starting Django:

```text
INTERNAL_HTTP_PORT=8001
INTERNAL_DESCRIPTION_URL=http://127.0.0.1:8001/utils/description
INTERNAL_LIST_ITEMS_URL=http://127.0.0.1:8001/utils/list_items
INTERNAL_SEARCH_DESCRIPTIONS_URL=http://127.0.0.1:8001/utils/search_descriptions
OLLAMA_URL=http://127.0.0.1:11434/api/chat
OLLAMA_MODEL=qwen2.5:0.5b
MCP_TOOL_CALL_LIMIT=3
OLLAMA_MODEL_ROUNDS=10
```

Add trusted HTTPS origins to the Git-ignored
`.csrf-trusted-origins` file, one complete origin per line. The file is created
automatically when Django or `Createuwsgiconfig.py` starts:

```text
https://example-host.example:7700
```

`CSRF_TRUSTED_ORIGINS` accepts a comma-separated list when the app is exposed
through multiple HTTPS hostnames or ports.

`Createuwsgiconfig.py` generates a random `INTERNAL_SERVICE_TOKEN` and embeds
it in the uWSGI environment. Django's `SECRET_KEY` and the internal token are
generated once at runtime and stored in `.runtime-secrets.json`, which is
ignored by Git and secured with owner-only permissions.

`MCP_TOOL_CALL_LIMIT` caps the number of individual MCP tool requests per
Ollama chat response. `OLLAMA_MODEL_ROUNDS` caps model/tool interaction rounds.

The description and list-items endpoints accept the internal token only in the
`X-Internal-Service-Token` header. The MCP server does not receive or forward
browser session cookies. Install the Ollama model separately with:

```text
ollama pull qwen2.5:0.5b
```

The Django process and Ollama run on the same Raspberry Pi, so both use
localhost. The private HTTP socket on port 8001 is only for MCP calls and is
not exposed through nginx.

The native uWSGI configuration uses two workers so the MCP child can call the
private HTTP endpoint while the chat request is running. After changing the
configuration, regenerate and restart it:

```bash
sudo INTERNAL_HTTP_PORT=8001 python3 Createuwsgiconfig.py
sudo systemctl restart nginx
```

`Createuwsgiconfig.py` uses the `python3` executable found at generation time
for the MCP child process. This avoids using the uWSGI binary as a Python
interpreter.