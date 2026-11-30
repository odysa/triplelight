"use strict";

const menu = document.querySelector(".menu-button");
const sidebar = document.querySelector("#sidebar");
menu.hidden = false;
document.body.classList.add("has-menu");

function toggleMenu(open) {
  menu.setAttribute("aria-expanded", String(open));
  sidebar.toggleAttribute("data-open", open);
}

menu.addEventListener("click", () => toggleMenu(!sidebar.hasAttribute("data-open")));

const search = document.querySelector("#search-dialog");
const searchButton = document.querySelector(".search-button");
const searchInput = document.querySelector("#search-query");
const searchResults = document.querySelector("#search-results");
const searchStatus = document.querySelector("#search-status");
const searchIndex = window.TRIPLELIGHT_SEARCH || [];
let priorFocus;

function renderSearch() {
  const tokens = searchInput.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  searchResults.replaceChildren();
  if (!tokens.length) {
    searchStatus.textContent = "Search page titles, section headings, and examples.";
    return;
  }

  const matches = searchIndex.flatMap((entry) => {
    const title = entry.title.toLowerCase();
    const context = `${title} ${entry.page} ${entry.text}`.toLowerCase();
    if (!tokens.every((token) => context.includes(token))) return [];
    const score = tokens.reduce((sum, token) => sum + (title.includes(token) ? 3 : 1), 0);
    return [{ ...entry, score }];
  }).sort((a, b) => b.score - a.score);
  searchStatus.textContent = matches.length
    ? `${matches.length} ${matches.length === 1 ? "match" : "matches"}`
    : "No matches found.";

  for (const entry of matches.slice(0, 12)) {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.href = entry.url;
    link.textContent = entry.title;
    if (entry.page) {
      const label = document.createElement("small");
      label.textContent = entry.page;
      link.append(label);
    }
    link.addEventListener("click", () => search.close());
    item.append(link);
    searchResults.append(item);
  }
}

function openSearch() {
  if (search.open) return;
  priorFocus = document.activeElement;
  toggleMenu(false);
  search.showModal();
  searchInput.focus();
  searchInput.select();
  renderSearch();
}

if (typeof search.showModal === "function" && searchIndex.length) {
  searchButton.hidden = false;
  searchButton.addEventListener("click", openSearch);
  searchInput.addEventListener("input", renderSearch);
  search.addEventListener("close", () => priorFocus?.focus({ preventScroll: true }));
  searchInput.addEventListener("keydown", (event) => {
    const first = searchResults.querySelector("a");
    if (first && event.key === "ArrowDown") {
      event.preventDefault();
      first.focus();
    }
    if (first && event.key === "Enter") {
      event.preventDefault();
      first.click();
    }
  });
}

document.addEventListener("keydown", (event) => {
  if (!searchButton.hidden && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    openSearch();
  }
  if (event.key === "Escape" && sidebar.hasAttribute("data-open")) {
    toggleMenu(false);
    menu.focus();
  }
});

if (navigator.clipboard) {
  document.querySelectorAll(".copy-button").forEach((button) => {
    const code = button.closest(".code-block").querySelector("code");
    let reset;
    button.hidden = false;
    button.addEventListener("click", async () => {
      clearTimeout(reset);
      try {
        await navigator.clipboard.writeText(code.textContent);
        button.textContent = "Copied";
      } catch {
        const selection = window.getSelection();
        const range = document.createRange();
        range.selectNodeContents(code);
        selection.removeAllRanges();
        selection.addRange(range);
        button.textContent = "Selected";
      }
      reset = setTimeout(() => { button.textContent = "Copy"; }, 2000);
    });
  });
}
