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
  renderNav("my-courses");
}

const user = getStoredUser();
const state = { page: 1, pageSize: 6, total: 0 };
const list = document.getElementById("enrollment-list");
const errorBox = document.getElementById("error");
const pageInfo = document.getElementById("page-info");
const prevButton = document.getElementById("prev-page");
const nextButton = document.getElementById("next-page");

if (user?.role !== "student") {
  document.getElementById("teacher-notice").classList.remove("hidden");
  list.classList.add("hidden");
  prevButton.classList.add("hidden");
  nextButton.classList.add("hidden");
}

function enrollmentCard(enrollment) {
  const course = enrollment.course;
  const withdraw = el("button", {
    type: "button",
    className: "btn-danger",
    text: "退课",
  });
  withdraw.addEventListener("click", async () => {
    if (!window.confirm(`确认退选《${course.title}》？`)) return;
    clearError(errorBox);
    setBusy(withdraw, true, "退课中…");
    try {
      await apiFetch(`/api/v1/courses/${course.id}/enrollment`, { method: "DELETE" });
      await loadEnrollments();
    } catch (error) {
      showError(errorBox, error);
    } finally {
      setBusy(withdraw, false);
    }
  });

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
      el("div", { className: "flex flex-wrap justify-end gap-3" }, [
        statusIndicator("学习中", "green"),
        statusIndicator(`余 ${course.remaining_capacity}`, "sky"),
      ]),
    ),
    el("p", {
      className: "body-copy whitespace-pre-wrap",
      text: course.description || "暂无课程简介。",
    }),
    el(
      "div",
      { className: "space-y-2" },
      capacityMeter(course.enrolled_count, course.capacity),
      el("p", {
        className: "muted tabular-nums",
        text: `选课于 ${formatTime(enrollment.created_at)} · 已选 ${course.enrolled_count} / ${course.capacity}`,
      }),
    ),
    el(
      "div",
      { className: "mt-auto flex flex-wrap items-center gap-2 row-divider" },
      el("a", {
        href: `/courses/${course.id}/questions`,
        className: "btn-primary",
        text: "课程问答",
      }),
      el("a", {
        href: `/courses/${course.id}/materials`,
        className: "btn-secondary",
        text: "资料与笔记",
      }),
      el("a", {
        href: `/courses/${course.id}`,
        className: "btn-secondary",
        text: "详情",
      }),
      withdraw,
    ),
  );
}

function syncPagination(total) {
  const totalPages = Math.max(1, Math.ceil(total / state.pageSize));
  pageInfo.textContent = `第 ${state.page} / ${totalPages} 页 · 共 ${total} 条选课记录`;
  prevButton.disabled = state.page <= 1;
  nextButton.disabled = state.page >= totalPages;
}

function render(items, total) {
  list.replaceChildren();
  if (!items.length) {
    list.append(
      el("div", { className: "sheet md:col-span-2 text-center muted" }, "还没有选择任何课程。"),
    );
  } else {
    for (const enrollment of items) {
      list.append(enrollmentCard(enrollment));
    }
  }
  syncPagination(total);
}

async function loadEnrollments() {
  if (user?.role !== "student") return;
  clearError(errorBox);
  prevButton.disabled = true;
  nextButton.disabled = true;
  list.replaceChildren(
    el("div", { className: "sheet md:col-span-2 muted" }, "正在加载已选课程…"),
  );
  const params = new URLSearchParams({
    page: String(state.page),
    page_size: String(state.pageSize),
  });
  try {
    const { data } = await apiFetch(`/api/v1/users/me/enrollments?${params.toString()}`);
    state.total = data.total;
    render(data.items, data.total);
  } catch (error) {
    list.replaceChildren();
    syncPagination(state.total);
    showError(errorBox, error);
  }
}

prevButton.addEventListener("click", () => {
  if (state.page > 1) {
    state.page -= 1;
    loadEnrollments();
  }
});

nextButton.addEventListener("click", () => {
  state.page += 1;
  loadEnrollments();
});

loadEnrollments();
