import json
import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.exceptions import PermissionDenied
from django.test import RequestFactory, SimpleTestCase, override_settings

from mcp_description_server import semantic_search as mcp_semantic_search
from utils.semantic_search import (
    SemanticSearchError,
    search_media_index,
)
from utils import views


class SemanticIndexQueryTests(SimpleTestCase):
    @patch(
        "utils.semantic_search.ollama_embeddings",
        return_value=[[0.1, 0.2, 0.3]],
    )
    @patch("utils.semantic_search.create_chroma_client")
    def test_embeds_query_and_returns_ranked_media_ids(
        self,
        create_chroma_client,
        ollama_embeddings,
    ):
        collection = MagicMock()
        collection.count.return_value = 12
        collection.query.return_value = {
            "metadatas": [[
                {"media_type": "movie", "uuid": "movie-uuid"},
                {"media_type": "episode", "uuid": "episode-uuid"},
            ]],
            "distances": [[0.08, 0.21]],
        }
        create_chroma_client.return_value.get_or_create_collection.return_value = (
            collection
        )

        results = search_media_index("space exploration", 2)

        ollama_embeddings.assert_called_once_with(["space exploration"])
        collection.query.assert_called_once_with(
            query_embeddings=[[0.1, 0.2, 0.3]],
            n_results=2,
            include=["metadatas", "distances"],
        )
        self.assertEqual(
            results,
            [
                {
                    "media_type": "movie",
                    "uuid": "movie-uuid",
                    "distance": 0.08,
                },
                {
                    "media_type": "episode",
                    "uuid": "episode-uuid",
                    "distance": 0.21,
                },
            ],
        )

    @patch("utils.semantic_search.create_chroma_client")
    def test_empty_collection_reports_how_to_build_index(
        self,
        create_chroma_client,
    ):
        collection = (
            create_chroma_client.return_value
            .get_or_create_collection.return_value
        )
        collection.count.return_value = 0

        with self.assertRaisesRegex(SemanticSearchError, "index_media --reset"):
            search_media_index("space exploration")


@override_settings(INTERNAL_SERVICE_TOKEN="internal-test-token")
class SemanticSearchEndpointTests(SimpleTestCase):
    def test_internal_endpoint_resolves_match_to_current_movie_data(self):
        movie = SimpleNamespace(
            movie_title="Orbit",
            name="Orbit",
            unique_id="movie-uuid",
            descr="<p>A stranded pilot explores a distant moon.</p>",
            img_url="/posters/orbit.jpg",
            movie_url="",
            category=SimpleNamespace(category_name="Sci-Fi"),
        )
        request = RequestFactory().get(
            "/utils/semantic_search",
            {"query": "lone pilot on alien moon", "limit": "3"},
            HTTP_X_INTERNAL_SERVICE_TOKEN="internal-test-token",
        )

        with (
            patch(
                "utils.views.search_media_index",
                return_value=[{
                    "media_type": "movie",
                    "uuid": "movie-uuid",
                    "distance": 0.12,
                }],
            ),
            patch(
                "utils.views.Movie_db.objects.select_related"
            ) as select_related,
        ):
            select_related.return_value.get.return_value = movie
            response = views.semantic_search(request)

        self.assertEqual(response.status_code, 200)
        result = json.loads(response.content)[0]
        self.assertEqual(result["title"], "Orbit")
        self.assertEqual(
            result["description"],
            "A stranded pilot explores a distant moon.",
        )
        self.assertEqual(
            result["player_url"],
            "/video_player/?play=movie-uuid&type=movie",
        )
        self.assertEqual(result["similarity"], 0.88)

    def test_internal_endpoint_resolves_match_to_current_episode_data(self):
        show = SimpleNamespace(
            name="Orbit",
            img_url="/posters/orbit.jpg",
            category=SimpleNamespace(category_name="Sci-Fi"),
        )
        episode = SimpleNamespace(
            movie_title="Distant Signal",
            name="Episode 3",
            unique_id="episode-uuid",
            descr="<p>The crew follows a strange transmission.</p>",
            movie_url="",
            season=SimpleNamespace(
                name="Season 1",
                img_url="",
                show=show,
            ),
        )
        request = RequestFactory().get(
            "/utils/semantic_search",
            {"query": "mysterious transmission"},
            HTTP_X_INTERNAL_SERVICE_TOKEN="internal-test-token",
        )

        with (
            patch(
                "utils.views.search_media_index",
                return_value=[{
                    "media_type": "episode",
                    "uuid": "episode-uuid",
                    "distance": 0.2,
                }],
            ),
            patch(
                "utils.views.Episode_db.objects.select_related"
            ) as select_related,
        ):
            select_related.return_value.get.return_value = episode
            response = views.semantic_search(request)

        self.assertEqual(response.status_code, 200)
        result = json.loads(response.content)[0]
        self.assertEqual(result["show_name"], "Orbit")
        self.assertEqual(result["season_name"], "Season 1")
        self.assertEqual(result["episode_name"], "Episode 3")
        self.assertEqual(
            result["player_url"],
            "/video_player/?play=episode-uuid&type=episode",
        )

    def test_endpoint_rejects_missing_internal_authentication(self):
        request = RequestFactory().get(
            "/utils/semantic_search",
            {"query": "space movie"},
        )
        request.session = {}

        with self.assertRaises(PermissionDenied):
            views.semantic_search(request)

    @patch(
        "utils.views.search_media_index",
        side_effect=SemanticSearchError("index missing"),
    )
    def test_endpoint_reports_missing_index(self, search_media_index):
        request = RequestFactory().get(
            "/utils/semantic_search",
            {"query": "space movie"},
            HTTP_X_INTERNAL_SERVICE_TOKEN="internal-test-token",
        )

        response = views.semantic_search(request)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            json.loads(response.content),
            {"error": "index missing"},
        )


class SemanticSearchMCPToolTests(SimpleTestCase):
    @patch.dict(
        os.environ,
        {
            "INTERNAL_SERVICE_TOKEN": "internal-test-token",
            "INTERNAL_SEMANTIC_SEARCH_URL": (
                "http://127.0.0.1:8000/utils/semantic_search"
            ),
        },
    )
    @patch("mcp_description_server.urlopen")
    def test_semantic_tool_calls_internal_endpoint_with_auth(self, urlopen):
        response = MagicMock()
        response.read.return_value = json.dumps([
            {"title": "Orbit", "type": "movie"},
        ]).encode("utf-8")
        response.__enter__.return_value = response
        urlopen.return_value = response

        results = mcp_semantic_search("pilot on alien moon", limit=3)

        request = urlopen.call_args.args[0]
        headers = dict(request.header_items())
        self.assertEqual(results, [{"title": "Orbit", "type": "movie"}])
        self.assertIn("query=pilot+on+alien+moon", request.full_url)
        self.assertIn("limit=3", request.full_url)
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 150)
        self.assertEqual(
            headers.get("X-internal-service-token"),
            "internal-test-token",
        )
