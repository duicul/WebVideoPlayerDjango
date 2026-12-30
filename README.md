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
INTERNAL_SEMANTIC_SEARCH_URL=http://127.0.0.1:8001/utils/semantic_search
OLLAMA_URL=http://127.0.0.1:11434/api/chat
OLLAMA_MODEL=qwen2.5:0.5b
OLLAMA_EMBEDDING_URL=http://127.0.0.1:11434/api/embed
OLLAMA_EMBEDDING_MODEL=nomic-embed-text
CHROMA_PERSIST_DIRECTORY=<optional-index-directory>
CHROMA_COLLECTION=media_catalog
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

## Movie and episode semantic index (RAG prototype)

The index command creates a local ChromaDB vector index from movie and episode
titles, descriptions, categories, and episode show/season context. SQLite
remains the source of truth. The default Chroma index directory is
`WebVideoPlayer/chroma_db/`; it is ignored by Git and can be changed with
`CHROMA_PERSIST_DIRECTORY`.

Install the project dependencies and embedding model, then build the index
from the Django project directory:

```bash
python -m pip install -r requirements.txt
ollama pull nomic-embed-text
cd WebVideoPlayer
python manage.py index_media --reset
```

ChromaDB depends on `onnxruntime`; if installation reports no compatible
distribution, use a Python/platform combination supported by that dependency.
The current Python 3.15 environment could not install its `onnxruntime`
dependency.

Ollama must be running at `OLLAMA_EMBEDDING_URL` while the command runs. The
embedding URL and model can be overridden with the environment variables above.
The command processes the catalog in batches of 32; use `--batch-size` to
change that, or `--collection` to select a different Chroma collection. It
prints the total record count and percentage complete for each batch.
If you select a non-default collection, set `CHROMA_COLLECTION` to the same
name for chat retrieval.

Run `python manage.py index_media` again to upsert current records. Use
`--reset` for a full rebuild; without it, records removed from SQLite remain
in the index. The `--reset` option clears indexed movies and episodes in the
selected collection before rebuilding.

For searches based on media characteristics such as genre, tone, mood, plot,
themes, or setting, chat prefers the `semantic_search` MCP tool. It calls
Django's internal semantic-search endpoint, which embeds the query with the
configured Ollama embedding model, searches the Chroma collection, and resolves
matches to current SQLite media records. The endpoint is protected by the
internal service token. Exact title lookups still use the existing list/search
tools.

The index must exist before semantic search can run. When it is missing or
empty, the endpoint reports that `index_media --reset` must be run. Rebuild the
index after removing catalog items; changed or added records can be upserted by
running `python manage.py index_media` again.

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