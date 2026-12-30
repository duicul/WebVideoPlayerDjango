from io import StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.test import SimpleTestCase


class IndexMediaCommandTests(SimpleTestCase):
    @patch(
        "utils.management.commands.index_media.ollama_embeddings",
        return_value=[[0.1, 0.2], [0.3, 0.4]],
    )
    @patch(
        "utils.management.commands.index_media.create_chroma_client"
    )
    def test_indexes_movie_and_episode_metadata(
        self,
        create_chroma_client,
        ollama_embeddings,
    ):
        category = SimpleNamespace(category_name="Sci-Fi")
        movie = SimpleNamespace(
            movie_title="Arrival",
            name="Arrival",
            unique_id="movie-1",
            descr="<p>A linguist meets visitors from space.</p>",
            category=category,
        )
        show = SimpleNamespace(
            name="Orbit",
            category=category,
        )
        season = SimpleNamespace(
            name="Season 1",
            show=show,
        )
        episode = SimpleNamespace(
            movie_title="First Contact",
            name="First Contact",
            unique_id="episode-1",
            descr="<p>A crew encounters an unknown signal.</p>",
            season=season,
        )
        movie_queryset = MagicMock()
        movie_queryset.iterator.return_value = iter([movie])
        episode_queryset = MagicMock()
        episode_queryset.iterator.return_value = iter([episode])
        collection = MagicMock()
        create_chroma_client.return_value.get_or_create_collection.return_value = (
            collection
        )
        output = StringIO()

        with (
            patch(
                "utils.management.commands.index_media.Movie_db.objects."
                "select_related",
                return_value=movie_queryset,
            ),
            patch(
                "utils.management.commands.index_media.Episode_db.objects."
                "select_related",
                return_value=episode_queryset,
            ),
        ):
            call_command("index_media", stdout=output)

        self.assertEqual(
            ollama_embeddings.call_args.args[0],
            [
                "Movie: Arrival\nCategory: Sci-Fi\n"
                "Description: A linguist meets visitors from space.",
                "TV episode: First Contact\nShow: Orbit\nSeason: Season 1\n"
                "Episode: First Contact\nCategory: Sci-Fi\n"
                "Description: A crew encounters an unknown signal.",
            ],
        )
        collection.upsert.assert_called_once()
        indexed = collection.upsert.call_args.kwargs
        self.assertEqual(indexed["ids"], ["movie:movie-1", "episode:episode-1"])
        self.assertEqual(
            [metadata["media_type"] for metadata in indexed["metadatas"]],
            ["movie", "episode"],
        )
        self.assertIn(
            "Embedding and indexing batch 1 (1-2 records).",
            output.getvalue(),
        )
        self.assertIn("Indexed 2 records so far.", output.getvalue())
