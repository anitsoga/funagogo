// Filter buttons: show only events/places with the chosen tag (click again to clear).
(function () {
  const chips = Array.from(document.querySelectorAll(".chip"));
  if (!chips.length) return;
  const items = Array.from(document.querySelectorAll(".ev[data-tags], .place[data-tags]"));
  const groups = Array.from(document.querySelectorAll(".group"));
  const sections = Array.from(document.querySelectorAll("main > section"));
  const noMatch = document.querySelector(".empty.filtered");

  function matches(el, f) {
    if (f === "all") return true;
    if (f === "follow") return el.dataset.follow === "1";
    if (f === "new") return el.dataset.new === "1";
    return (" " + el.dataset.tags + " ").includes(" " + f + " ");
  }

  function apply(f) {
    chips.forEach(c => c.setAttribute("aria-pressed", String(c.dataset.filter === f)));
    items.forEach(el => { el.hidden = !matches(el, f); });
    groups.forEach(g => { g.hidden = !g.querySelector("li:not([hidden])"); });
    sections.forEach(s => {
      const hasGroups = s.querySelector(".group");
      if (hasGroups) s.hidden = !s.querySelector(".group:not([hidden])") && !s.classList.contains("events");
    });
    if (noMatch) noMatch.hidden = !!document.querySelector(".events .ev:not([hidden])");
  }

  chips.forEach(c => c.addEventListener("click", () => {
    const pressed = c.getAttribute("aria-pressed") === "true";
    apply(pressed ? "all" : c.dataset.filter);
  }));
})();
