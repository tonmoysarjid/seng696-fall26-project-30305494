const agentGrid = document.querySelector("#dashboard-agent-grid");
const agentCards = new Map(
  [...agentGrid.querySelectorAll("[data-overview-agent]")].map((card) => [card.dataset.overviewAgent, card]),
);
const runForm = document.querySelector("#run-with-agents");
const runStatus = document.querySelector("#agent-run-status");
const overview = document.querySelector("#overview");
let polling = false;

async function refreshAgents() {
  if (polling) return;
  polling = true;
  try {
    const response = await fetch("/dashboard/agents");
    if (!response.ok || response.redirected) return;
    const { agents } = await response.json();
    for (const agent of agents) {
      const card = agentCards.get(agent.id);
      if (!card) continue;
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
      detail.textContent = agent.detail;
      detail.hidden = !agent.detail;
      const time = card.querySelector("[data-agent-time]");
      time.dateTime = agent.timestamp;
      time.textContent = agent.timestamp ? agent.timestamp.slice(11, 19) + " UTC" : "";
      time.hidden = !agent.timestamp;
    }
  } catch {
    // Keep the last successfully loaded states when a poll fails.
  } finally {
    polling = false;
  }
}

runForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = runForm.querySelector("button");
  if (button.disabled) return;
  button.disabled = true;
  runStatus.hidden = false;
  runStatus.textContent = "Scheduling is running. Watch the agent cards for updates.";
  try {
    const response = await fetch(runForm.action, { method: "POST", body: new FormData(runForm) });
    if (!response.ok) throw new Error();
    if (new URL(response.url).pathname === "/login") {
      window.location.assign("/login");
      return;
    }
    const updated = new DOMParser().parseFromString(await response.text(), "text/html");
    const error = updated.querySelector(".workspace-error");
    if (error) {
      runStatus.textContent = error.textContent;
      return;
    }
    for (const selector of [".workspace-metrics", "#timetable", "#unresolved", "#activity"]) {
      const current = document.querySelector(selector);
      const next = updated.querySelector(selector);
      if (current && next) current.replaceChildren(...next.childNodes);
    }
    runStatus.textContent = "Scheduling finished. Open the Published timetable panel to see the result.";
  } catch {
    runStatus.textContent = "Could not load the scheduling result. Refresh the dashboard to check the timetable.";
  } finally {
    button.disabled = false;
    void refreshAgents();
  }
});

setInterval(() => {
  if (!overview.hidden && !document.hidden) void refreshAgents();
}, 1000);
