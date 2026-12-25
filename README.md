# WebVideoPlayerDjango

## Local Ollama chat

The chat page uses a local Ollama model and an internal stdio MCP server. The MCP
server is not exposed as a browser-accessible endpoint.

Set these environment variables before starting Django:

```text
INTERNAL_SERVICE_TOKEN=<long-random-secret>
INTERNAL_HTTP_PORT=8001
INTERNAL_DESCRIPTION_URL=http://127.0.0.1:8001/utils/description
INTERNAL_LIST_ITEMS_URL=http://127.0.0.1:8001/utils/list_items
OLLAMA_URL=http://127.0.0.1:11434/api/chat
OLLAMA_MODEL=qwen2.5:0.5b
```

The description and list-items endpoints accept the internal token only in the
`X-Internal-Service-Token` header. The MCP server does not receive or forward
browser session cookies. Install the Ollama model separately with:

```text
ollama pull qwen2.5:0.5b
```

The Django process and Ollama run on the same Raspberry Pi, so both use
localhost. The private HTTP socket on port 8001 is only for MCP calls and is
not exposed through nginx.

The native uWSGI configuration uses one worker to keep memory available for
Ollama. After changing the configuration, regenerate and restart it:

```bash
sudo INTERNAL_HTTP_PORT=8001 python3 Createuwsgiconfig.py
sudo systemctl restart nginx
```