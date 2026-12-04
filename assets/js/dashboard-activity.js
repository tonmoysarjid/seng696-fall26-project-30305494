const panel = document.querySelector("#activity");
const controls = panel?.querySelector("[data-activity-controls]");
const filters = panel?.querySelector("[data-activity-filters]");
const agentFilter = panel?.querySelector("#activity-agent");
const kindFilter = panel?.querySelector("#activity-kind");
const pauseButton = panel?.querySelector("[data-activity-pause]");
const status = panel?.querySelector("[data-activity-status]");
const count = panel?.querySelector("[data-activity-count]");
const empty = panel?.querySelector("[data-activity-empty]");
let feed = panel?.querySelector("[data-activity-feed]");
let paused = false;
let activeRequest;

function filterEvents() {
  const events = [...feed.querySelectorAll("[data-activity-event]")];
  const matching = events.filter((event) => {
    const visible = (!agentFilter.value || event.dataset.actor === agentFilter.value)
      && (!kindFilter.value || event.dataset.kind === kindFilter.value);
    event.hidden = !visible;
    return visible;
  });
  const label = `Showing ${matching.length} of ${events.length} recent events`;
  if (count.textContent !== label) count.textContent = label;
  empty.hidden = matching.length > 0;
  empty.textContent = events.length ? "No recent events match these filters."
    : "Agent activity will appear after a scheduling run.";
}

export async function refreshActivityFeed(latestEvent) {
  if (!feed || paused || activeRequest || document.hidden || window.location.hash !== "#activity") return;
  const previousEvent = Number(feed.dataset.latestEvent);
  if (latestEvent !== undefined && latestEvent === previousEvent) return;

  const request = new AbortController();
  activeRequest = request;
  try {
    const response = await fetch("/dashboard/activity", { signal: request.signal });
    if (!response.ok || response.redirected) throw new Error();
    const parsed = new DOMParser().parseFromString(await response.text(), "text/html");
    const nextFeed = parsed.querySelector("[data-activity-feed]");
    if (!nextFeed) throw new Error();
    if (request.signal.aborted || window.location.hash !== "#activity") return;
    if (nextFeed.dataset.latestEvent !== feed.dataset.latestEvent) {
      for (const event of nextFeed.querySelectorAll("[data-activity-event]")) {
        if (Number(event.dataset.activityEvent) > previousEvent) event.classList.add("has-new-activity");
      }
      feed.replaceWith(nextFeed);
      feed = nextFeed;
      filterEvents();
    }
    if (status.textContent !== "Live updates") status.textContent = "Live updates";
  } catch {
    if (!request.signal.aborted) status.textContent = "Showing last loaded events";
  } finally {
    if (activeRequest === request) activeRequest = undefined;
  }
}

if (feed) {
  controls.hidden = false;
  filters.hidden = false;
  filterEvents();
  filters.addEventListener("change", filterEvents);
  pauseButton.addEventListener("click", () => {
    paused = !paused;
    pauseButton.textContent = paused ? "Resume" : "Pause";
    pauseButton.setAttribute("aria-pressed", String(paused));
    status.textContent = paused ? "Updates paused" : "Live updates";
    if (paused) {
      activeRequest?.abort();
      activeRequest = undefined;
    } else {
      void refreshActivityFeed();
    }
  });
  window.addEventListener("hashchange", () => void refreshActivityFeed());
}
