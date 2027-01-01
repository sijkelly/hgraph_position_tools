// Draws the limits. How much of each is used, and which are close, is worked out in limits.py.
import { find, make, monthName, signed } from "./elements.js";

const plain = (value, unit) => value.toLocaleString("en-GB", { maximumFractionDigits: unit === "lots" ? 1 : 0 });

function row({ who, underlying, month, delta, limit, unit, percent, status, why }) {
  const state = make("td", { text: status, className: { Reached: "down", Within: "none" }[status] ?? "why" });
  if (why) state.append(make("small", { text: why }));
  return make(
    "tr",
    {},
    make("th", { text: underlying, scope: "row" }, make("small", { text: who })),
    make("td", { text: monthName(month) }),
    delta === null ? make("td", { text: "–" }) : make("td", {}, make("span", signed(delta, unit === "lots" ? 1 : 0))),
    make("td", { text: `${plain(limit, unit)} ${unit}` }),
    make("td", { text: percent === null ? "–" : `${percent}%` }),
    state,
  );
}

function fill(table, lines) {
  const names = ["Limit on", "Month", "Delta", "Limit", "Used", ""];
  const head = make("tr", {}, ...names.map((text) => make("th", { text, scope: "col" })));
  table.replaceChildren(make("thead", {}, head), make("tbody", {}, ...lines.map(row)));
}

// Those within their limit are only sent when somebody opens the list, since there can be thousands
export const asksWithin = () => find("limits-within").open;

export function onOpen(callback) {
  find("limits-within").addEventListener("toggle", () => asksWithin() && callback());
}

export function showLimits(limits) {
  find("limits").hidden = !limits;
  if (!limits) return;
  const { lines, within, missing, notes, as_of } = limits;
  const urgent = lines.filter(({ status }) => status !== "Within");
  find("limits-urgent").parentElement.hidden = urgent.length === 0;
  fill(find("limits-urgent"), urgent);
  find("limits-within").hidden = within === 0;
  find("limits-within").querySelector("summary").textContent =
    `${within} within the limit${missing ? ", as far as is known" : ""}`;
  fill(find("limits-within").querySelector("table"), lines.filter(({ status }) => status === "Within"));
  find("limits-missing").hidden = missing === 0;
  find("limits-missing").textContent =
    `Deals missing from these: ${missing}. A limit may be closer than it looks.`;
  const age = as_of ? [`The oldest delta is from ${new Date(as_of).toLocaleString("en-GB")}`] : [];
  const none = lines.length + within === 0 ? ["There is no delta to compare with a limit you may see"] : [];
  find("limits-notes").textContent = [...none, ...notes, ...age].map((each) => `${each}.`).join(" ");
}
