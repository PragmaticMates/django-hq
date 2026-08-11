// Console chrome. Shared by every module page; module-specific behaviour lives beside its
// module. No dependencies and no build step -- the console is most useful when something is
// already broken, which is the worst possible moment to depend on a CDN.

(function () {
    "use strict";

    // The topbar is sticky, but only takes its frosted background under .stuck, so that the
    // effect appears when there is content behind it rather than sitting there from the start.
    var topbar = document.querySelector(".topbar");
    if (!topbar) return;

    var onScroll = function () {
        topbar.classList.toggle("stuck", window.scrollY > 4);
    };

    window.addEventListener("scroll", onScroll, {passive: true});
    onScroll();
})();
