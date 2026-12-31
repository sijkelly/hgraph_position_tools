// The pages a trader has made: how each arranges the position. The server keeps them for whoever is signed in, and
// this browser does without a sign-in.
import { find } from "./elements.js";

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

function restore({ pages, at }) {
  // Pages made before there was a choice of figure show the position
  const kept = pages.filter(usable).map((page) => ({ show: "Position", ...page }));
  if (kept.length > 0) state = { pages: kept, at: kept[at] ? at : 0 };
}

let state = { pages: [fresh()], at: 0 };
let version = null; // Of what the server keeps, or null if this browser keeps them
let canSave = true;
let isSaving = false;
let isChanged = false;
let timer;

function tell(problem) {
  find("unsaved").hidden = problem === "";
  find("unsaved").textContent = problem;
}

// Asks for the pages of whoever is signed in. Whatever goes wrong, the figures can still be seen
export async function load() {
  let found;
  try {
    const answer = await fetch("pages");
    found = await answer.json();
    if (!answer.ok) throw new Error(found.problem);
  } catch {
    // Saving now would replace the pages that could not be read
    canSave = false;
    tell("Your pages could not be loaded, so changes to them are not saved. Reload to try again.");
    return;
  }
  version = found.version;
  try {
    restore(version === null ? JSON.parse(localStorage.getItem(KEPT)) : found.saved);
  } catch {
    // Nothing kept yet, or nothing that can be read
  }
}

async function save() {
  clearTimeout(timer);
  if (!isChanged || isSaving || !canSave) return;
  isSaving = true;
  isChanged = false;
  let wait = 0;
  try {
    const body = JSON.stringify({ version, saved: state });
    // So that it is still sent if the window is being closed, which browsers only allow for less than 64 KB
    const answer = await fetch("pages", { method: "PUT", body, keepalive: body.length < 20000 });
    const found = await answer.json();
    if (answer.status === 409) {
      canSave = false;
      tell("Your pages were changed in another window, so changes here are not saved. Reload to see them.");
    } else if (answer.ok) {
      version = found.version;
      tell("");
    } else throw new Error(found.problem);
  } catch {
    isChanged = true;
    wait = 5000;
    tell("Changes to your pages are not saved yet. Trying again.");
  }
  isSaving = false;
  if (isChanged) timer = setTimeout(save, wait);
}

addEventListener("pagehide", save);

export const pages = () => state.pages;
export const page = () => state.pages[state.at];

export function keep() {
  if (version !== null) {
    isChanged = true;
    clearTimeout(timer);
    // Not for every letter of a name
    timer = setTimeout(save, 300);
    return;
  }
  if (!canSave) return;
  try {
    localStorage.setItem(KEPT, JSON.stringify(state));
  } catch {
    // The browser keeps nothing: the pages last until it is closed
  }
}

export function open(at) {
  state.at = at;
  // Looking at another page is no change worth telling the person's other windows about
  if (version === null) keep();
}

export function copy() {
  state.pages.push({ ...structuredClone(page()), name: `Page ${state.pages.length + 1}` });
  open(state.pages.length - 1);
  keep();
}

export function remove() {
  state.pages.splice(state.at, 1);
  if (state.pages.length === 0) state.pages.push(fresh());
  open(Math.max(0, state.at - 1));
  keep();
}

// Moves one name to where another is, among those beside it
export function moved(names, name, to) {
  const at = names.indexOf(to);
  const others = names.filter((each) => each !== name);
  others.splice(at, 0, name);
  return others;
}
