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
  card.querySelector(".agent-status").textContent = agent.status;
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
