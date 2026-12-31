// Small pieces that both grids are drawn with.
export const find = (id) => document.getElementById(id);

// Text is always set as text, since names come from the customer's deals
export function make(tag, { text = "", className = "", scope } = {}, ...children) {
  const element = document.createElement(tag);
  element.append(...(text ? [text] : []), ...children);
  if (className) element.className = className;
  if (scope) element.scope = scope;
  return element;
}

export function signed(value, digits) {
  const text = value.toLocaleString("en-GB", { signDisplay: "exceptZero", maximumFractionDigits: digits });
  return { text, className: text === "0" ? "none" : value > 0 ? "up" : "down" };
}

export const monthName = (month) =>
  new Date(`${month}-01T00:00Z`).toLocaleDateString("en-US", { month: "short", year: "2-digit", timeZone: "UTC" });
