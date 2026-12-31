// The pages a trader has made: how each arranges the position. Kept in this browser until there is a sign-in.
const KEPT = "pages";
const fresh = () => ({ name: "Page 1", rows: ["Underlying"], across: "Month", show: "Position", order: {}, shut: [] });

const texts = (list) => Array.isArray(list) && list.every((each) => typeof each === "string");
const usable = (page) =>
  typeof page?.name === "string" &&
  texts(page.rows) &&
  page.rows.length > 0 &&
  typeof page.across === "string" &&
  ["string", "undefined"].includes(typeof page.show) &&
  texts(page.shut) &&
  page.order !== null &&
  typeof page.order === "object" &&
  Object.values(page.order).every(texts);

function read() {
  try {
    const { pages, at } = JSON.parse(localStorage.getItem(KEPT));
    // Pages made before there was a choice of figure show the position
    const kept = pages.filter(usable).map((page) => ({ show: "Position", ...page }));
    if (kept.length > 0) return { pages: kept, at: kept[at] ? at : 0 };
  } catch {
    // Nothing kept yet, or nothing that can be read
  }
  return { pages: [fresh()], at: 0 };
}

const state = read();

export const pages = () => state.pages;
export const page = () => state.pages[state.at];

export function keep() {
  try {
    localStorage.setItem(KEPT, JSON.stringify(state));
  } catch {
    // The browser keeps nothing: the pages last until it is closed
  }
}

export function open(at) {
  state.at = at;
  keep();
}

export function copy() {
  state.pages.push({ ...structuredClone(page()), name: `Page ${state.pages.length + 1}` });
  open(state.pages.length - 1);
}

export function remove() {
  state.pages.splice(state.at, 1);
  if (state.pages.length === 0) state.pages.push(fresh());
  open(Math.max(0, state.at - 1));
}

// Moves one name to where another is, among those beside it
export function moved(names, name, to) {
  const at = names.indexOf(to);
  const others = names.filter((each) => each !== name);
  others.splice(at, 0, name);
  return others;
}
