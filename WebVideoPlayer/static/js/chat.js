(function () {
    "use strict";

    var form = document.getElementById("chatForm");
    var history = document.getElementById("chatHistory");
    var prompt = document.getElementById("chatPrompt");

    if (!form || !history || !prompt) {
        return;
    }

    function appendMessage(role, message) {
        history.value += "\n\n" + role + ": " + message;
        history.scrollTop = history.scrollHeight;
    }

    form.addEventListener("submit", function (event) {
        event.preventDefault();

        var message = prompt.value.trim();
        if (!message) {
            return;
        }

        appendMessage("You", message);
        prompt.value = "";
        prompt.focus();

        window.setTimeout(function () {
            appendMessage("Assistant", "I received your message. Connect a language model service to generate a response.");
        }, 250);
    });
}());
