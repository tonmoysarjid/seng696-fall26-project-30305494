const panel = document.querySelector("#slot-config");
const draftKey = "timetabling.timeslotDraft";
const loadingDelay = 30;
const minimumSpinnerTime = 240;
const feedback = panel.querySelector(".slot-feedback");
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
  const button = form.querySelector("button[type=submit]");
  const startedAt = performance.now();
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  feedback.textContent = fields.get("action") === "generate" ? "Generating slots…" : "Updating slots…";

  try {
    await waitForLoadingIndicator();
    // The hidden field named "action" shadows the form.action property in browsers.
    const response = await fetch(form.getAttribute("action"), { method: "POST", body: fields });
    if (!response.ok) throw new Error();
    const destination = new URL(response.url);
    if (destination.pathname === "/login") {
      window.location.assign("/login");
      return;
    }
    const updated = new DOMParser().parseFromString(await response.text(), "text/html");
    const nextFeedback = updated.querySelector(".slot-feedback");
    if (!nextFeedback) throw new Error();
    feedback.replaceChildren(...nextFeedback.childNodes);
    if (!response.redirected) return;

    window.history.replaceState(window.history.state, "", destination.pathname + destination.search);
    const week = panel.querySelector(".slot-week");
    week.replaceChildren(...updated.querySelector(".slot-week").childNodes);
    if (fields.get("action") !== "generate") {
      form.replaceWith(updated.querySelector(".slot-form"));
      panel.querySelector(".panel-title").replaceChildren(...updated.querySelector(".panel-title").childNodes);
      restoreDraft();
      panel.querySelector("#slot-start")?.focus({ preventScroll: true });
    } else {
      saveDraft(form, true);
    }
  } catch {
    feedback.textContent = "Could not refresh the slots. Try again or reload the page.";
  } finally {
    const remaining = minimumSpinnerTime - (performance.now() - startedAt);
    if (remaining > 0) await new Promise((resolve) => setTimeout(resolve, remaining));
    button.disabled = false;
    button.removeAttribute("aria-busy");
    saving = false;
  }
});

window.addEventListener("pageshow", (event) => {
  if (!event.persisted) return;
  for (const link of panel.querySelectorAll('[data-slot-navigation][aria-busy="true"]')) {
    link.removeAttribute("aria-busy");
    link.removeAttribute("aria-disabled");
  }
  saving = false;
});

restoreDraft();
