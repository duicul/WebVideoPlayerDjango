from django.test import TestCase
from django.urls import reverse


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
