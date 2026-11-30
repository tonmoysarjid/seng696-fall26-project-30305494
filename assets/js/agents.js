import { updateAgentCard } from "./agent-cards.js";

const monitor = document.querySelector(".agent-monitor-grid");
const cards = new Map(
  [...document.querySelectorAll("[data-agent]")].map((card) => [card.dataset.agent, card]),
);
const eventsList = document.querySelector("#agent-events");
const empty = document.querySelector("#agent-empty");
const title = document.querySelector("#activity-title");
const status = document.querySelector("#agent-feed-status");
const all = document.querySelector("#all-agents");
const pause = document.querySelector("#pause-agents");

let selected = "";
let paused = false;
let lastFeed = null;
let lastEvent = 0;
let activeRequest;

function renderEvents(events) {
  const signature = events.map((event) => event.sequence).join(",");
  if (lastFeed === signature) return;
  const previousEvent = lastFeed === null ? null : lastEvent;
  lastFeed = signature;
  lastEvent = events[0]?.sequence ?? 0;

  eventsList.replaceChildren(...events.map((event) => {
    const row = document.createElement("li");
    row.dataset.actor = event.actor;
    if (previousEvent !== null && event.sequence > previousEvent) {
      row.classList.add("has-new-activity");
    }
    const time = document.createElement("time");
    time.dateTime = event.timestamp;
    time.textContent = event.local_time;

    const detail = document.createElement("div");
    const action = document.createElement("strong");
    action.textContent = event.label;
    const description = document.createElement("span");
    description.textContent = [event.name, event.course, event.reason?.replaceAll("_", " ").toLowerCase()]
      .filter(Boolean).join(" · ");

    detail.append(action, description);
    row.append(time, detail);
    return row;
  }));
  empty.textContent = selected
    ? "No scheduling activity recorded for this agent yet."
    : "No scheduling activity yet. Run scheduling from the dashboard to see events here.";
  empty.hidden = events.length > 0;
}

async function refresh() {
  if (activeRequest) return;
  const request = new AbortController();
  activeRequest = request;
  try {
    const query = selected ? "?agent=" + encodeURIComponent(selected) : "";
    const response = await fetch("/agents/activity" + query, { signal: request.signal });
    if (response.redirected || response.status === 403) {
      status.textContent = "Sign in as a superadmin to see live activity.";
      paused = true;
      updatePause();
      return;
    }
    if (!response.ok) throw new Error("Agent activity could not be loaded.");
    const data = await response.json();
    if (request.signal.aborted) return;
    for (const agent of data.agents) {
      const card = cards.get(agent.id);
      if (!card) continue;
      updateAgentCard(card, agent);
    }
    renderEvents(data.events);
    const label = paused ? "Updates paused." : "Live refresh is on.";
    if (status.textContent !== label) status.textContent = label;
  } catch (error) {
    if (!request.signal.aborted) status.textContent = "Could not refresh the feed. Showing the last loaded activity.";
  } finally {
    if (activeRequest === request) activeRequest = undefined;
  }
}

function cancelRefresh() {
  activeRequest?.abort();
  activeRequest = undefined;
}

function selectAgent(id) {
  selected = id;
  all.setAttribute("aria-pressed", String(!id));
  for (const [agent, card] of cards) {
    card.setAttribute("aria-pressed", String(agent === id));
  }
  title.textContent = id ? cards.get(id).querySelector("strong").textContent + " activity" : "All agent activity";
  cancelRefresh();
  lastFeed = null;
  eventsList.replaceChildren();
  empty.hidden = true;
  void refresh();
}

function updatePause() {
  monitor.classList.toggle("updates-paused", paused);
  pause.setAttribute("aria-pressed", String(paused));
  pause.textContent = paused ? "Resume updates" : "Pause updates";
}

for (const [id, card] of cards) card.addEventListener("click", () => selectAgent(selected === id ? "" : id));
all.addEventListener("click", () => selectAgent(""));
pause.addEventListener("click", () => {
  paused = !paused;
  updatePause();
  if (paused) {
    cancelRefresh();
    status.textContent = "Updates paused.";
  } else {
    void refresh();
  }
});

void refresh();
setInterval(() => {
  if (!paused && !document.hidden) void refresh();
}, 900);
