const workspace = document.querySelector(".workspace-content");
const panels = [...workspace.querySelectorAll("[data-dashboard-panel]")];
const links = [...document.querySelectorAll("[data-panel-link]")];
const panelName = document.querySelector("#workspace-panel-name");

function showPanel(focusPanel = false) {
  const requested = window.location.hash.slice(1);
  const active = panels.find((panel) => panel.id === requested)
    ?? panels.find((panel) => panel.id === workspace.dataset.defaultPanel)
    ?? panels[0];

  for (const panel of panels) {
    panel.hidden = panel !== active;
  }
  for (const link of links) {
    if (link.hash === "#" + active.id) {
      link.setAttribute("aria-current", "location");
      panelName.textContent = link.textContent.trim();
    } else {
      link.removeAttribute("aria-current");
    }
  }
  if (focusPanel) active.focus();
}

showPanel();
window.addEventListener("hashchange", () => showPanel(true));
