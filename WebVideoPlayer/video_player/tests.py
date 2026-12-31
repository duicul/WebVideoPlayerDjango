import json
from unittest.mock import AsyncMock, MagicMock, patch

from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from video_player.llm import LLMError, _increment_mcp_tool_call_count


class ChatViewTests(TestCase):
    def test_chat_redirects_anonymous_users(self):
        response = self.client.get(reverse("chat"))

        self.assertRedirects(response, "/entry_point", fetch_redirect_response=False)

    def test_chat_renders_for_authenticated_users(self):
        session = self.client.session
        session["username"] = "alice"
        session.save()

        response = self.client.get(reverse("chat"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "chat.html")
        self.assertContains(response, 'id="chatHistory"')
        self.assertContains(response, 'id="chatPrompt"')

    def test_chat_passes_media_context_from_query_string(self):
        session = self.client.session
        session["username"] = "alice"
        session.save()

        response = self.client.get(
            reverse("chat") + "?uuid=movie-uuid&type=movie",
        )

        self.assertContains(response, 'data-media-uuid="movie-uuid"')
        self.assertContains(response, 'data-media-type="movie"')

    @patch("video_player.llm.generate_chat_response", new_callable=AsyncMock)
    def test_chat_post_returns_ollama_response(self, generate_response):
        generate_response.return_value = "A local response"
        session = self.client.session
        session["username"] = "alice"
        session.save()

        response = self.client.post(
            reverse("chat"),
            data=json.dumps({
                "prompt": "Tell me about this movie",
                "media_uuid": "movie-uuid",
                "media_type": "movie",
            }),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"response": "A local response"})
        generate_response.assert_awaited_once_with(
            "Tell me about this movie",
            media_uuid="movie-uuid",
            media_type="movie",
        )

    @patch("video_player.llm.generate_chat_response", new_callable=AsyncMock)
    def test_chat_post_does_not_require_csrf_token(self, generate_response):
        generate_response.return_value = "A local response"
        client = Client(enforce_csrf_checks=True)
        session = client.session
        session["username"] = "alice"
        session.save()

        response = client.post(
            reverse("chat"),
            data=json.dumps({"prompt": "Hello"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"response": "A local response"})


class SearchResultsViewTests(TestCase):
    def test_search_redirects_anonymous_users(self):
        response = self.client.get(reverse("search_results"))

        self.assertRedirects(
            response,
            "/entry_point",
            fetch_redirect_response=False,
        )

    @patch("video_player.views.urlopen")
    def test_search_results_use_internal_endpoint(self, urlopen):
        session = self.client.session
        session["username"] = "alice"
        session.save()
        response_data = MagicMock()
        response_data.read.return_value = json.dumps([
            {
                "title": "Example",
                "category": "Drama",
                "description": "An example description.",
                "url": "/media/example.mp4",
                "player_url": "/video_player/?play=example&type=movie",
                "match_percentage": 100.0,
            }
        ]).encode("utf-8")
        response_data.__enter__.return_value = response_data
        urlopen.return_value = response_data

        response = self.client.get(
            reverse("search_results") + "?contains=example",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "search_results.html")
        self.assertContains(response, "Example")
        request = urlopen.call_args.args[0]
        headers = dict(request.header_items())
        self.assertIn("contains=example", request.full_url)
        self.assertIn("X-internal-service-token", headers)
        self.assertNotIn("Cookie", headers)


class SemanticSearchPageTests(TestCase):
    def test_semantic_search_redirects_anonymous_users(self):
        response = self.client.get(reverse("semantic_search_page"))

        self.assertRedirects(
            response,
            "/entry_point",
            fetch_redirect_response=False,
        )

    @patch("video_player.views.urlopen")
    def test_semantic_search_renders_results_from_internal_endpoint(self, urlopen):
        session = self.client.session
        session["username"] = "alice"
        session.save()
        response_data = MagicMock()
        response_data.read.return_value = json.dumps([
            {
                "title": "Example",
                "category": "Drama",
                "media_type": "movie",
                "media_type_label": "Movie",
                "description": "An example description.",
                "player_url": "/video_player/?play=example&type=movie",
                "similarity": 0.9,
            }
        ]).encode("utf-8")
        response_data.__enter__.return_value = response_data
        urlopen.return_value = response_data

        response = self.client.get(
            reverse("semantic_search_page") + "?query=space%20mystery",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "semantic_search.html")
        self.assertContains(response, 'type="text"')
        self.assertContains(response, "Example")
        request = urlopen.call_args.args[0]
        headers = dict(request.header_items())
        self.assertIn("query=space+mystery", request.full_url)
        self.assertIn("X-internal-service-token", headers)
        self.assertNotIn("Cookie", headers)


@override_settings(MCP_TOOL_CALL_LIMIT=2)
class MCPToolCallLimitTests(SimpleTestCase):
    def test_tool_call_count_is_limited(self):
        self.assertEqual(_increment_mcp_tool_call_count(0), 1)
        self.assertEqual(_increment_mcp_tool_call_count(1), 2)

        with self.assertRaisesRegex(LLMError, "MCP tool-call limit reached"):
            _increment_mcp_tool_call_count(2)
