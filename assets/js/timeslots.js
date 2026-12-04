import { showRunAgentCards } from "./agent-cards.js";

const panel = document.querySelector("#slot-config");
const draftKey = "timetabling.timeslotDraft";
const loadingDelay = 30;
const minimumSchedulingDisplayMs = 3000;
const feedback = panel.querySelector(".slot-feedback");
const agentDialog = document.querySelector("#timeslot-agent-dialog");
const agentHeader = agentDialog.querySelector(".course-agent-dialog-header");
const agentStatus = agentDialog.querySelector("[data-timeslot-agent-status]");
const agentCards = [...agentDialog.querySelectorAll("[data-splash-agent]")];
let saving = false;

function waitForLoadingIndicator() {
  return new Promise((resolve) => setTimeout(resolve, loadingDelay));
}

function generator() {
  const form = panel.querySelector(".slot-form");
  return form.elements.action.value === "generate" ? form : null;
}

function saveDraft(form, syncUrl = false) {
  if (form !== generator()) return;
  const fields = new FormData(form);
  const draft = {
    weekdays: fields.getAll("weekdays"),
    start: fields.get("start"),
    end: fields.get("end"),
  };
  if (syncUrl) {
    const url = new URL(window.location.href);
    url.searchParams.set("days", draft.weekdays.join(","));
    url.searchParams.set("start", draft.start);
    url.searchParams.set("end", draft.end);
    url.searchParams.delete("lunch");
    window.history.replaceState(window.history.state, "", url);
  }
  try {
    sessionStorage.setItem(draftKey, JSON.stringify(draft));
  } catch {
    // Slot generation still works when storage is unavailable.
  }
}

function restoreDraft() {
  const form = generator();
  if (!form) return;
  if (new URLSearchParams(window.location.search).has("days")) {
    saveDraft(form);
    return;
  }
  try {
    const saved = JSON.parse(sessionStorage.getItem(draftKey));
    if (!saved || !Array.isArray(saved.weekdays)) return;
    for (const day of form.querySelectorAll('input[name="weekdays"]')) {
      day.checked = saved.weekdays.includes(day.value);
    }
    form.elements.start.value = saved.start;
    form.elements.end.value = saved.end;
  } catch {
    // Use the server-rendered defaults if the browser cannot restore a draft.
  }
}

panel.addEventListener("change", (event) => {
  if (event.target.form) saveDraft(event.target.form, true);
});

panel.addEventListener("click", async (event) => {
  const link = event.target.closest("[data-slot-navigation]");
  if (!link || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  if (saving) return;
  saving = true;
  link.setAttribute("aria-busy", "true");
  link.setAttribute("aria-disabled", "true");
  await waitForLoadingIndicator();
  window.location.assign(link.href);
});

panel.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches(".slot-form")) return;
  event.preventDefault();
  if (saving) return;
  saving = true;
  saveDraft(form);
  const fields = new FormData(form);
  const action = fields.get("action");
  const button = form.querySelector("button[type=submit]");
  const startedAt = performance.now();
  const polling = new AbortController();
  let requestPending = false;
  let resultAgents = new Map();
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  feedback.textContent = "";
  agentStatus.textContent = {
    generate: "Generating the selected weekly slots and checking which classes need to move.",
    delete: "Removing the slot and checking which classes need to move.",
    edit: "Updating the slot and checking its scheduled classes.",
  }[action] ?? "Checking the timetable after the slot change.";
  agentHeader.classList.add("is-running");
  for (const card of agentCards) card.dataset.startCount = card.dataset.actionCount;
  showRunAgentCards(agentDialog, resultAgents);
  agentDialog.setAttribute("data-working", "");
  agentDialog.showModal();
  const pollTimer = window.setInterval(async () => {
    if (document.hidden || requestPending) return;
    requestPending = true;
    try {
      const result = await fetch("/dashboard/agents", { signal: polling.signal });
      if (!result.ok || result.redirected) return;
      const { agents, workflow } = await result.json();
      if (polling.signal.aborted || !workflow?.run_id || workflow.run_id === agentDialog.dataset.runId) return;
      resultAgents = new Map(agents.map((agent) => [agent.id, agent]));
      showRunAgentCards(agentDialog, resultAgents);
      if (workflow.stage === "ranking" || workflow.stage === "reserving") {
        const current = [workflow.course, `${workflow.checked} of ${workflow.total} sessions checked`]
          .filter(Boolean).join(" · ");
        if (agentStatus.textContent !== current) agentStatus.textContent = current;
      }
    } catch {
      // The submitted change can still finish if activity polling is unavailable.
    } finally {
      requestPending = false;
    }
  }, 300);

  try {
    // The hidden field named "action" shadows the form.action property in browsers.
    const response = await fetch(form.getAttribute("action"), { method: "POST", body: fields });
    if (!response.ok) throw new Error();
    const destination = new URL(response.url);
    if (destination.pathname === "/login") {
      window.location.assign("/login");
      return;
    }
    const updated = new DOMParser().parseFromString(await response.text(), "text/html");
    const nextDialog = updated.querySelector("#timeslot-agent-dialog");
    if (nextDialog?.dataset.runId && nextDialog.dataset.runId !== agentDialog.dataset.runId) {
      resultAgents = new Map([...nextDialog.querySelectorAll("[data-splash-agent]")].map((card) => [
        card.dataset.splashAgent, { action_count: card.dataset.actionCount, last_task: card.dataset.lastTask },
      ]));
      agentDialog.dataset.runId = nextDialog.dataset.runId;
      for (const card of agentCards) {
        const agent = resultAgents.get(card.dataset.splashAgent);
        if (agent) card.dataset.actionCount = agent.action_count;
      }
    }
    const nextFeedback = updated.querySelector(".slot-feedback");
    if (!nextFeedback) throw new Error();
    feedback.replaceChildren(...nextFeedback.childNodes);
    if (!response.redirected) return;

    window.history.replaceState(window.history.state, "", destination.pathname + destination.search);
    const week = panel.querySelector(".slot-week");
    week.replaceChildren(...updated.querySelector(".slot-week").childNodes);
    if (action !== "generate") {
      form.replaceWith(updated.querySelector(".slot-form"));
      panel.querySelector(".panel-title").replaceChildren(...updated.querySelector(".panel-title").childNodes);
      restoreDraft();
    } else {
      saveDraft(form, true);
    }
  } catch {
    feedback.textContent = "Could not refresh the slots. Try again or reload the page.";
  } finally {
    window.clearInterval(pollTimer);
    polling.abort();
    agentHeader.classList.remove("is-running");
    agentDialog.removeAttribute("data-working");
    agentDialog.setAttribute("data-finished", "");
    agentStatus.textContent = feedback.querySelector(".error")?.textContent.trim()
      || (feedback.querySelector(".success") ? "The scheduling check is complete." : feedback.textContent.trim());
    showRunAgentCards(agentDialog, resultAgents, true);
    const remaining = Math.max(900, minimumSchedulingDisplayMs - (performance.now() - startedAt));
    await new Promise((resolve) => setTimeout(resolve, remaining));
    agentDialog.close();
    agentDialog.removeAttribute("data-finished");
    button.disabled = false;
    button.removeAttribute("aria-busy");
    (button.isConnected ? button : panel.querySelector("#slot-start"))?.focus({ preventScroll: true });
    saving = false;
  }
});

agentDialog.addEventListener("cancel", (event) => event.preventDefault());

window.addEventListener("pageshow", (event) => {
  if (!event.persisted) return;
  for (const link of panel.querySelectorAll('[data-slot-navigation][aria-busy="true"]')) {
    link.removeAttribute("aria-busy");
    link.removeAttribute("aria-disabled");
  }
  saving = false;
});

restoreDraft();
