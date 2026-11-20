const filters = document.querySelector(".play-filters");

if (filters) {
  filters.addEventListener("change", () => filters.requestSubmit());
}
