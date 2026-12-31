// Draws what the server has worked out. No sums here: they are in grid.py and pivot.py, with tests.
import { find, make, monthName, signed } from "./elements.js";
import { asked, showPosition, startPages } from "./pivot.js";

const EVERY = 5000;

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

function show({ months, position, profit, totals, left_out, risk_as_of, warning = "" }) {
  find("warning").textContent = warning;
  showPosition(position, risk_as_of);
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

let latest = 0;
let timer;

async function refresh() {
  clearTimeout(timer);
  const mine = ++latest;
  let problem = "";
  try {
    const answer = await fetch(`figures?${asked()}`);
    const data = await answer.json();
    // The trader has changed the page since this was asked for
    if (mine !== latest) return;
    if (answer.ok) show(data);
    else problem = data.problem;
  } catch {
    if (mine !== latest) return;
    problem = "The position tool is not answering. Is it still running?";
  }
  // Old figures are hidden, so that nobody trades on them
  find("figures").hidden = problem !== "";
  find("warning").hidden = problem !== "" || find("warning").textContent === "";
  find("problem").hidden = problem === "";
  find("problem").textContent = problem;
  if (!problem) find("updated").textContent = `Updated ${new Date().toLocaleTimeString("en-GB")}`;
  timer = setTimeout(refresh, EVERY);
}

startPages(refresh);
refresh();
