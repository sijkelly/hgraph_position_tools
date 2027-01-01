// Draws what the server has worked out. No sums here: they are in pivot.py, with tests.
import { find, make } from "./elements.js";
import { asksWithin, onOpen, showLimits } from "./limits.js";
import { load } from "./pages.js";
import { asked, showPosition, startPages } from "./pivot.js";

const EVERY = 5000;

function show({ position, left_out, risk_as_of, sees = "", warning = "", limits = null }) {
  find("sees").hidden = sees === "";
  find("sees").textContent = `Only the deals of ${sees}`;
  find("warning").textContent = warning;
  showPosition(position, risk_as_of);
  showLimits(limits);
  const items = left_out.map(({ reference, reason }) => make("li", { text: `${reference}: ${reason}` }));
  find("left-out").querySelector("ul").replaceChildren(...items);
  find("left-out").hidden = items.length === 0;
}

let latest = 0;
let drawn = ""; // The answer that is on the screen
let timer;

// Drawing a large book takes time, so the timer only does it when something has changed
async function refresh(always = true) {
  clearTimeout(timer);
  const mine = ++latest;
  let problem = "";
  try {
    const answer = await fetch(`figures?${asked()}${asksWithin() ? "&within=1" : ""}`);
    const text = await answer.text();
    // The trader has changed the page since this was asked for
    if (mine !== latest) return;
    const data = JSON.parse(text);
    // The session is over. Most people are let straight back in, since their company still has them signed in
    if (answer.status === 401) return location.reload();
    find("who").hidden = !data.signed_in;
    find("signed-in").textContent = `Signed in as ${data.signed_in}`;
    if (answer.ok && (always || text !== drawn)) show(data);
    if (answer.ok) drawn = text;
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
  timer = setTimeout(() => refresh(false), EVERY);
}

await load();
startPages(() => refresh());
onOpen(() => refresh());
refresh();
