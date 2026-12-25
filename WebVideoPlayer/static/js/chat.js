(function () {
    "use strict";

    var form = document.getElementById("chatForm");
    var history = document.getElementById("chatHistory");
    var prompt = document.getElementById("chatPrompt");
    var sendButton = document.getElementById("chatSend");
    var status = document.getElementById("chatStatus");
    var csrfToken = form ? form.querySelector("[name=csrfmiddlewaretoken]") : null;

    if (!form || !history || !prompt || !sendButton || !status || !csrfToken) {
        return;
    }

    function appendMessage(role, message) {
        history.value += "\n\n" + role + ": " + message;
        history.scrollTop = history.scrollHeight;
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
            var response = await fetch(form.closest(".chat-card").dataset.chatUrl, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfToken.value
                },
                body: JSON.stringify({
                    prompt: message,
                    media_uuid: form.closest(".chat-card").dataset.mediaUuid || null,
                    media_type: form.closest(".chat-card").dataset.mediaType || null
                })
            });
            var rawResponse = await response.text();
            var payload;
            try {
                payload = JSON.parse(rawResponse);
            } catch (parseError) {
                var responsePreview = rawResponse.trim().slice(0, 120);
                throw new Error(
                    "HTTP " + response.status +
                    " returned a non-JSON response" +
                    (responsePreview ? ": " + responsePreview : "")
                );
            }
            if (!response.ok) {
                throw new Error(payload.error || "Chat request failed");
            }
            appendMessage("Assistant", payload.response);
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
