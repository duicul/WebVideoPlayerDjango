from io import StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.test import SimpleTestCase


class IndexMediaCommandTests(SimpleTestCase):
    @patch(
        "utils.management.commands.index_media.ollama_embeddings",
        side_effect=[[[0.1, 0.2]], [[0.3, 0.4]]],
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
        movie_queryset.count.return_value = 1
        movie_queryset.iterator.return_value = iter([movie])
        episode_queryset = MagicMock()
        episode_queryset.count.return_value = 1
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
            call_command("index_media", batch_size=1, stdout=output)

        self.assertEqual(ollama_embeddings.call_count, 2)
        self.assertEqual(
            ollama_embeddings.call_args_list[0].args[0],
            [
                "Movie: Arrival\nCategory: Sci-Fi\n"
                "Description: A linguist meets visitors from space.",
            ],
        )
        self.assertEqual(
            ollama_embeddings.call_args_list[1].args[0],
            [
                "TV episode: First Contact\nShow: Orbit\nSeason: Season 1\n"
                "Episode: First Contact\nCategory: Sci-Fi\n"
                "Description: A crew encounters an unknown signal.",
            ],
        )
        self.assertEqual(collection.upsert.call_count, 2)
        indexed_ids = [
            call.kwargs["ids"][0]
            for call in collection.upsert.call_args_list
        ]
        self.assertEqual(indexed_ids, ["movie:movie-1", "episode:episode-1"])
        self.assertEqual(
            [
                call.kwargs["metadatas"][0]["media_type"]
                for call in collection.upsert.call_args_list
            ],
            ["movie", "episode"],
        )
        self.assertIn(
            "Embedding and indexing batch 1 (1-1 of 2; 50.0%).",
            output.getvalue(),
        )
        self.assertIn("Indexed 1/2 records (50.0%).", output.getvalue())
        self.assertIn("Indexed 2/2 records (100.0%).", output.getvalue())
