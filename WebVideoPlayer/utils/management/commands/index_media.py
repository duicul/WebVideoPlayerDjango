from html.parser import HTMLParser
from itertools import chain

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from utils.models import Episode_db, Movie_db
from utils.semantic_search import (
    SemanticSearchError,
    create_chroma_client,
    ollama_embeddings,
)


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


def _batches(items, batch_size):
    batch = []
    for item in items:
        batch.append(item)
        if len(batch) == batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


class Command(BaseCommand):
    help = "Create or update a persistent Chroma index for movies and episodes."

    def add_arguments(self, parser):
        parser.add_argument(
            "--collection",
            default=settings.CHROMA_COLLECTION,
            help="Chroma collection name (default: %(default)s).",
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

        self.stdout.write(
            "Opening collection '%s' in %s."
            % (options["collection"], settings.CHROMA_PERSIST_DIRECTORY)
        )
        try:
            client = create_chroma_client(settings.CHROMA_PERSIST_DIRECTORY)
        except SemanticSearchError as error:
            raise CommandError(str(error)) from error
        collection = client.get_or_create_collection(
            name=options["collection"],
            metadata={"hnsw:space": "cosine"},
        )
        if options["reset"]:
            self.stdout.write("Clearing existing movie and episode records.")
            collection.delete(where={"media_type": "movie"})
            collection.delete(where={"media_type": "episode"})

        movies = Movie_db.objects.select_related("category")
        episodes = Episode_db.objects.select_related("season__show__category")
        total_count = movies.count() + episodes.count()
        self.stdout.write("Found %s media records to index." % total_count)

        records = (
            _movie_record(movie) for movie in movies.iterator()
        )
        episode_records = (
            _episode_record(episode) for episode in episodes.iterator()
        )

        indexed_count = 0
        batch_number = 0
        for batch in _batches(chain(records, episode_records), batch_size):
            batch_number += 1
            batch_end = indexed_count + len(batch)
            progress = (
                min(100.0, batch_end / total_count * 100)
                if total_count
                else 100.0
            )
            self.stdout.write(
                "Embedding and indexing batch %s (%s-%s of %s; %.1f%%)."
                % (
                    batch_number,
                    indexed_count + 1,
                    batch_end,
                    total_count,
                    progress,
                )
            )
            try:
                embeddings = ollama_embeddings(
                    [record["document"] for record in batch]
                )
            except SemanticSearchError as error:
                raise CommandError(str(error)) from error
            collection.upsert(
                ids=[record["id"] for record in batch],
                documents=[record["document"] for record in batch],
                metadatas=[record["metadata"] for record in batch],
                embeddings=embeddings,
            )
            indexed_count += len(batch)
            self.stdout.write(
                "Indexed %s/%s records (%.1f%%)."
                % (
                    indexed_count,
                    total_count,
                    indexed_count / total_count * 100,
                )
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Indexed %s/%s media records (%.1f%%) in collection '%s' "
                "at %s."
                % (
                    indexed_count,
                    total_count,
                    min(100.0, indexed_count / total_count * 100)
                    if total_count
                    else 100.0,
                    options["collection"],
                    settings.CHROMA_PERSIST_DIRECTORY,
                )
            )
        )
