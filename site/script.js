/* Zhiyantai product site — small, dependency-free interactions. */
(function () {
  "use strict";

  // Copy buttons: copy the advertised URL and briefly confirm.
  document.querySelectorAll(".copy-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var text = btn.getAttribute("data-copy") || "";
      var done = function () {
        var old = btn.textContent;
        btn.textContent = btn.classList.contains("copied") ? old : "已复制";
        if (!btn.classList.contains("copied") && document.documentElement.lang !== "zh-CN") {
          btn.textContent = "Copied";
        }
        btn.classList.add("copied");
        window.setTimeout(function () {
          btn.classList.remove("copied");
          btn.textContent = old;
        }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(function () { fallbackCopy(text, done); });
      } else {
        fallbackCopy(text, done);
      }
    });
  });

  function fallbackCopy(text, done) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); done(); } catch (e) { /* no-op */ }
    document.body.removeChild(ta);
  }

  // Reveal sections on scroll; content is fully visible without JS too.
  var reveals = Array.prototype.slice.call(document.querySelectorAll(".reveal"));
  if ("IntersectionObserver" in window && reveals.length) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          io.unobserve(entry.target);
        }
      });
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
    reveals.forEach(function (el) { io.observe(el); });
  } else {
    reveals.forEach(function (el) { el.classList.add("is-visible"); });
  }

  // Pause the hero sample pulse when it leaves the viewport.
  var card = document.querySelector(".review-card.is-live");
  if (card && "IntersectionObserver" in window) {
    var cardIO = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        entry.target.classList.toggle("is-live", entry.isIntersecting);
      });
    }, { threshold: 0.15 });
    cardIO.observe(card);
  }
})();