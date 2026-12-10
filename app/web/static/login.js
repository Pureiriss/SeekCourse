import {
  apiFetch,
  clearError,
  getToken,
  setBusy,
  setSession,
  showError,
} from "./common.js";

if (getToken()) {
  window.location.replace("/courses");
}

const tabLogin = document.getElementById("tab-login");
const tabRegister = document.getElementById("tab-register");
const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");
const errorBox = document.getElementById("error");
const roleSelect = document.getElementById("register-role");
const inviteWrap = document.getElementById("invite-wrap");
const inviteInput = document.getElementById("register-invite");

function setMode(mode) {
  const loginMode = mode === "login";
  loginForm.classList.toggle("hidden", !loginMode);
  registerForm.classList.toggle("hidden", loginMode);
  tabLogin.className = loginMode
    ? "btn flex-1 bg-white text-slate-900 shadow-sm"
    : "btn flex-1 text-slate-600";
  tabRegister.className = !loginMode
    ? "btn flex-1 bg-white text-slate-900 shadow-sm"
    : "btn flex-1 text-slate-600";
  clearError(errorBox);
}

function syncInvite() {
  const isTeacher = roleSelect.value === "teacher";
  inviteWrap.classList.toggle("hidden", !isTeacher);
  inviteInput.required = isTeacher;
}

tabLogin.addEventListener("click", () => setMode("login"));
tabRegister.addEventListener("click", () => setMode("register"));
roleSelect.addEventListener("change", syncInvite);
syncInvite();

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError(errorBox);
  const button = document.getElementById("login-submit");
  setBusy(button, true, "登录中…");
  try {
    const { data } = await apiFetch("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({
        username: document.getElementById("login-username").value,
        password: document.getElementById("login-password").value,
      }),
    });
    setSession(data.access_token, data.user);
    window.location.href = "/courses";
  } catch (error) {
    if (error.details?.length) {
      error.message = error.details[0].message;
    }
    showError(errorBox, error);
  } finally {
    setBusy(button, false);
  }
});

registerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError(errorBox);
  const role = roleSelect.value;
  const username = document.getElementById("register-username").value;
  const password = document.getElementById("register-password").value;
  const button = document.getElementById("register-submit");

  const payload = {
    username,
    password,
    display_name: document.getElementById("register-display-name").value,
    role,
  };
  if (role === "teacher") {
    const invite = inviteInput.value.trim();
    if (!invite) {
      showError(errorBox, new Error("教师注册需要邀请码。"));
      return;
    }
    payload.teacher_invite_code = invite;
  }

  setBusy(button, true, "注册中…");
  try {
    await apiFetch("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const { data } = await apiFetch("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setSession(data.access_token, data.user);
    window.location.href = "/courses";
  } catch (error) {
    if (error.details?.length) {
      error.message = error.details[0].message;
    }
    showError(errorBox, error);
  } finally {
    setBusy(button, false);
  }
});
