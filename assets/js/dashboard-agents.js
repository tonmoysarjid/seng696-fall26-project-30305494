import { refreshActivityFeed } from "./dashboard-activity.js";
import { showRunAgentCards, updateAgentCard } from "./agent-cards.js";

const overview = document.querySelector("#overview");
const scheduling = document.querySelector("#scheduling");
const workflowPanel = scheduling?.querySelector("[data-scheduling-flow]");
const schedulingDialog = document.querySelector("#scheduling-agent-dialog");
const schedulingDialogStatus = schedulingDialog?.querySelector("[data-scheduling-dialog-status]");
const schedulingDialogTitle = schedulingDialog?.querySelector("h2");
const dialogAgents = [...(schedulingDialog?.querySelectorAll("[data-splash-agent]") ?? [])];
const minimumSchedulingDisplayMs = 3000;
const schedulingActions = {
  schedule: ["Running scheduling", "A4", "Check which sessions need scheduling"],
  save_automation: ["Saving defaults and running scheduling", "A4", "Apply the selected cohort defaults"],
  redistribute_lecturers: ["Redistributing lecturer load", "A2", "Compare workloads and find lecturers free at existing class times"],
  seed: ["Loading and scheduling sample courses", "A4", "Check the sample sessions"],
  close_room: ["Repairing after room closure", "A3", "Record the room closure"],
  free_room: ["Freeing up room bookings", "A3", "Identify bookings to release"],
  withdraw: ["Repairing lecturer availability", "A2", "Withdraw the selected time slot"],
  assign_lecturer: ["Updating a lecturer assignment", "A2", "Check the selected lecturer account"],
  resolve_cohort: ["Applying the cohort decision", "A4", "Assign the selected cohort and retry"],
  retry: ["Retrying scheduling", "A4", "Check unresolved sessions again"],
};
schedulingDialog?.addEventListener("cancel", (event) => event.preventDefault());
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
  "#scheduling-changes", "#scheduling-decisions", "#unresolved",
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
  if (schedulingDialog?.open && schedulingDialog.hasAttribute("data-working") && busy
    && runId !== schedulingDialog.dataset.previousRun) {
    const detail = [fields.state, fields.course, fields.progress].filter(Boolean).join(" · ");
    if (schedulingDialogStatus.textContent !== detail) schedulingDialogStatus.textContent = detail;
  }
}

async function refreshAgents() {
  if (polling) return;
  polling = true;
  try {
    const response = await fetch("/dashboard/agents");
    if (!response.ok || response.redirected) return;
    const { agents, workflow } = await response.json();
    const byId = new Map(agents.map((agent) => [agent.id, agent]));
    void refreshActivityFeed(Math.max(0, ...agents.map((agent) => Number(agent.sequence) || 0)));
    for (const card of document.querySelectorAll("[data-overview-agent], [data-workflow-agent]")) {
      const agent = byId.get(card.dataset.overviewAgent ?? card.dataset.workflowAgent);
      if (agent) updateAgentCard(card, agent);
    }
    if (schedulingDialog?.open && schedulingDialog.hasAttribute("data-working")
      && workflow?.run_id && workflow.run_id !== schedulingDialog.dataset.previousRun) {
      showRunAgentCards(schedulingDialog, byId);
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
  const repairChoices = new Map([...document.querySelectorAll("#scheduling-repairs select")]
    .map((select) => [select.id, select.value]));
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
  for (const select of document.querySelectorAll("#scheduling-repairs select")) {
    const value = repairChoices.get(select.id);
    if ([...select.options].some((option) => option.value === value)) select.value = value;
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
  const action = payload.get("action");
  const submitter = event.submitter;
  const restoreFocus = submitter === document.activeElement;
  submitter?.classList.add("is-submitting");
  const buttons = [...document.querySelectorAll("[data-agent-job] button[type=submit]:not([disabled])")];
  buttons.forEach((button) => { button.disabled = true; });
  const status = document.getElementById(form.dataset.statusTarget);
  for (const other of document.querySelectorAll("#scheduling-run-status, #scheduling-repair-status, #scheduling-decision-status")) {
    if (other !== status) other.hidden = true;
  }
  status.hidden = false;
  status.textContent = "Scheduling is running.";
  const progressDialog = schedulingDialog;
  let minimumDisplay;
  let dialogPolling;
  let resultAgents = new Map();
  if (progressDialog) {
    progressDialog.dataset.previousRun = workflowPanel.dataset.runId;
    const [title, lead, firstTask] = schedulingActions[action] ?? schedulingActions.schedule;
    schedulingDialogTitle.textContent = title;
    progressDialog.dataset.lead = lead;
    progressDialog.dataset.firstTask = firstTask;
    schedulingDialogStatus.textContent = "Requesting a scheduling run.";
    for (const card of dialogAgents) {
      const liveCard = scheduling.querySelector(`[data-workflow-agent="${card.dataset.splashAgent}"]`);
      card.dataset.startCount = liveCard?.dataset.actionCount ?? "0";
    }
    showRunAgentCards(progressDialog, new Map());
    progressDialog.setAttribute("data-working", "");
    progressDialog.removeAttribute("data-finished");
    progressDialog.showModal();
    dialogPolling = window.setInterval(() => {
      if (!document.hidden) void refreshAgents();
    }, 250);
    minimumDisplay = new Promise((resolve) => window.setTimeout(resolve, minimumSchedulingDisplayMs));
  }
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
    const transfers = Number(updated.querySelector("#scheduling-changes")?.dataset.lecturerTransfers ?? 0);
    const resultRun = updated.querySelector("[data-scheduling-flow]")?.dataset.runId;
    if (progressDialog && resultRun && resultRun !== progressDialog.dataset.previousRun) {
      resultAgents = new Map([...updated.querySelectorAll("[data-workflow-agent]")].map((card) => [
        card.dataset.workflowAgent, {
          action_count: card.dataset.actionCount,
          last_task: card.querySelector("[data-agent-last-task]").textContent.trim(),
        },
      ]));
    }
    const error = updated.querySelector(".workspace-error");
    if (error) {
      status.textContent = error.textContent;
      return;
    }

    // Preserve the currently selected timetable filters when replacing the panels.
    if (window.location.search) updated = await loadDashboard(window.location.search);
    applyDashboardResult(updated);
    const unresolved = document.querySelectorAll("[data-unresolved-course]").length;
    status.textContent = action === "save_automation"
      ? "Cohort defaults saved. Scheduling finished."
      : unresolved
      ? `Scheduling finished. ${unresolved} ${unresolved === 1 ? "session needs" : "sessions need"} review.`
      : "Scheduling finished.";
    if (action === "redistribute_lecturers") {
      status.textContent = transfers
        ? `Reassigned ${transfers} ${transfers === 1 ? "course" : "courses"} to share the workload.`
        : "No lecturer transfers were published.";
    }
  } catch {
    status.textContent = "Could not load the scheduling result. Refresh the dashboard to check the timetable.";
  } finally {
    if (progressDialog) {
      window.clearInterval(dialogPolling);
      schedulingDialogStatus.textContent = status.textContent;
      showRunAgentCards(progressDialog, resultAgents, true);
      progressDialog.removeAttribute("data-working");
      progressDialog.setAttribute("data-finished", "");
      void refreshAgents();
      await Promise.all([minimumDisplay, new Promise((resolve) => window.setTimeout(resolve, 900))]);
      progressDialog.close();
      progressDialog.removeAttribute("data-finished");
    }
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
