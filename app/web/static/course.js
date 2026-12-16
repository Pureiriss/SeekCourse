import {
  apiFetch,
  capacityMeter,
  clearError,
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
const match = window.location.pathname.match(/^\/courses\/(\d+)$/);
if (!match) {
  window.location.replace("/courses");
}
const courseId = match ? match[1] : null;

const errorBox = document.getElementById("error");
const courseView = document.getElementById("course-view");
const studentActions = document.getElementById("student-actions");
const teacherActions = document.getElementById("teacher-actions");
const enrollButton = document.getElementById("enroll-button");
const withdrawButton = document.getElementById("withdraw-button");

let course = null;

function isOwner() {
  return Boolean(
    course && user?.role === "teacher" && String(user.id) === String(course.teacher.id),
  );
}

function renderCourse() {
  courseView.classList.remove("hidden");
  document.getElementById("course-title").textContent = course.title;
  document.getElementById("course-teacher").textContent =
    `${course.teacher.display_name} · 教师 ID ${course.teacher.id}`;
  document.getElementById("course-description").textContent =
    course.description || "暂无课程简介。";
  document.getElementById("course-capacity").textContent = String(course.capacity);
  document.getElementById("course-enrolled").textContent = String(course.enrolled_count);
  document.getElementById("course-remaining").textContent = String(course.remaining_capacity);
  document.getElementById("course-revision").textContent = String(course.revision);
  document.getElementById("course-time").textContent =
    `创建于 ${formatTime(course.created_at)} · 更新于 ${formatTime(course.updated_at)}`;
  document
    .getElementById("course-meter")
    .replaceChildren(capacityMeter(course.enrolled_count, course.capacity));

  const badges = document.getElementById("course-badges");
  const items = [];
  if (course.is_enrolled) items.push(statusIndicator("已选", "green"));
  if (course.remaining_capacity === 0) items.push(statusIndicator("名额已满", "red"));
  else items.push(statusIndicator(`剩余 ${course.remaining_capacity}`, "sky"));
  badges.replaceChildren(...items);

  if (user?.role === "student") {
    studentActions.classList.remove("hidden");
    if (course.is_enrolled) {
      document.getElementById("student-status").textContent =
        "你已选择该课程，可直接访问资料库和课程问答，或随时退课。";
      enrollButton.classList.add("hidden");
      withdrawButton.classList.remove("hidden");
    } else if (course.remaining_capacity === 0) {
      document.getElementById("student-status").textContent = "课程名额已满，暂时无法选课。";
      enrollButton.classList.add("hidden");
      withdrawButton.classList.add("hidden");
    } else {
      document.getElementById("student-status").textContent = "尚未选择该课程，选课后可查看公共资料与使用问答。";
      enrollButton.classList.remove("hidden");
      enrollButton.disabled = false;
      withdrawButton.classList.add("hidden");
    }
  } else {
    studentActions.classList.add("hidden");
  }

  if (isOwner()) {
    teacherActions.classList.remove("hidden");
    document.getElementById("edit-title").value = course.title;
    document.getElementById("edit-capacity").value = String(course.capacity);
    document.getElementById("edit-description").value = course.description;
    loadStats();
  } else {
    teacherActions.classList.add("hidden");
  }

  const knowledgeLinks = document.getElementById("knowledge-links");
  const materialsLink = document.getElementById("materials-link");
  const questionsLink = document.getElementById("questions-link");
  const canAccessMaterials = isOwner() || (user?.role === "student" && course.is_enrolled);
  const canAccessQuestions = user?.role === "student" && course.is_enrolled;
  if (canAccessMaterials) {
    knowledgeLinks.classList.remove("hidden");
    materialsLink.href = `/courses/${course.id}/materials`;
    materialsLink.textContent = isOwner() ? "管理公共资料" : "资料与笔记";
    materialsLink.classList.remove("hidden");
  } else {
    knowledgeLinks.classList.add("hidden");
    materialsLink.classList.add("hidden");
  }
  if (canAccessQuestions) {
    questionsLink.href = `/courses/${course.id}/questions`;
    questionsLink.classList.remove("hidden");
  } else {
    questionsLink.classList.add("hidden");
  }
}

async function loadCourse() {
  clearError(errorBox);
  try {
    const { data } = await apiFetch(`/api/v1/courses/${courseId}`);
    course = data;
    renderCourse();
  } catch (error) {
    courseView.classList.add("hidden");
    showError(errorBox, error);
  }
}

async function loadStats() {
  if (!isOwner()) return;
  try {
    const { data } = await apiFetch(`/api/v1/courses/${courseId}/stats`);
    document.getElementById("stats-enrollments").textContent = String(
      data.enrollment_record_count,
    );
    document.getElementById("stats-materials").textContent = String(data.public_material_count);
  } catch (error) {
    showError(errorBox, error);
  }
}

enrollButton.addEventListener("click", async () => {
  clearError(errorBox);
  setBusy(enrollButton, true, "选课中…");
  try {
    await apiFetch(`/api/v1/courses/${courseId}/enrollment`, { method: "POST" });
    await loadCourse();
  } catch (error) {
    showError(errorBox, error);
  } finally {
    setBusy(enrollButton, false);
  }
});

withdrawButton.addEventListener("click", async () => {
  if (!window.confirm("确认退选该课程？")) return;
  clearError(errorBox);
  setBusy(withdrawButton, true, "退课中…");
  try {
    await apiFetch(`/api/v1/courses/${courseId}/enrollment`, { method: "DELETE" });
    await loadCourse();
  } catch (error) {
    showError(errorBox, error);
  } finally {
    setBusy(withdrawButton, false);
  }
});

document.getElementById("edit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!isOwner()) return;
  clearError(errorBox);
  const button = document.getElementById("edit-submit");
  const payload = {
    title: document.getElementById("edit-title").value,
    capacity: Number(document.getElementById("edit-capacity").value),
    description: document.getElementById("edit-description").value,
  };
  setBusy(button, true, "保存中…");
  try {
    const { data } = await apiFetch(`/api/v1/courses/${courseId}`, {
      method: "PATCH",
      headers: { "X-Expected-Revision": String(course.revision) },
      body: JSON.stringify(payload),
    });
    course = data;
    renderCourse();
    window.alert("课程已保存。");
  } catch (error) {
    if (error.code === "STALE_REVISION") {
      error.message = "课程已被修改，请刷新页面后重新编辑。";
    }
    showError(errorBox, error);
  } finally {
    setBusy(button, false);
  }
});

document.getElementById("refresh-stats").addEventListener("click", loadStats);

document.getElementById("delete-course").addEventListener("click", async () => {
  if (!isOwner()) return;
  if (!window.confirm(`确认删除课程《${course.title}》？`)) return;
  clearError(errorBox);
  const button = document.getElementById("delete-course");
  setBusy(button, true, "删除中…");
  try {
    await apiFetch(`/api/v1/courses/${courseId}`, {
      method: "DELETE",
      headers: { "X-Expected-Revision": String(course.revision) },
    });
    window.location.href = "/courses";
  } catch (error) {
    showError(errorBox, error);
  } finally {
    setBusy(button, false);
  }
});

if (courseId) {
  loadCourse();
}
