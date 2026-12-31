// Draws what the server has worked out. No sums here: they are in grid.py, with tests.
const EVERY = 5000;
const find = (id) => document.getElementById(id);

// Text is always set as text, since names come from the customer's deals
function make(tag, { text = "", className = "", scope } = {}, ...children) {
  const element = document.createElement(tag);
  element.append(text, ...children);
  if (className) element.className = className;
  if (scope) element.scope = scope;
  return element;
}

function signed(value, digits) {
  const text = value.toLocaleString("en-GB", { signDisplay: "exceptZero", maximumFractionDigits: digits });
  return { text, className: text === "0" ? "none" : value > 0 ? "up" : "down" };
}

const monthName = (month) =>
  new Date(`${month}-01T00:00Z`).toLocaleDateString("en-US", { month: "short", year: "2-digit", timeZone: "UTC" });

const amount = (value, { unit }) =>
  make("td", value === null ? { text: "0", className: "none" } : signed(value, unit === "lots" ? 1 : 0));

function money(cell) {
  if (cell === null) return make("td", { text: "0", className: "none" });
  if (cell.profit === null) {
    const known = cell.why === "No price";
    const td = make("td", { text: known ? "No price" : "Not valued", className: "why" });
    if (!known) td.title = cell.why;
    return td;
  }
  const td = make("td", {}, make("span", signed(cell.profit, 0)));
  if (cell.price !== undefined) td.append(make("small", { text: `at ${cell.price}` }));
  return td;
}

function draw(table, { months, lines, cell, unit, foot = [] }) {
  const hasLater = lines.some((line) => line.later !== null);
  const names = ["Underlying", "Total", ...months.map(monthName), ...(hasLater ? ["Later"] : [])];
  const head = make("tr", {}, ...names.map((text) => make("th", { text, scope: "col" })));
  const rows = lines.map((line) =>
    make(
      "tr",
      {},
      make("th", { text: line.underlying, scope: "row" }, make("small", { text: unit(line) })),
      ...[line.total, ...line.months, ...(hasLater ? [line.later] : [])].map((value) => cell(value, line)),
    ),
  );
  if (rows.length === 0) rows.push(make("tr", {}, make("th", { text: "Nothing open." })));
  table.replaceChildren(make("thead", {}, head), make("tbody", {}, ...rows), make("tfoot", {}, ...foot));
}

function show({ months, position, profit, totals, left_out, warning = "" }) {
  find("warning").textContent = warning;
  draw(find("position"), { months, lines: position, cell: amount, unit: (line) => line.unit });
  const foot = totals.map(({ currency, profit: total, missing }) => {
    const label = make("th", { text: `All in ${currency}`, scope: "row" });
    if (missing) label.append(make("small", { text: `without ${missing} not valued` }));
    return make("tr", {}, label, make("td", signed(total, 0)));
  });
  draw(find("profit"), { months, lines: profit, cell: money, unit: (line) => `${line.currency} per ${line.unit}`, foot });
  const items = left_out.map(({ reference, reason }) => make("li", { text: `${reference}: ${reason}` }));
  find("left-out").querySelector("ul").replaceChildren(...items);
  find("left-out").hidden = items.length === 0;
}

async function refresh() {
  let problem = "";
  try {
    const answer = await fetch("figures");
    const data = await answer.json();
    if (answer.ok) show(data);
    else problem = data.problem;
  } catch {
    problem = "The position tool is not answering. Is it still running?";
  }
  // Old figures are hidden, so that nobody trades on them
  find("figures").hidden = problem !== "";
  find("warning").hidden = problem !== "" || find("warning").textContent === "";
  find("problem").hidden = problem === "";
  find("problem").textContent = problem;
  if (!problem) find("updated").textContent = `Updated ${new Date().toLocaleTimeString("en-GB")}`;
  setTimeout(refresh, EVERY);
}

refresh();
