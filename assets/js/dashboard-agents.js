import { updateAgentCard } from "./agent-cards.js";

const overview = document.querySelector("#overview");
const scheduling = document.querySelector("#scheduling");
const workflowPanel = scheduling?.querySelector("[data-scheduling-flow]");
const workflowTitles = {
  idle: "Waiting for a change",
  applying: "Applying the change",
  ranking: "Gathering and ranking options",
  reserving: "Checking proposals",
  complete: "Run complete",
  error: "Run stopped",
};
const dashboardSections = [
  ".workspace-metrics", "#scheduling-metrics", "#scheduling-controls", "#scheduling-repairs",
  "#scheduling-changes", "#scheduling-decisions", "#unresolved", "#activity",
];
let polling = false;
let runningJob = false;
let jobVersion = 0;
let timetableView = "week";
let filterRequest;
let appliedRun = completedRun(workflowPanel);

function completedRun(panel) {
  return panel?.dataset.stage === "complete" || panel?.dataset.stage === "error" ? panel.dataset.runId : undefined;
}

function updateWorkflow(workflow) {
  if (!workflowPanel || !workflow) return;
  const { run_id: runId, stage, trigger, checked, total, published, unresolved, course, message } = workflow;
  const busy = stage === "applying" || stage === "ranking" || stage === "reserving";
  workflowPanel.dataset.stage = stage;
  workflowPanel.dataset.runId = runId ?? "";
  workflowPanel.toggleAttribute("data-reviewed", checked > 0);
  for (const step of workflowPanel.querySelectorAll("[data-flow-step]")) {
    if (step.dataset.flowStep === stage) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  }
  const fields = {
    state: workflowTitles[stage] ?? workflowTitles.idle,
    trigger,
    course,
    progress: busy && total ? `${checked} of ${total} sessions checked` : "",
    result: stage === "complete" ? `${published} published · ${unresolved} unresolved` : "",
    message,
  };
  for (const [key, value] of Object.entries(fields)) {
    const node = workflowPanel.querySelector(`[data-flow-${key}]`);
    const label = value ?? "";
    if (node.textContent.trim() !== label) node.textContent = label;
    node.hidden = !label;
  }
  workflowPanel.querySelector("[data-flow-idle]").hidden = stage !== "idle";
  workflowPanel.querySelector("#scheduling-changes").hidden = runId !== appliedRun;
}

async function refreshAgents() {
  if (polling) return;
  polling = true;
  try {
    const response = await fetch("/dashboard/agents");
    if (!response.ok || response.redirected) return;
    const { agents, workflow } = await response.json();
    const byId = new Map(agents.map((agent) => [agent.id, agent]));
    for (const card of document.querySelectorAll("[data-overview-agent], [data-workflow-agent]")) {
      const agent = byId.get(card.dataset.overviewAgent ?? card.dataset.workflowAgent);
      if (agent) updateAgentCard(card, agent);
    }
    updateWorkflow(workflow);
    const finishedRun = completedRun(workflowPanel);
    if (finishedRun && finishedRun !== appliedRun && !runningJob && !filterRequest) {
      const search = window.location.search;
      const version = jobVersion;
      const updated = await loadDashboard(search);
      if (version === jobVersion && !runningJob && !filterRequest && window.location.search === search) {
        applyDashboardResult(updated);
      }
    }
  } catch {
    // Keep the last successfully loaded states when a poll fails.
  } finally {
    polling = false;
  }
}

async function loadDashboard(search) {
  const response = await fetch("/dashboard" + search);
  if (!response.ok || response.redirected) throw new Error();
  return new DOMParser().parseFromString(await response.text(), "text/html");
}

function applyDashboardResult(updated) {
  const changeDetails = document.querySelector("#scheduling-changes details");
  const lecturerLoadsOpen = document.querySelector(".scheduling-lecturer-load details")?.open;
  const decisions = new Map(
    [...document.querySelectorAll("#scheduling-decisions select")].map((select) => [
      select.form.elements.session_id.value, select.value,
    ]),
  );
  const edits = new Map(
    [...document.querySelectorAll("#scheduling-controls input[name=approved_cohorts]")]
      .filter((input) => input.checked !== input.defaultChecked)
      .map((input) => [input.value, input.checked]),
  );
  const selectors = [...dashboardSections];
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
    if (edits.has(input.value)) input.checked = edits.get(input.value);
  }
  const lecturerLoads = document.querySelector(".scheduling-lecturer-load details");
  if (lecturerLoads && lecturerLoadsOpen) lecturerLoads.open = true;
  const updatedWorkflow = updated.querySelector("[data-scheduling-flow]");
  appliedRun = completedRun(updatedWorkflow) ?? appliedRun;
  const changes = document.querySelector("#scheduling-changes");
  if (changes) {
    changes.hidden = updatedWorkflow?.dataset.runId !== appliedRun;
    const details = changes.querySelector("details");
    if (details && changeDetails?.open) details.open = true;
  }
  for (const select of document.querySelectorAll("#scheduling-decisions select")) {
    const selected = decisions.get(select.form.elements.session_id.value);
    if ([...select.options].some((option) => option.value === selected)) select.value = selected;
  }
  showTimetableView();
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
  jobVersion += 1;
  const payload = new FormData(form, event.submitter);
  const submitter = event.submitter;
  const restoreFocus = submitter === document.activeElement;
  submitter?.classList.add("is-submitting");
  const buttons = [...document.querySelectorAll("[data-agent-job] button[type=submit]")];
  buttons.forEach((button) => { button.disabled = true; });
  const status = document.getElementById(form.dataset.statusTarget);
  for (const other of document.querySelectorAll("#scheduling-run-status, #scheduling-repair-status, #scheduling-decision-status")) {
    if (other !== status) other.hidden = true;
  }
  status.hidden = false;
  status.textContent = "Scheduling is running.";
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
    if (window.location.search) updated = await loadDashboard(window.location.search);
    applyDashboardResult(updated);
    const unresolved = document.querySelectorAll("[data-unresolved-course]").length;
    status.textContent = payload.get("action") === "save_automation"
      ? "Cohort choices saved for automatic runs."
      : unresolved
      ? `Scheduling finished. ${unresolved} ${unresolved === 1 ? "session needs" : "sessions need"} review.`
      : "Scheduling finished.";
  } catch {
    status.textContent = "Could not load the scheduling result. Refresh the dashboard to check the timetable.";
  } finally {
    runningJob = false;
    buttons.forEach((button) => { button.disabled = false; });
    submitter?.classList.remove("is-submitting");
    if (restoreFocus && document.activeElement === document.body) {
      const replacement = submitter.isConnected ? submitter : [...document.querySelectorAll("[data-agent-job] button")]
        .find((button) => button.form.dataset.statusTarget === form.dataset.statusTarget && button.value === submitter.value
          && button.form.elements.session_id?.value === form.elements.session_id?.value);
      replacement?.focus({ preventScroll: true });
      if (!replacement && status.id === "scheduling-decision-status") status.focus({ preventScroll: true });
    }
    void refreshAgents();
  }
});

showTimetableView();
function pollVisibleDashboard() {
  if ((scheduling || !overview.hidden) && !document.hidden) void refreshAgents();
}
document.addEventListener("visibilitychange", pollVisibleDashboard);
setInterval(pollVisibleDashboard, 1000);
