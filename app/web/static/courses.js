import {
  apiFetch,
  capacityMeter,
  clearError,
  el,
  formatTime,
  getStoredUser,
  renderNav,
  requireAuth,
  setBusy,
  showError,
  statusIndicator,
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
const toggleCreate = document.getElementById("toggle-create");
const closeCreate = document.getElementById("close-create");
const myCoursesLink = document.getElementById("my-courses-link");

if (user?.role === "teacher") {
  toggleCreate?.classList.remove("hidden");
} else if (user?.role === "student") {
  myCoursesLink?.classList.remove("hidden");
}

toggleCreate?.addEventListener("click", () => {
  teacherPanel.classList.toggle("hidden");
});

closeCreate?.addEventListener("click", () => {
  teacherPanel.classList.add("hidden");
});

function courseStatuses(course) {
  const items = [];
  if (course.is_enrolled) items.push(statusIndicator("已选", "green"));
  if (course.remaining_capacity === 0) items.push(statusIndicator("名额已满", "red"));
  else items.push(statusIndicator(`余 ${course.remaining_capacity}`, "sky"));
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
    if (isOwner) {
      actions.append(
        el("a", {
          href: `/courses/${course.id}/materials`,
          className: "btn-ghost",
          text: "管理课件",
        }),
      );
    }
  } else if (course.is_enrolled) {
    actions.append(
      el("a", {
        href: `/courses/${course.id}/questions`,
        className: "btn-primary",
        text: "进入问答",
      }),
      detailsLink,
    );
  } else if (course.remaining_capacity <= 0) {
    actions.append(detailsLink);
  } else {
    actions.append(enrollButton(course), detailsLink);
  }

  return el(
    "article",
    { className: "sheet sheet-interactive flex flex-col gap-3" },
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
      el("div", { className: "flex flex-wrap justify-end gap-3" }, courseStatuses(course)),
    ),
    el("p", {
      className: "body-copy whitespace-pre-wrap",
      text: course.description || "暂无课程简介。",
    }),
    el(
      "div",
      { className: "space-y-2" },
      capacityMeter(course.enrolled_count, course.capacity),
      el(
        "p",
        { className: "muted tabular-nums" },
        `已选 ${course.enrolled_count} / ${course.capacity} · 版本 ${course.revision} · 更新于 ${formatTime(course.updated_at)}`,
      ),
    ),
    actions,
  );
}

function syncPagination(total) {
  const totalPages = Math.max(1, Math.ceil(total / state.pageSize));
  pageInfo.textContent = `第 ${state.page} / ${totalPages} 页 · 共 ${total} 门课程`;
  prevButton.disabled = state.page <= 1;
  nextButton.disabled = state.page >= totalPages;
}

function renderCourses(items, total) {
  courseList.replaceChildren();
  if (!items.length) {
    courseList.append(
      el("div", { className: "sheet md:col-span-2 text-center muted" }, "没有找到匹配的课程。"),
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
  courseList.replaceChildren(
    el("div", { className: "sheet md:col-span-2 muted" }, "正在加载课程目录…"),
  );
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
    setBusy(button, true, "正在创建…");
    try {
      await apiFetch("/api/v1/courses", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      event.target.reset();
      document.getElementById("create-capacity").value = "30";
      teacherPanel.classList.add("hidden");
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
