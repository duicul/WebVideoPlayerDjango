import json
from html.parser import HTMLParser
from itertools import chain
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from utils.models import Episode_db, Movie_db


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        if data.strip():
            self.parts.append(data.strip())


def _plain_text(html):
    parser = _HTMLTextExtractor()
    parser.feed(html or "")
    return " ".join(parser.parts)


def _movie_record(movie):
    title = movie.movie_title or movie.name
    description = _plain_text(movie.descr)
    document = "Movie: %s\nCategory: %s" % (
        title,
        movie.category.category_name,
    )
    if description:
        document += "\nDescription: " + description

    return {
        "id": "movie:%s" % movie.unique_id,
        "document": document,
        "metadata": {
            "media_type": "movie",
            "uuid": movie.unique_id,
            "title": title,
            "category": movie.category.category_name,
        },
    }


def _episode_record(episode):
    show = episode.season.show
    title = episode.movie_title or episode.name
    description = _plain_text(episode.descr)
    document = (
        "TV episode: %s\nShow: %s\nSeason: %s\nEpisode: %s\nCategory: %s"
        % (
            title,
            show.name,
            episode.season.name,
            episode.name,
            show.category.category_name,
        )
    )
    if description:
        document += "\nDescription: " + description

    return {
        "id": "episode:%s" % episode.unique_id,
        "document": document,
        "metadata": {
            "media_type": "episode",
            "uuid": episode.unique_id,
            "title": title,
            "show_name": show.name,
            "season_name": episode.season.name,
            "episode_name": episode.name,
            "category": show.category.category_name,
        },
    }


def _ollama_embeddings(texts):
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
        raise CommandError(
            "Ollama returned HTTP %s: %s" % (error.code, detail)
        )
    except URLError as error:
        raise CommandError("Unable to reach Ollama: %s" % error.reason)
    except json.JSONDecodeError as error:
        raise CommandError("Ollama returned invalid JSON: %s" % error)

    if not isinstance(payload, dict):
        raise CommandError("Ollama returned an invalid embeddings response")
    embeddings = payload.get("embeddings")
    if (
        not isinstance(embeddings, list)
        or len(embeddings) != len(texts)
        or any(not isinstance(embedding, list) for embedding in embeddings)
    ):
        raise CommandError("Ollama returned an invalid embeddings response")
    return embeddings


def _batches(items, batch_size):
    batch = []
    for item in items:
        batch.append(item)
        if len(batch) == batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def _create_chroma_client(path):
    try:
        import chromadb
    except ImportError as error:
        raise CommandError(
            "ChromaDB is not installed. Install project requirements first."
        ) from error
    return chromadb.PersistentClient(path=path)


class Command(BaseCommand):
    help = "Create or update a persistent Chroma index for movies and episodes."

    def add_arguments(self, parser):
        parser.add_argument(
            "--collection",
            default="media_catalog",
            help="Chroma collection name (default: media_catalog).",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=32,
            help="Number of records embedded per Ollama request (default: 32).",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Remove indexed movie and episode records before rebuilding.",
        )

    def handle(self, **options):
        batch_size = options["batch_size"]
        if batch_size < 1:
            raise CommandError("--batch-size must be at least 1")

        client = _create_chroma_client(settings.CHROMA_PERSIST_DIRECTORY)
        collection = client.get_or_create_collection(
            name=options["collection"],
            metadata={"hnsw:space": "cosine"},
        )
        if options["reset"]:
            collection.delete(where={"media_type": "movie"})
            collection.delete(where={"media_type": "episode"})

        records = (
            _movie_record(movie)
            for movie in Movie_db.objects.select_related("category").iterator()
        )
        episode_records = (
            _episode_record(episode)
            for episode in Episode_db.objects.select_related(
                "season__show__category"
            ).iterator()
        )

        indexed_count = 0
        for batch in _batches(chain(records, episode_records), batch_size):
            embeddings = _ollama_embeddings(
                [record["document"] for record in batch]
            )
            collection.upsert(
                ids=[record["id"] for record in batch],
                documents=[record["document"] for record in batch],
                metadatas=[record["metadata"] for record in batch],
                embeddings=embeddings,
            )
            indexed_count += len(batch)

        self.stdout.write(
            self.style.SUCCESS(
                "Indexed %s media records in collection '%s' at %s."
                % (
                    indexed_count,
                    options["collection"],
                    settings.CHROMA_PERSIST_DIRECTORY,
                )
            )
        )
