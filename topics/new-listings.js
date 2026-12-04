(() => {
  const controls = document.getElementById("listingControls");
  const search = document.getElementById("listingSearch");
  const scope = document.getElementById("listingScope");
  const result = document.getElementById("listingCount");
  const normalize = text => text.normalize("NFKC").toLowerCase();
  const cards = [...document.querySelectorAll(".listing-card")].map(card => {
    const ingredient = card.querySelector("h3").textContent;
    const rows = [...card.querySelectorAll("tbody tr")].map(row => ({
      row,
      terms: normalize(ingredient + " " + row.querySelector("th").textContent),
    }));
    return {card, rows};
  });

  function render() {
    const terms = normalize(search.value).trim().split(/\s+/).filter(Boolean);
    let total = 0;
    for (const {card, rows} of cards) {
      let matches = 0;
      for (const {row, terms: record} of rows) {
        const shown = (scope.value === "all" || row.dataset.generic === "true")
          && terms.every(term => record.includes(term));
        row.hidden = !shown;
        if (shown) matches++;
      }
      card.hidden = matches === 0;
      total += matches;
    }
    result.textContent = total ? `${total}品目を表示` : "条件に合う収載品目はありません。";
  }

  search.addEventListener("input", render);
  scope.addEventListener("change", render);
  controls.hidden = false;
  render();
})();
