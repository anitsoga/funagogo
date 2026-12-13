// Filter buttons: show only cards carrying the chosen key (click again to show all).
(function () {
  const chips = Array.from(document.querySelectorAll(".chip"));
  if (!chips.length) return;
  const cards = Array.from(document.querySelectorAll(".card[data-keys]"));
  const groups = Array.from(document.querySelectorAll(".picks .group"));
  const noMatch = document.querySelector(".empty.filtered");

  function apply(f) {
    chips.forEach(c => c.setAttribute("aria-pressed", String(c.dataset.filter === f)));
    cards.forEach(el => {
      el.hidden = f !== "all" && !(" " + el.dataset.keys + " ").includes(" " + f + " ");
    });
    groups.forEach(g => { g.hidden = !g.querySelector(".card:not([hidden])"); });
    if (noMatch) noMatch.hidden = cards.some(c => !c.hidden);
  }

  chips.forEach(c => c.addEventListener("click", () => {
    apply(c.getAttribute("aria-pressed") === "true" ? "all" : c.dataset.filter);
  }));
})();
