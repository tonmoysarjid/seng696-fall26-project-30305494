const overview = document.querySelector("#overview");
const scheduling = document.querySelector("#scheduling");
let polling = false;
let runningJob = false;
let timetableView = "week";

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
  if (!viewSwitch) return;
  viewSwitch.hidden = false;
  for (const button of viewSwitch.querySelectorAll("[data-timetable-view]")) {
    button.setAttribute("aria-pressed", String(button.dataset.timetableView === timetableView));
  }
  for (const layout of timetable.querySelectorAll("[data-timetable-layout]")) {
    layout.hidden = layout.dataset.timetableLayout !== timetableView;
  }
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("button[data-timetable-view]");
  if (!button) return;
  timetableView = button.dataset.timetableView;
  showTimetableView();
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches("form[data-agent-job]")) return;
  event.preventDefault();
  if (runningJob) return;
  runningJob = true;
  const payload = new FormData(form, event.submitter);
  const buttons = [...document.querySelectorAll("[data-agent-job] button[type=submit]")];
  buttons.forEach((button) => { button.disabled = true; });
  const status = document.getElementById(form.dataset.statusTarget);
  status.hidden = false;
  status.textContent = "Scheduling is running. Watch the agent cards for updates.";
  void refreshAgents();

  try {
    const response = await fetch(form.action, { method: "POST", body: payload });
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
    for (const selector of [".workspace-metrics", "#scheduling-controls", "#timetable", "#unresolved", "#activity"]) {
      const current = document.querySelector(selector);
      const next = updated.querySelector(selector);
      if (current && next) current.replaceChildren(...next.childNodes);
    }
    showTimetableView();
    status.textContent = "Scheduling finished. Open Published timetable to see the result.";
  } catch {
    status.textContent = "Could not load the scheduling result. Refresh the dashboard to check the timetable.";
  } finally {
    runningJob = false;
    buttons.forEach((button) => { button.disabled = false; });
    void refreshAgents();
  }
});

showTimetableView();
setInterval(() => {
  if ((!overview.hidden || (scheduling && !scheduling.hidden)) && !document.hidden) void refreshAgents();
}, 1000);
