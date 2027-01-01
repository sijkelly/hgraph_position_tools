// Lets a trader arrange the position like a pivot table, and draws it. The sums are in pivot.py.
import { find, make, monthName, signed } from "./elements.js";
import { copy, keep, moved, open, page, pages, remove } from "./pages.js";

let data = null; // What the server last sent
let inside = new Map(); // Its lines, by the path of the line they are under
let held = null; // What is being dragged: { kind, name }

function button(text, key, action, { label, pressed, disabled = false } = {}) {
  const element = make("button", { text });
  element.type = "button";
  element.dataset.key = key;
  element.disabled = disabled;
  if (label) element.setAttribute("aria-label", label);
  if (pressed !== undefined) element.setAttribute("aria-pressed", pressed);
  element.addEventListener("click", action);
  return element;
}

// Drawing again must not lose a keyboard user's place
function replace(parent, ...children) {
  const key = parent.contains(document.activeElement) ? document.activeElement.dataset.key : undefined;
  parent.replaceChildren(...children);
  if (key) [...parent.querySelectorAll("button")].find((each) => each.dataset.key === key)?.focus();
}

function draggable(element, kind, name, drop) {
  element.draggable = true;
  element.addEventListener("dragstart", (event) => {
    held = { kind, name };
    event.dataTransfer.setData("text/plain", name);
  });
  element.addEventListener("dragover", (event) => {
    if (held?.kind === kind) event.preventDefault();
  });
  element.addEventListener("drop", (event) => {
    if (held?.kind !== kind) return;
    event.preventDefault();
    if (held.name !== name) drop(held.name, name);
  });
  // Nothing is drawn during a drag, so draw what has arrived since
  element.addEventListener("dragend", () => {
    held = null;
    drawGrid();
  });
}

function columnName(column) {
  if (column === "Later" || !["Month", "Quarter"].includes(data.across)) return column;
  return data.across === "Month" ? monthName(column) : `${column.slice(5)} ${column.slice(2, 4)}`;
}

// A sum must say when it is not the whole
const without = ({ waiting }) =>
  waiting ? [make("small", { text: `without ${waiting} waiting for the ETRM`, className: "why" })] : [];

const unitOf = ({ underlying, unit }) => (underlying ? `${underlying}, ${unit}` : unit);

function cell(sum, line) {
  // Nothing is known of this line, so none of it is 0
  if (sum === null && line.total.label === "Waiting") return make("td", { text: "–", className: "none" });
  if (sum === null) return make("td", { text: "0", className: "none" });
  if (sum.amount === null) {
    const td = make("td", { text: sum.label, className: "why" });
    td.title = sum.why;
    return td;
  }
  const td = make("td", {}, make("span", signed(sum.amount, sum.unit === "lots" ? 1 : 0)));
  // Beside a mixed total, each figure has to say what it is of
  if (line.total.amount === null) td.append(make("small", { text: unitOf(sum) }));
  return td;
}

// The lines under one line, in the trader's order; any that are new come last
function under(parent) {
  const depth = parent.length;
  const lines = [...(inside.get(JSON.stringify(parent)) ?? [])];
  const order = page().order[JSON.stringify([data.rows.slice(0, depth + 1), parent])] ?? [];
  const places = new Map(order.map((name, at) => [name, at]));
  const rank = ({ path }) => places.get(path[depth]) ?? order.length;
  return lines.sort((a, b) => rank(a) - rank(b));
}

function rowsUnder(parent) {
  const depth = parent.length;
  const lines = under(parent);
  const names = lines.map(({ path }) => path[depth]);
  const place = JSON.stringify([data.rows.slice(0, depth + 1), parent]);
  const move = (name, to) => {
    page().order[place] = moved(names, name, to);
    keep();
    held = null;
    drawGrid();
  };
  return lines.flatMap((line, at) => {
    const { path, total } = line;
    const name = path[depth];
    const key = JSON.stringify([data.rows.slice(0, depth + 1), path]);
    const shut = page().shut.includes(key);
    const title = make("span", { className: "name" });
    title.style.paddingLeft = `${depth * 20}px`;
    if (depth + 1 < data.rows.length) {
      const fold = button(`${shut ? "▸" : "▾"} ${name}`, `fold ${key}`, () => {
        page().shut = shut ? page().shut.filter((each) => each !== key) : [...page().shut, key];
        keep();
        drawGrid();
      });
      fold.setAttribute("aria-expanded", !shut);
      title.append(fold);
    } else title.append(name);
    if (at > 0) title.append(button("↑", `up ${key}`, () => move(name, names[at - 1]), { label: `Move ${name} up` }));
    if (total.amount !== null) {
      const unit = data.rows.slice(0, depth + 1).includes("Underlying") ? total.unit : unitOf(total);
      title.append(make("small", { text: unit }));
    }
    if (total.label !== "Waiting") title.append(...without(line));
    const head = make("th", { scope: "row" }, title);
    draggable(head, `row ${place}`, name, move);
    const row = make("tr", {}, head, cell(total, line), ...line.cells.map((sum) => cell(sum, line)));
    return [row, ...(shut || depth + 1 === data.rows.length ? [] : rowsUnder(path))];
  });
}

function drawGrid() {
  if (data === null || held !== null) return;
  const names = [data.rows.join(", "), "Total", ...data.columns.map(columnName)];
  const head = make("tr", {}, ...names.map((text) => make("th", { text, scope: "col" })));
  const rows = rowsUnder([]);
  if (rows.length === 0) rows.push(make("tr", {}, make("th", { text: "Nothing open." })));
  const foot = data.totals.map((line) => {
    const label = make("th", { text: `All in ${line.total.unit}`, scope: "row" }, ...without(line));
    return make("tr", {}, label, ...[line.total, ...line.cells].map((sum) => cell(sum, line)));
  });
  replace(find("position"), make("thead", {}, head), make("tbody", {}, ...rows), make("tfoot", {}, ...foot));
}

export function showPosition(position, riskAsOf) {
  const first = data === null;
  data = position;
  inside = new Map();
  for (const line of data.lines) {
    const parent = JSON.stringify(line.path.slice(0, -1));
    if (!inside.has(parent)) inside.set(parent, []);
    inside.get(parent).push(line);
  }
  if (first) drawControls();
  const age = riskAsOf && ` The oldest figure is from ${new Date(riskAsOf).toLocaleString("en-GB")}.`;
  find("means").textContent = `${position.means} Months that are over are not shown.${age}`;
  drawGrid();
}

let changed = () => {};

function arrange(change) {
  Object.assign(page(), change);
  keep();
  held = null;
  drawControls();
  changed();
}

function drawControls() {
  const { rows, across, show } = page();
  const go = (action) => () => {
    action();
    find("page-name").value = page().name;
    drawControls();
    changed();
  };
  replace(
    find("pages"),
    ...pages().map((each, at) =>
      button(each.name || "No name", `page ${at}`, go(() => open(at)), { pressed: each === page() }),
    ),
    button("+ New page", "new", go(copy)),
  );
  const chips = rows.map((name, at) => {
    const outwards = () => arrange({ rows: moved(rows, name, rows[at - 1]) });
    const away = () => arrange({ rows: rows.filter((each) => each !== name) });
    const chip = make(
      "span",
      { className: "chip" },
      name,
      button("←", `out ${name}`, outwards, { label: `Move ${name} outwards`, disabled: at === 0 }),
      button("×", `away ${name}`, away, { label: `Take ${name} away`, disabled: rows.length === 1 }),
    );
    draggable(chip, "group", name, (from, to) => arrange({ rows: moved(rows, from, to) }));
    return chip;
  });
  const others = (data?.groups ?? []).filter((name) => !rows.includes(name));
  const add = others.map((name) => button(`+ ${name}`, `add ${name}`, () => arrange({ rows: [...rows, name] })));
  replace(find("rows"), ...chips, ...add);
  const choices = (data?.acrosses ?? []).map((name) =>
    button(name, `across ${name}`, () => arrange({ across: name }), { pressed: name === across }),
  );
  replace(find("across"), ...choices);
  const figures = (data?.figures ?? []).map((name) =>
    button(name, `show ${name}`, () => arrange({ show: name }), { pressed: name === show }),
  );
  replace(find("show"), ...figures);
}

export function asked() {
  const { rows, across, show } = page();
  return new URLSearchParams({ rows: rows.join(","), across, show }).toString();
}

// Calls back whenever the position has to be asked for again
export function startPages(callback) {
  changed = callback;
  const name = find("page-name");
  name.value = page().name;
  name.addEventListener("input", () => {
    page().name = name.value;
    keep();
    drawControls();
  });
  find("remove-page").addEventListener("click", () => {
    remove();
    name.value = page().name;
    drawControls();
    changed();
  });
  drawControls();
}
