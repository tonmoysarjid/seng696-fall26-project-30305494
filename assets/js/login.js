const form = document.querySelector("#sign-in-form");
const password = document.querySelector("#password");
const visibility = document.querySelector("#password-visibility");
const submit = document.querySelector("#sign-in-button");
const progress = document.querySelector("#sign-in-progress");

visibility.hidden = false;
function setPasswordVisibility(show) {
  password.type = show ? "text" : "password";
  visibility.setAttribute("aria-pressed", String(show));
  visibility.title = show ? "Hide password" : "Show password";
}

visibility.addEventListener("click", () => {
  setPasswordVisibility(password.type === "password");
});

form.addEventListener("submit", (event) => {
  if (submit.disabled) {
    event.preventDefault();
    return;
  }
  submit.disabled = true;
  progress.textContent = "Signing in…";
});

window.addEventListener("pageshow", () => {
  submit.disabled = false;
  progress.textContent = "";
  setPasswordVisibility(false);
});
