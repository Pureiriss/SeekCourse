const TOKEN_KEY = "seekcourse.token";
const USER_KEY = "seekcourse.user";

export function getToken() {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function getStoredUser() {
  try {
    return JSON.parse(sessionStorage.getItem(USER_KEY) || "null");
  } catch {
    return null;
  }
}

export function setSession(token, user) {
  sessionStorage.setItem(TOKEN_KEY, token);
  sessionStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function updateStoredUser(user) {
  sessionStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession() {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(USER_KEY);
}

export function requireAuth() {
  if (!getToken()) {
    window.location.replace("/");
    return false;
  }
  return true;
}

export async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(path, { ...options, headers });
  const isAuthEndpoint = path.startsWith("/api/v1/auth/");
  if (response.status === 401 && !isAuthEndpoint) {
    clearSession();
    window.location.replace("/");
    throw new Error("登录已失效，请重新登录。");
  }

  if (response.status === 204) {
    return { response, data: null };
  }

  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const message = data?.error?.message || `请求失败（${response.status}）`;
    const error = new Error(message);
    error.code = data?.error?.code;
    error.status = response.status;
    error.requestId = data?.error?.request_id;
    error.details = data?.error?.details || [];
    throw error;
  }

  return { response, data };
}

export async function downloadWithAuth(path, fallbackName = "download") {
  const headers = new Headers();
  const token = getToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await fetch(path, { headers });
  if (response.status === 401) {
    clearSession();
    window.location.replace("/");
    throw new Error("登录已失效，请重新登录。");
  }
  if (!response.ok) {
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    const error = new Error(data?.error?.message || `下载失败（${response.status}）`);
    error.code = data?.error?.code;
    error.status = response.status;
    throw error;
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fallbackName;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined) continue;
    if (key === "className") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "dataset") Object.assign(node.dataset, value);
    else if (key.startsWith("on") && typeof value === "function") {
      node.addEventListener(key.slice(2).toLowerCase(), value);
    } else {
      node.setAttribute(key, value);
    }
  }
  for (const child of children) {
    if (child === null || child === undefined) continue;
    if (Array.isArray(child)) {
      node.append(...child.filter((item) => item !== null && item !== undefined));
    } else if (child instanceof Node) {
      node.append(child);
    } else {
      node.append(document.createTextNode(String(child)));
    }
  }
  return node;
}

export function badge(text, tone = "slate") {
  return el(
    "span",
    { className: `status-inline status-${tone}` },
    el("span", { className: "status-dot", "aria-hidden": "true" }),
    text,
  );
}

export function setBusy(button, busy, text = "处理中…") {
  if (!button) return;
  if (busy) {
    button.dataset.originalText = button.textContent || "";
    button.disabled = true;
    button.textContent = text;
  } else {
    button.disabled = false;
    button.textContent = button.dataset.originalText || button.textContent;
  }
}

export function showError(container, error) {
  if (!container) return;
  container.textContent = error?.message || String(error);
  container.classList.remove("hidden");
}

export function clearError(container) {
  if (!container) return;
  container.textContent = "";
  container.classList.add("hidden");
}

export function formatTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

export function roleLabel(role) {
  return role === "teacher" ? "教师" : "学生";
}

async function editProfile(active) {
  const user = getStoredUser();
  if (!user) return;
  const nextName = window.prompt("修改昵称", user.display_name);
  if (nextName === null) return;
  try {
    const { data } = await apiFetch("/api/v1/users/me", {
      method: "PATCH",
      body: JSON.stringify({ display_name: nextName }),
    });
    updateStoredUser(data);
    renderNav(active);
  } catch (error) {
    window.alert(error.message);
  }
}

function brandLogo() {
  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("width", "26");
  svg.setAttribute("height", "26");
  svg.setAttribute("viewBox", "0 0 26 26");
  svg.setAttribute("fill", "none");
  svg.setAttribute("aria-hidden", "true");

  const frame = document.createElementNS(svgNS, "rect");
  frame.setAttribute("x", "1.5");
  frame.setAttribute("y", "1.5");
  frame.setAttribute("width", "23");
  frame.setAttribute("height", "23");
  frame.setAttribute("rx", "6");
  frame.setAttribute("fill", "#1d4ed8");

  const book = document.createElementNS(svgNS, "path");
  book.setAttribute("d", "M7.5 8.5h5v9h-5a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1Zm6 0h5a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-5v-9Z");
  book.setAttribute("stroke", "#ffffff");
  book.setAttribute("stroke-width", "1.6");
  book.setAttribute("stroke-linejoin", "round");

  svg.append(frame, book);
  return svg;
}

export function renderNav(active = "") {
  const nav = document.getElementById("nav");
  if (!nav) return;
  const user = getStoredUser();

  const brand = el(
    "a",
    { href: user ? "/courses" : "/", className: "brand-mark" },
    brandLogo(),
    "SeekCourse",
  );

  const links = el("div", { className: "flex flex-wrap items-center gap-2" });
  if (user) {
    links.append(
      el("a", {
        href: "/courses",
        className: `nav-link ${active === "courses" ? "nav-link-active" : ""}`,
        text: "课程目录",
      }),
    );
    if (user.role === "student") {
      links.append(
        el("a", {
          href: "/my-courses",
          className: `nav-link ${active === "my-courses" ? "nav-link-active" : ""}`,
          text: "我的课程",
        }),
      );
    }
    const profileButton = el(
      "button",
      {
        type: "button",
        className: "nav-link",
        title: "点击修改昵称",
        onclick: () => editProfile(active),
      },
      `${user.display_name}`,
      el("span", { className: "ml-1 muted", text: `· ${roleLabel(user.role)}` }),
    );
    links.append(profileButton);
    links.append(
      el("button", {
        type: "button",
        className: "btn-ghost",
        text: "退出",
        onclick: () => {
          clearSession();
          window.location.href = "/";
        },
      }),
    );
  } else {
    links.append(el("a", { href: "/", className: "btn-primary", text: "登录" }));
  }

  nav.className = "site-header";
  nav.replaceChildren(
    el(
      "div",
      { className: "mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3" },
      brand,
      links,
    ),
  );
}
