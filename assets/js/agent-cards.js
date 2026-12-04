const activityTimers = new WeakMap();

export function updateAgentCard(card, agent) {
  const sequence = agent.sequence == null ? "" : String(agent.sequence);
  const actionCount = String(agent.action_count);
  const hasNewEvent = sequence && sequence !== card.dataset.sequence;
  const hasNewAction = agent.action_count > Number(card.dataset.actionCount);
  if (hasNewEvent || hasNewAction) {
    clearTimeout(activityTimers.get(card));
    card.classList.add("has-new-activity");
    activityTimers.set(card, setTimeout(() => card.classList.remove("has-new-activity"), 1600));
  }
  card.dataset.sequence = sequence;
  card.dataset.actionCount = actionCount;
  card.dataset.state = agent.state;
  card.classList.toggle("is-running", agent.state === "working");
  const status = card.querySelector(".agent-status");
  const label = card.hasAttribute("data-workflow-agent")
    ? ({ready: "Available", working: `Working · ${agent.status}`}[agent.state] ?? agent.status)
    : agent.status;
  if (status.textContent !== label) status.textContent = label;
  const lastTask = card.querySelector("[data-agent-last-task]");
  if (lastTask) {
    lastTask.textContent = agent.last_task;
    lastTask.parentElement.hidden = !agent.last_task;
  }
  card.querySelector("[data-agent-latest]").textContent = agent.latest;
  const detail = card.querySelector("[data-agent-detail]");
  if (detail) {
    detail.textContent = agent.detail;
    detail.hidden = !agent.detail;
  }
  const time = card.querySelector("[data-agent-time]");
  if (time) {
    time.dateTime = agent.timestamp;
    time.textContent = agent.local_time;
    time.hidden = !agent.timestamp;
  }
}

export function showRunAgentCards(dialog, agents, finished = false) {
  const dialogAgents = [...dialog.querySelectorAll("[data-splash-agent]")];
  for (const card of dialogAgents) {
    const agent = agents.get(card.dataset.splashAgent);
    const working = !finished && agent?.state === "working";
    const participated = Boolean(agent && Number(agent.action_count) > Number(card.dataset.startCount));
    const starting = !finished && card.dataset.splashAgent === dialog.dataset.lead
      && !working && !participated;
    card.hidden = !(working || participated || starting);
    card.classList.toggle("is-running", working);
    card.toggleAttribute("data-participated", participated && !working);
    card.toggleAttribute("data-starting", starting);
    if (!card.hidden) {
      const detail = card.querySelector("[data-splash-status]");
      const label = working ? agent.status : starting
        ? `Up next · ${dialog.dataset.firstTask}`
        : agent.last_task ? `Last task · ${agent.last_task}` : "Activity recorded";
      if (detail.textContent !== label) detail.textContent = label;
    }
  }
  dialog.querySelector(".scheduling-dialog-agents").hidden = dialogAgents.every((card) => card.hidden);
}
