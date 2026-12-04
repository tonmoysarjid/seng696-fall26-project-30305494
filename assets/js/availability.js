const dialog = document.querySelector("#availability-agent-dialog");
const header = dialog.querySelector("header");
const status = dialog.querySelector("[role=status]");
const close = dialog.querySelector("[data-close-availability]");

close.addEventListener("click", () => dialog.close());
dialog.addEventListener("cancel", (event) => {
  if (close.hidden) event.preventDefault();
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!form.matches("[data-availability-agent-job]")) return;
  event.preventDefault();
  if (dialog.open) return;
  close.hidden = true;
  header.classList.add("is-running");
  dialog.setAttribute("data-working", "");
  const fields = new FormData(form);
  status.textContent = {
    release: "Marking the selected slot unavailable and checking for any class to move.",
    clear: "Clearing your weekly slots and checking the affected classes.",
  }[fields.get("action")] ?? "Saving availability and looking for new times for affected classes.";
  dialog.showModal();
  const minimumDisplay = new Promise((resolve) => window.setTimeout(resolve, 3000));
  try {
    const response = await fetch(form.getAttribute("action"), { method: "POST", body: fields });
    await minimumDisplay;
    if (response.ok && response.redirected) {
      window.location.replace(response.url);
      return;
    }
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    status.textContent = page.querySelector(".error[role=alert]")?.textContent.trim()
      || "Your availability could not be updated. Check your slots before trying again.";
  } catch {
    await minimumDisplay;
    status.textContent = "Could not confirm the change. Reload the page to check the slots.";
  }
  header.classList.remove("is-running");
  dialog.removeAttribute("data-working");
  close.hidden = false;
  close.focus();
});
