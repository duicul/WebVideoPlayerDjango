(function () {
    "use strict";

    var form = document.getElementById("chatForm");
    var history = document.getElementById("chatHistory");
    var prompt = document.getElementById("chatPrompt");
    var sendButton = document.getElementById("chatSend");
    var status = document.getElementById("chatStatus");
    var csrfToken = form ? form.querySelector("[name=csrfmiddlewaretoken]") : null;
    var chatCard = form ? form.closest(".chat-card") : null;
    var maxAssistantResponseLength = 10000;

    if (!form || !history || !prompt || !sendButton || !status || !csrfToken || !chatCard) {
        return;
    }

    function appendMessage(role, message) {
        history.value += "\n\n" + role + ": " + message;
        history.scrollTop = history.scrollHeight;
    }

    function limitAssistantResponse(response) {
        var text = String(response || "");
        if (text.length <= maxAssistantResponseLength) {
            return text;
        }

        var truncationNotice = "\n\n[Response truncated to 10,000 characters]";
        return text.slice(
            0,
            maxAssistantResponseLength - truncationNotice.length
        ) + truncationNotice;
    }

    async function postChat(message) {
        var response = await fetch(chatCard.dataset.chatUrl, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": csrfToken.value
            },
            body: JSON.stringify({
                prompt: message,
                media_uuid: chatCard.dataset.mediaUuid || null,
                media_type: chatCard.dataset.mediaType || null
            })
        });
        var rawResponse = await response.text();
        var payload;

        try {
            payload = JSON.parse(rawResponse);
        } catch (parseError) {
            var responsePreview = rawResponse.trim().slice(
                0,
                maxAssistantResponseLength
            );
            throw new Error(
                "HTTP " + response.status +
                " returned a non-JSON response" +
                (responsePreview ? ": " + responsePreview : "")
            );
        }

        return { response: response, payload: payload };
    }

    async function refreshCsrfToken() {
        var response = await fetch(chatCard.dataset.chatUrl, {
            credentials: "same-origin",
            cache: "no-store"
        });
        var html = await response.text();
        var page = new DOMParser().parseFromString(html, "text/html");
        var freshToken = page.querySelector("[name=csrfmiddlewaretoken]");

        if (!freshToken) {
            throw new Error("Unable to refresh the chat session");
        }

        csrfToken.value = freshToken.value;
    }

    form.addEventListener("submit", async function (event) {
        event.preventDefault();

        var message = prompt.value.trim();
        if (!message) {
            return;
        }

        appendMessage("You", message);
        prompt.value = "";
        sendButton.disabled = true;
        status.textContent = "Thinking...";

        try {
            var result = await postChat(message);
            if (
                result.response.status === 403 &&
                result.payload.error &&
                result.payload.error.indexOf("CSRF") !== -1
            ) {
                status.textContent = "Refreshing session...";
                await refreshCsrfToken();
                result = await postChat(message);
            }

            if (!result.response.ok) {
                throw new Error(result.payload.error || "Chat request failed");
            }
            appendMessage(
                "Assistant",
                limitAssistantResponse(result.payload.response)
            );
            status.textContent = "Ready";
        } catch (error) {
            appendMessage("Assistant", "Error: " + error.message);
            status.textContent = "Error";
        } finally {
            sendButton.disabled = false;
            prompt.focus();
        }
    });
}());
