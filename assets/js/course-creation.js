const form = document.querySelector("[data-course-job]");
const dialog = document.querySelector(".course-agent-dialog");
const title = dialog.querySelector("h2");
const progress = dialog.querySelector("[data-course-progress]");
const close = dialog.querySelector("[data-course-close]");
const confirmDelete = dialog.querySelector("[data-course-confirm]");
const removing = form.dataset.courseJob === "delete";
const minimumDisplayMs = 3000;

close.addEventListener("click", () => dialog.close());
dialog.addEventListener("cancel", (event) => {
  if (dialog.hasAttribute("data-working")) event.preventDefault();
});

async function runCourseJob() {
  if (dialog.hasAttribute("data-working")) return;
  const payload = new FormData(form);
  title.textContent = removing ? `Removing ${payload.get("course_id")}` : "Course Agent at work";
  progress.textContent = removing
    ? "The Timetable Coordinator is removing the course and coordinating the release of its bookings."
    : "The agents are checking lecturer availability, course loads, and timetable options.";
  if (confirmDelete) confirmDelete.hidden = true;
  close.hidden = true;
  dialog.setAttribute("data-working", "");
  if (!dialog.open) dialog.showModal();
  dialog.focus();

  const minimumDisplay = new Promise((resolve) => window.setTimeout(resolve, minimumDisplayMs));
  try {
    const response = await fetch(form.getAttribute("action"), { method: "POST", body: payload });
    await minimumDisplay;
    if (response.redirected && response.ok) {
      const destination = new URL(response.url);
      if (removing && destination.searchParams.has("removed")) destination.hash = "course-management";
      window.location.replace(destination);
      return;
    }
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    title.textContent = "Course needs review";
    progress.textContent = page.querySelector(".error[role=alert]")?.textContent.trim()
      || (response.status === 404 ? "This course is no longer available." : "Check the course details and try again.");
  } catch {
    await minimumDisplay;
    title.textContent = "Could not confirm the result";
    progress.textContent = "Check the Courses list before trying again.";
  }
  dialog.removeAttribute("data-working");
  close.textContent = "Close";
  close.hidden = false;
  close.focus();
}

confirmDelete?.addEventListener("click", runCourseJob);

function showDeleteConfirmation() {
  title.textContent = `Delete ${form.elements.course_id.value}?`;
  progress.textContent = "The course will be removed from the timetable.";
  confirmDelete.hidden = false;
  close.textContent = "Cancel";
  close.hidden = false;
  dialog.showModal();
  close.focus();
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (dialog.open) return;
  if (removing) showDeleteConfirmation();
  else void runCourseJob();
});

document.addEventListener("click", (event) => {
  const link = event.target.closest("[data-delete-course]");
  if (!link || event.defaultPrevented || event.button !== 0
    || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || dialog.open) return;
  event.preventDefault();
  form.elements.course_id.value = link.dataset.deleteCourse;
  showDeleteConfirmation();
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    dialog.removeAttribute("data-working");
    if (dialog.open) dialog.close();
  }
});
