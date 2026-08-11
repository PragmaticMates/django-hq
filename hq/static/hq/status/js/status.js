// Status page behaviour: the pipeline bar, and the cards <-> JSON switch.

(function () {
    "use strict";

    // Sizing the pipeline segments. flex-grow rather than a percentage width so the two segments
    // always fill the track exactly, whatever the ratio between them; the CSS min-width keeps a
    // near-instant stage from vanishing altogether.
    document.querySelectorAll(".hq-seg").forEach(function (segment) {
        segment.style.flexGrow = segment.dataset.seconds || 0;
    });

    // Escaping happens BEFORE highlighting, and the highlighter only ever matches the escaped
    // text. A commit subject is free to contain "<script>" -- it reaches here as JSON data, and
    // this is the only thing standing between it and innerHTML.
    function escapeHtml(text) {
        return text.replace(/[&<>]/g, function (character) {
            return {"&": "&amp;", "<": "&lt;", ">": "&gt;"}[character];
        });
    }

    function highlight(json) {
        return escapeHtml(json).replace(
            /("(\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false|null)\b|-?\d+(\.\d*)?([eE][+-]?\d+)?)/g,
            function (match) {
                var kind = "num";
                if (/^"/.test(match)) {
                    kind = /:$/.test(match) ? "key" : "str";
                } else if (/true|false|null/.test(match)) {
                    kind = "lit";
                }
                return '<span class="js-' + kind + '">' + match + "</span>";
            }
        );
    }

    var toggle = document.querySelector(".hq-raw-toggle");
    var output = document.getElementById("hq-json");
    var cards = document.getElementById("hq-cards");
    if (!toggle || !output || !cards) return;

    var label = toggle.querySelector(".hq-raw-label");
    var loaded = false;
    var busy = false;

    // How long the CSS says a panel takes to fade. Read from the stylesheet rather than written
    // twice, so the two can never drift out of step.
    var FADE = parseFloat(getComputedStyle(cards).transitionDuration) * 1000 || 0;

    // Fading out is the leaving panel's own class; the incoming one starts faded and is un-faded
    // after a forced reflow, which is what makes the browser treat the change as a transition
    // rather than a jump. Deliberately not requestAnimationFrame: a backgrounded tab never runs
    // one, and the page would be left mid-swap.
    function fadeOut(panel, done) {
        panel.classList.add("is-faded");
        setTimeout(function () {
            panel.hidden = true;
            panel.classList.remove("is-faded");
            done();
        }, FADE);
    }

    function fadeIn(panel) {
        panel.classList.add("is-faded");
        panel.hidden = false;
        void panel.offsetHeight;
        panel.classList.remove("is-faded");
    }

    toggle.addEventListener("click", function () {
        if (busy) return;  // a second click mid-fade would cross the two panels over
        busy = true;

        var showingJson = output.hidden;
        toggle.setAttribute("aria-expanded", String(showingJson));
        label.textContent = showingJson ? toggle.dataset.labelHide : toggle.dataset.labelShow;

        // Fetched once. Most of these facts come from the image and the container and do not
        // change while the page is open; uptime does, and re-reading it on every switch would be
        // the only thing gained.
        if (showingJson && !loaded) {
            output.textContent = output.dataset.loading || "";
            fetch(toggle.dataset.url, {headers: {Accept: "application/json"}})
                .then(function (response) {
                    if (!response.ok) throw new Error("HTTP " + response.status);
                    return response.json();
                })
                .then(function (data) {
                    output.innerHTML = highlight(JSON.stringify(data, null, 2));
                    loaded = true;
                })
                .catch(function (error) {
                    // Plain text, not innerHTML: the message carries the server's words.
                    output.textContent = String(error);
                });
        }

        // One format or the other, never both -- the button switches the view rather than
        // revealing an extra panel below it.
        fadeOut(showingJson ? cards : output, function () {
            fadeIn(showingJson ? output : cards);
            busy = false;
        });
    });
})();
