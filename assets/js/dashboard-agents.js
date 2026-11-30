const overview = document.querySelector("#overview");
const scheduling = document.querySelector("#scheduling");
let polling = false;
let runningJob = false;
let timetableView = "week";
let filterRequest;

function updateAgent(card, agent) {
  const sequence = agent.sequence == null ? "" : String(agent.sequence);
  if (sequence && sequence !== card.dataset.sequence) {
    card.classList.add("has-new-activity");
    setTimeout(() => card.classList.remove("has-new-activity"), 1600);
  }
  card.dataset.sequence = sequence;
  card.dataset.state = agent.state;
  card.classList.toggle("is-running", agent.state === "working");
  card.querySelector(".agent-status").textContent = agent.status;
  card.querySelector("[data-agent-latest]").textContent = agent.latest;
  const detail = card.querySelector("[data-agent-detail]");
  if (detail) {
    detail.textContent = agent.detail;
    detail.hidden = !agent.detail;
  }
  const time = card.querySelector("[data-agent-time]");
  if (time) {
    time.dateTime = agent.timestamp;
    time.textContent = agent.timestamp ? agent.timestamp.slice(11, 19) + " UTC" : "";
    time.hidden = !agent.timestamp;
  }
}

async function refreshAgents() {
  if (polling) return;
  polling = true;
  try {
    const response = await fetch("/dashboard/agents");
    if (!response.ok || response.redirected) return;
    const { agents } = await response.json();
    const byId = new Map(agents.map((agent) => [agent.id, agent]));
    for (const card of document.querySelectorAll("[data-overview-agent], [data-workflow-agent]")) {
      const agent = byId.get(card.dataset.overviewAgent ?? card.dataset.workflowAgent);
      if (agent) updateAgent(card, agent);
    }
  } catch {
    // Keep the last successfully loaded states when a poll fails.
  } finally {
    polling = false;
  }
}

function showTimetableView() {
  const timetable = document.querySelector("#timetable");
  const viewSwitch = timetable.querySelector(".timetable-view-switch");
  const layouts = timetable.querySelectorAll("[data-timetable-layout]");
  viewSwitch.hidden = !layouts.length;
  for (const button of viewSwitch.querySelectorAll("[data-timetable-view]")) {
    button.setAttribute("aria-pressed", String(button.dataset.timetableView === timetableView));
  }
  for (const layout of layouts) {
    layout.hidden = layout.dataset.timetableLayout !== timetableView;
  }
}

async function filterTimetable(form) {
  filterRequest?.abort();
  const request = new AbortController();
  filterRequest = request;
  const panel = document.querySelector("#timetable");
  const results = panel.querySelector("[data-timetable-results]");
  const status = panel.querySelector("[data-filter-status]");
  const url = new URL(form.action);
  for (const [key, value] of new FormData(form)) {
    if (value) url.searchParams.set(key, value);
  }
  status.classList.remove("is-announcement");
  status.textContent = "Updating timetable…";
  results.setAttribute("aria-busy", "true");

  try {
    const response = await fetch(url.pathname + url.search, { signal: request.signal });
    if (!response.ok) throw new Error();
    if (new URL(response.url).pathname === "/login") {
      window.location.assign("/login");
      return;
    }
    const parsed = new DOMParser().parseFromString(await response.text(), "text/html");
    const updated = parsed.querySelector("[data-timetable-results]");
    if (request.signal.aborted) return;
    if (!updated) throw new Error();
    results.replaceChildren(...updated.childNodes);
    const metrics = parsed.querySelector(".workspace-metrics");
    if (metrics) document.querySelector(".workspace-metrics").replaceChildren(...metrics.childNodes);
    form.querySelector("[data-clear-timetable]").hidden = !url.search;
    window.history.replaceState(window.history.state, "", url.pathname + url.search + window.location.hash);
    showTimetableView();
    status.classList.add("is-announcement");
    status.textContent = results.querySelector("[data-result-count]").textContent;
  } catch {
    if (!request.signal.aborted) {
      status.textContent = "Could not update the timetable. Try Show timetable again.";
    }
  } finally {
    if (filterRequest === request) {
      filterRequest = undefined;
      results.removeAttribute("aria-busy");
    }
  }
}

document.addEventListener("click", (event) => {
  const clear = event.target.closest("[data-clear-timetable]");
  if (clear) {
    event.preventDefault();
    const form = clear.closest("form");
    for (const select of form.querySelectorAll("select")) select.value = "";
    form.querySelector("select")?.focus();
    void filterTimetable(form);
    return;
  }
  const button = event.target.closest("button[data-timetable-view]");
  if (!button) return;
  timetableView = button.dataset.timetableView;
  showTimetableView();
});

document.addEventListener("change", (event) => {
  const form = event.target.closest("[data-timetable-filter]");
  if (form) void filterTimetable(form);
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (form.matches("[data-timetable-filter]")) {
    event.preventDefault();
    void filterTimetable(form);
    return;
  }
  if (!form.matches("form[data-agent-job]")) return;
  event.preventDefault();
  if (runningJob) return;
  runningJob = true;
  const payload = new FormData(form, event.submitter);
  const submitter = event.submitter;
  const restoreFocus = submitter === document.activeElement;
  submitter?.classList.add("is-submitting");
  const buttons = [...document.querySelectorAll("[data-agent-job] button[type=submit]")];
  buttons.forEach((button) => { button.disabled = true; });
  const status = document.getElementById(form.dataset.statusTarget);
  for (const other of document.querySelectorAll("#scheduling-run-status, #scheduling-repair-status")) {
    if (other !== status) other.hidden = true;
  }
  status.hidden = false;
  status.textContent = "Scheduling is running. Watch the agent cards for updates.";
  void refreshAgents();

  try {
    const response = await fetch(form.getAttribute("action"), { method: "POST", body: payload });
    if (!response.ok) throw new Error();
    if (new URL(response.url).pathname === "/login") {
      window.location.assign("/login");
      return;
    }

    const parser = new DOMParser();
    let updated = parser.parseFromString(await response.text(), "text/html");
    const error = updated.querySelector(".workspace-error");
    if (error) {
      status.textContent = error.textContent;
      return;
    }

    // Preserve the currently selected timetable filters when replacing the panels.
    const currentUrl = new URL(window.location.href);
    if (currentUrl.searchParams.get("cohort") || currentUrl.searchParams.get("lecturer")) {
      const filtered = await fetch(currentUrl.pathname + currentUrl.search);
      if (!filtered.ok || filtered.redirected) throw new Error();
      updated = parser.parseFromString(await filtered.text(), "text/html");
    }
    const selectedCohorts = new Set([...document.querySelectorAll("#scheduling-controls input:checked")].map((input) => input.value));
    const selectors = [".workspace-metrics", "#scheduling-metrics", "#scheduling-controls", "#scheduling-repairs", "#unresolved", "#activity"];
    if (filterRequest) {
      void filterTimetable(document.querySelector("[data-timetable-filter]"));
    } else {
      selectors.push("#timetable");
    }
    for (const selector of selectors) {
      const current = document.querySelector(selector);
      const next = updated.querySelector(selector);
      if (current && next) current.replaceChildren(...next.childNodes);
    }
    for (const input of document.querySelectorAll("#scheduling-controls input[name=approved_cohorts]")) {
      input.checked = selectedCohorts.has(input.value);
    }
    showTimetableView();
    const unresolved = document.querySelectorAll("[data-unresolved-course]").length;
    status.textContent = unresolved
      ? `Scheduling finished. ${unresolved} ${unresolved === 1 ? "course needs" : "courses need"} review under Unresolved.`
      : "Scheduling finished. View the result in Published timetable.";
  } catch {
    status.textContent = "Could not load the scheduling result. Refresh the dashboard to check the timetable.";
  } finally {
    runningJob = false;
    buttons.forEach((button) => { button.disabled = false; });
    submitter?.classList.remove("is-submitting");
    if (restoreFocus && document.activeElement === document.body) {
      const replacement = submitter.isConnected ? submitter : [...document.querySelectorAll("[data-agent-job] button")]
        .find((button) => button.form.dataset.statusTarget === form.dataset.statusTarget && button.value === submitter.value);
      replacement?.focus({ preventScroll: true });
    }
    void refreshAgents();
  }
});

showTimetableView();
setInterval(() => {
  if ((!overview.hidden || (scheduling && !scheduling.hidden)) && !document.hidden) void refreshAgents();
}, 1000);
