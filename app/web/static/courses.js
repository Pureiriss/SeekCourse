import {
  apiFetch,
  badge,
  clearError,
  el,
  formatTime,
  getStoredUser,
  renderNav,
  requireAuth,
  setBusy,
  showError,
} from "./common.js";

if (requireAuth()) {
  renderNav("courses");
}

const user = getStoredUser();
const state = { page: 1, pageSize: 6, total: 0, q: "", teacherId: "" };
const courseList = document.getElementById("course-list");
const errorBox = document.getElementById("error");
const pageInfo = document.getElementById("page-info");
const prevButton = document.getElementById("prev-page");
const nextButton = document.getElementById("next-page");
const teacherPanel = document.getElementById("teacher-panel");
const myCoursesLink = document.getElementById("my-courses-link");

if (user?.role === "teacher") {
  teacherPanel.classList.remove("hidden");
} else if (user?.role === "student" && myCoursesLink) {
  myCoursesLink.classList.remove("hidden");
}

function courseBadges(course) {
  const items = [];
  if (course.is_enrolled) items.push(badge("已选", "green"));
  if (course.remaining_capacity === 0) items.push(badge("已满", "red"));
  else items.push(badge(`剩余 ${course.remaining_capacity}`, "amber"));
  return items;
}

function enrollButton(course) {
  const button = el("button", {
    type: "button",
    className: "btn-primary",
    text: "选课",
  });
  button.addEventListener("click", async () => {
    clearError(errorBox);
    setBusy(button, true, "选课中…");
    try {
      await apiFetch(`/api/v1/courses/${course.id}/enrollment`, { method: "POST" });
      await loadCourses();
    } catch (error) {
      showError(errorBox, error);
    } finally {
      setBusy(button, false);
    }
  });
  return button;
}

function courseCard(course) {
  const isOwner = user?.role === "teacher" && String(user.id) === String(course.teacher.id);
  const detailsLink = el("a", {
    href: `/courses/${course.id}`,
    className: "btn-secondary",
    text: isOwner ? "管理课程" : "查看详情",
  });
  const actions = el("div", { className: "mt-auto flex flex-wrap items-center gap-2 row-divider" });

  if (user?.role === "teacher") {
    actions.append(detailsLink);
  } else if (course.is_enrolled) {
    actions.append(
      el("a", {
        href: `/courses/${course.id}/questions`,
        className: "btn-primary",
        text: "课程问答",
      }),
      detailsLink,
    );
  } else if (course.remaining_capacity <= 0) {
    const full = el("button", {
      type: "button",
      className: "btn-secondary",
      text: "名额已满",
      disabled: "disabled",
    });
    actions.append(full, detailsLink);
  } else {
    actions.append(enrollButton(course), detailsLink);
  }

  return el(
    "article",
    { className: "card card-interactive flex flex-col gap-3" },
    el(
      "div",
      { className: "flex items-start justify-between gap-3" },
      el(
        "div",
        { className: "min-w-0" },
        el("h2", { className: "section-h2", text: course.title }),
        el("p", {
          className: "muted mt-1 tabular-nums",
          text: `${course.teacher.display_name} · 教师 ID ${course.teacher.id}`,
        }),
      ),
      el("div", { className: "flex flex-wrap justify-end gap-3" }, courseBadges(course)),
    ),
    el("p", {
      className: "body-copy whitespace-pre-wrap",
      text: course.description || "暂无课程简介。",
    }),
    el(
      "p",
      { className: "muted tabular-nums" },
      `容量 ${course.capacity} · 已选 ${course.enrolled_count} · 版本 ${course.revision} · 更新于 ${formatTime(course.updated_at)}`,
    ),
    actions,
  );
}

function syncPagination(total) {
  const totalPages = Math.max(1, Math.ceil(total / state.pageSize));
  pageInfo.textContent = `第 ${state.page} / ${totalPages} 页，共 ${total} 门课程`;
  prevButton.disabled = state.page <= 1;
  nextButton.disabled = state.page >= totalPages;
}

function renderCourses(items, total) {
  courseList.replaceChildren();
  if (!items.length) {
    courseList.append(
      el("div", { className: "card md:col-span-2 text-center text-slate-500" }, "没有找到课程。"),
    );
  } else {
    for (const course of items) {
      courseList.append(courseCard(course));
    }
  }

  syncPagination(total);
}

async function loadCourses() {
  clearError(errorBox);
  prevButton.disabled = true;
  nextButton.disabled = true;
  courseList.replaceChildren(el("div", { className: "card md:col-span-2 text-slate-500" }, "加载中…"));
  const params = new URLSearchParams({
    page: String(state.page),
    page_size: String(state.pageSize),
  });
  if (state.q) params.set("q", state.q);
  if (state.teacherId) params.set("teacher_id", state.teacherId);
  try {
    const { data } = await apiFetch(`/api/v1/courses?${params.toString()}`);
    state.total = data.total;
    renderCourses(data.items, data.total);
  } catch (error) {
    courseList.replaceChildren();
    syncPagination(state.total);
    showError(errorBox, error);
  }
}

document.getElementById("filters").addEventListener("submit", (event) => {
  event.preventDefault();
  const q = document.getElementById("filter-q").value.trim();
  const teacherId = document.getElementById("filter-teacher").value.trim();
  if (teacherId && !/^\d+$/.test(teacherId)) {
    showError(errorBox, new Error("教师 ID 必须是正整数。"));
    return;
  }
  state.q = q;
  state.teacherId = teacherId;
  state.page = 1;
  loadCourses();
});

document.getElementById("filter-reset").addEventListener("click", () => {
  document.getElementById("filter-q").value = "";
  document.getElementById("filter-teacher").value = "";
  state.q = "";
  state.teacherId = "";
  state.page = 1;
  loadCourses();
});

prevButton.addEventListener("click", () => {
  if (state.page > 1) {
    state.page -= 1;
    loadCourses();
  }
});

nextButton.addEventListener("click", () => {
  state.page += 1;
  loadCourses();
});

if (user?.role === "teacher") {
  document.getElementById("create-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    clearError(errorBox);
    const button = document.getElementById("create-submit");
    const payload = {
      title: document.getElementById("create-title").value,
      description: document.getElementById("create-description").value,
      capacity: Number(document.getElementById("create-capacity").value),
    };
    setBusy(button, true, "创建中…");
    try {
      await apiFetch("/api/v1/courses", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      event.target.reset();
      document.getElementById("create-capacity").value = "30";
      state.page = 1;
      await loadCourses();
    } catch (error) {
      showError(errorBox, error);
    } finally {
      setBusy(button, false);
    }
  });
}

loadCourses();
