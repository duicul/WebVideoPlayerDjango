import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings


class SemanticSearchError(Exception):
    pass


def ollama_embeddings(texts):
    request = Request(
        settings.OLLAMA_EMBEDDING_URL,
        data=json.dumps({
            "model": settings.OLLAMA_EMBEDDING_MODEL,
            "input": texts,
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=120) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise SemanticSearchError(
            "Ollama returned HTTP %s: %s" % (error.code, detail)
        ) from error
    except URLError as error:
        raise SemanticSearchError(
            "Unable to reach Ollama: %s" % error.reason
        ) from error
    except json.JSONDecodeError as error:
        raise SemanticSearchError(
            "Ollama returned invalid JSON: %s" % error
        ) from error

    if not isinstance(payload, dict):
        raise SemanticSearchError(
            "Ollama returned an invalid embeddings response"
        )
    embeddings = payload.get("embeddings")
    if (
        not isinstance(embeddings, list)
        or len(embeddings) != len(texts)
        or any(not isinstance(embedding, list) for embedding in embeddings)
    ):
        raise SemanticSearchError(
            "Ollama returned an invalid embeddings response"
        )
    return embeddings


def create_chroma_client(path):
    try:
        import chromadb
    except ImportError as error:
        raise SemanticSearchError(
            "ChromaDB is not installed. Install project requirements first."
        ) from error
    return chromadb.PersistentClient(path=path)


def search_media_index(query, limit=5):
    query = query.strip()
    if not query:
        raise SemanticSearchError("A semantic search query is required")
    if not 1 <= limit <= 10:
        raise SemanticSearchError("Search limit must be between 1 and 10")

    client = create_chroma_client(settings.CHROMA_PERSIST_DIRECTORY)
    collection = client.get_or_create_collection(
        name=settings.CHROMA_COLLECTION,
        metadata={"hnsw:space": "cosine"},
    )
    indexed_count = collection.count()
    if not indexed_count:
        raise SemanticSearchError(
            "The semantic media index is empty. Run "
            "'python manage.py index_media --reset' to create it."
        )

    query_embedding = ollama_embeddings([query])[0]
    matches = collection.query(
        query_embeddings=[query_embedding],
        n_results=min(limit, indexed_count),
        include=["metadatas", "distances"],
    )
    metadata_rows = matches.get("metadatas") or [[]]
    distance_rows = matches.get("distances") or [[]]
    if not metadata_rows or not distance_rows:
        return []

    results = []
    for metadata, distance in zip(metadata_rows[0], distance_rows[0]):
        if (
            isinstance(metadata, dict)
            and metadata.get("media_type") in ("movie", "episode")
            and metadata.get("uuid")
        ):
            results.append({
                "media_type": metadata["media_type"],
                "uuid": metadata["uuid"],
                "distance": float(distance),
            })
    return results
