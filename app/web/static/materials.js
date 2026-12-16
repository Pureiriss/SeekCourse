import {
  apiFetch,
  clearError,
  downloadWithAuth,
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
const match = window.location.pathname.match(/^\/courses\/(\d+)\/materials$/);
if (!match) {
  window.location.replace("/courses");
}
const courseId = match ? match[1] : null;
const queryParams = new URLSearchParams(window.location.search);
let highlightMaterialId = queryParams.get("material_id");

const state = { page: 1, pageSize: 6, total: 0, q: "", visibility: "" };
let editingMaterial = null;

const errorBox = document.getElementById("error");
const infoBox = document.getElementById("info");
const pageTitle = document.getElementById("page-title");
const pageSubtitle = document.getElementById("page-subtitle");
const backCourse = document.getElementById("back-course");
const goQuestions = document.getElementById("go-questions");
const uploadPanel = document.getElementById("upload-panel");
const uploadHeading = document.getElementById("upload-heading");
const uploadHint = document.getElementById("upload-hint");
const uploadDropzone = document.getElementById("upload-dropzone");
const uploadFileInput = document.getElementById("upload-file");
const uploadFileMeta = document.getElementById("upload-file-meta");
const filterPanel = document.getElementById("filter-panel");
const filterVisibility = document.getElementById("filter-visibility");
const materialList = document.getElementById("material-list");
const pagination = document.getElementById("pagination");
const pageInfo = document.getElementById("page-info");
const prevButton = document.getElementById("prev-page");
const nextButton = document.getElementById("next-page");
const highlightSection = document.getElementById("highlight-section");
const highlightCard = document.getElementById("highlight-card");
const editPanel = document.getElementById("edit-panel");
const editMeta = document.getElementById("edit-meta");
const editTitle = document.getElementById("edit-title");
const editFile = document.getElementById("edit-file");

if (courseId) {
  backCourse.href = `/courses/${courseId}`;
  goQuestions.href = `/courses/${courseId}/questions`;
}

function showInfo(text) {
  infoBox.textContent = text;
  infoBox.classList.remove("hidden");
}

function clearInfo() {
  infoBox.textContent = "";
  infoBox.classList.add("hidden");
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function fileExtensionLabel(filename) {
  const parts = String(filename || "").split(".");
  const ext = parts.length > 1 ? parts.pop().toUpperCase() : "DOC";
  return ext.slice(0, 4);
}

function fileKindClass(filename) {
  const ext = fileExtensionLabel(filename);
  if (ext === "PDF") return "file-kind file-kind-pdf";
  if (ext === "MD") return "file-kind file-kind-md";
  return "file-kind";
}

function canEdit(material) {
  return Boolean(user && String(material.owner_id) === String(user.id));
}

function updateSelectedFileMeta() {
  const file = uploadFileInput.files?.[0];
  uploadFileMeta.textContent = file
    ? `已选择：${file.name}（${formatBytes(file.size)}）`
    : "支持 .txt / .md / .pdf";
}

if (uploadDropzone && uploadFileInput) {
  uploadFileInput.addEventListener("change", updateSelectedFileMeta);
  uploadDropzone.addEventListener("dragover", (event) => {
    event.preventDefault();
    uploadDropzone.classList.add("dropzone-active");
  });
  uploadDropzone.addEventListener("dragleave", () => {
    uploadDropzone.classList.remove("dropzone-active");
  });
  uploadDropzone.addEventListener("drop", (event) => {
    event.preventDefault();
    uploadDropzone.classList.remove("dropzone-active");
    if (event.dataTransfer?.files?.length) {
      uploadFileInput.files = event.dataTransfer.files;
      updateSelectedFileMeta();
    }
  });
}

function startEdit(material) {
  editingMaterial = material;
  editMeta.textContent = `当前文件：${material.filename} · 版本 ${material.revision}`;
  editTitle.value = material.title;
  editFile.value = "";
  editPanel.classList.remove("hidden");
  editPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function cancelEdit() {
  editingMaterial = null;
  editFile.value = "";
  editPanel.classList.add("hidden");
}

function materialCard(material, highlighted = false) {
  const isPublic = material.visibility === "public";
  const downloadBtn = el("button", {
    type: "button",
    className: "btn-secondary",
    text: "下载原件",
  });
  downloadBtn.addEventListener("click", async () => {
    clearError(errorBox);
    setBusy(downloadBtn, true, "下载中…");
    try {
      await downloadWithAuth(
        `/api/v1/courses/${courseId}/materials/${material.id}/download`,
        material.filename,
      );
    } catch (error) {
      showError(errorBox, error);
    } finally {
      setBusy(downloadBtn, false);
    }
  });

  const actionNodes = [downloadBtn];
  if (canEdit(material)) {
    const editBtn = el("button", {
      type: "button",
      className: "btn-secondary",
      text: "编辑",
      onclick: () => startEdit(material),
    });
    const deleteBtn = el("button", {
      type: "button",
      className: "btn-danger",
      text: "删除",
    });
    deleteBtn.addEventListener("click", async () => {
      if (!window.confirm(`确认删除《${material.title}》？`)) return;
      clearError(errorBox);
      clearInfo();
      setBusy(deleteBtn, true, "删除中…");
      try {
        await apiFetch(`/api/v1/courses/${courseId}/materials/${material.id}`, {
          method: "DELETE",
          headers: { "X-Expected-Revision": String(material.revision) },
        });
        if (editingMaterial && String(editingMaterial.id) === String(material.id)) {
          cancelEdit();
        }
        if (highlightMaterialId && String(highlightMaterialId) === String(material.id)) {
          highlightSection.classList.add("hidden");
          highlightMaterialId = null;
        }
        await loadMaterials();
      } catch (error) {
        if (error.code === "STALE_REVISION") {
          error.message = "资料版本已变化，请刷新列表后重试。";
        }
        showError(errorBox, error);
      } finally {
        setBusy(deleteBtn, false);
      }
    });
    actionNodes.push(editBtn, deleteBtn);
  }

  return el(
    "article",
    {
      className: `sheet sheet-interactive flex flex-col gap-3 ${highlighted ? "sheet-highlight" : ""}`,
    },
    el(
      "div",
      { className: "flex items-start justify-between gap-4" },
      el(
        "div",
        { className: "flex items-start gap-3 min-w-0" },
        el("div", {
          className: fileKindClass(material.filename),
          text: fileExtensionLabel(material.filename),
        }),
        el(
          "div",
          { className: "min-w-0" },
          el("h3", { className: "section-h2", text: material.title }),
          el("p", {
            className: "muted mt-1 tabular-nums",
            text: `${material.filename} · ${formatBytes(material.size_bytes)} · ID ${material.id}`,
          }),
        ),
      ),
      el("div", { className: "flex flex-wrap justify-end gap-3" }, [
        statusIndicator(isPublic ? "公共资料" : "个人笔记", isPublic ? "sky" : "green"),
        statusIndicator(`v${material.revision}`, "slate"),
      ]),
    ),
    el(
      "div",
      { className: "flex flex-wrap items-center justify-between gap-3 row-divider" },
      el("p", {
        className: "muted tabular-nums",
        text: `更新于 ${formatTime(material.updated_at)}`,
      }),
      el("div", { className: "flex flex-wrap items-center gap-2" }, actionNodes),
    ),
  );
}

function syncPagination(total) {
  const totalPages = Math.max(1, Math.ceil(total / state.pageSize));
  pageInfo.textContent = `第 ${state.page} / ${totalPages} 页 · 共 ${total} 份资料`;
  prevButton.disabled = state.page <= 1;
  nextButton.disabled = state.page >= totalPages;
}

function renderMaterials(items, total) {
  materialList.replaceChildren();
  if (!items.length) {
    materialList.append(
      el("div", { className: "sheet text-center muted" }, "暂无符合条件的资料或笔记。"),
    );
  } else {
    for (const material of items) {
      const isHighlighted =
        highlightMaterialId && String(material.id) === String(highlightMaterialId);
      materialList.append(materialCard(material, Boolean(isHighlighted)));
    }
  }
  syncPagination(total);
}

async function loadHighlightedMaterial() {
  if (!highlightMaterialId) {
    highlightSection.classList.add("hidden");
    return;
  }
  try {
    const { data } = await apiFetch(
      `/api/v1/courses/${courseId}/materials/${encodeURIComponent(highlightMaterialId)}`,
    );
    highlightCard.replaceChildren(materialCard(data, true));
    highlightSection.classList.remove("hidden");
  } catch (error) {
    highlightSection.classList.add("hidden");
    showError(errorBox, error);
  }
}

async function loadMaterials() {
  clearError(errorBox);
  prevButton.disabled = true;
  nextButton.disabled = true;
  materialList.replaceChildren(el("div", { className: "sheet muted" }, "正在加载资料列表…"));
  const params = new URLSearchParams({
    page: String(state.page),
    page_size: String(state.pageSize),
  });
  if (state.q) params.set("q", state.q);
  if (state.visibility) params.set("visibility", state.visibility);
  try {
    const { data } = await apiFetch(`/api/v1/courses/${courseId}/materials?${params.toString()}`);
    state.total = data.total;
    renderMaterials(data.items, data.total);
  } catch (error) {
    materialList.replaceChildren();
    syncPagination(state.total);
    showError(errorBox, error);
  }
}

async function init() {
  if (!courseId) return;
  try {
    const { data: course } = await apiFetch(`/api/v1/courses/${courseId}`);
    pageTitle.textContent = `${course.title} · 资料与笔记`;
    pageSubtitle.textContent = `授课教师：${course.teacher.display_name}`;

    const isOwner =
      user?.role === "teacher" && String(user.id) === String(course.teacher.id);
    const isEnrolledStudent = user?.role === "student" && course.is_enrolled;

    if (!isOwner && !isEnrolledStudent) {
      showError(
        errorBox,
        new Error(
          user?.role === "teacher"
            ? "仅本课教师可访问该课程资料。"
            : "请先选课后再访问课程资料和个人笔记。",
        ),
      );
      return;
    }

    uploadPanel.classList.remove("hidden");
    filterPanel.classList.remove("hidden");
    pagination.classList.remove("hidden");

    if (isOwner) {
      uploadHeading.textContent = "上传公共课件资料";
      uploadHint.textContent =
        "公共资料对该课程已选学生可见，支持 .txt、.md、.pdf（上限 5 MiB）。";
      filterVisibility.value = "public";
    } else {
      uploadHeading.textContent = "上传个人学习笔记";
      uploadHint.textContent =
        "私有笔记仅本人可见并参与本课程问答检索，支持 .txt、.md、.pdf（上限 5 MiB）。";
      goQuestions.classList.remove("hidden");
    }

    await Promise.all([loadHighlightedMaterial(), loadMaterials()]);
  } catch (error) {
    showError(errorBox, error);
  }
}

document.getElementById("upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError(errorBox);
  clearInfo();
  const titleInput = document.getElementById("upload-title");
  const file = uploadFileInput.files?.[0];
  if (!file) {
    showError(errorBox, new Error("请选择要上传的文件。"));
    return;
  }
  const formData = new FormData();
  formData.append("title", titleInput.value);
  formData.append("file", file);

  const button = document.getElementById("upload-submit");
  setBusy(button, true, "正在解析与向量化…");
  try {
    await apiFetch(`/api/v1/courses/${courseId}/materials`, {
      method: "POST",
      body: formData,
    });
    event.target.reset();
    updateSelectedFileMeta();
    state.page = 1;
    showInfo("资料上传并向量化完成。");
    await loadMaterials();
  } catch (error) {
    showError(errorBox, error);
  } finally {
    setBusy(button, false);
  }
});

document.getElementById("edit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!editingMaterial) return;
  clearError(errorBox);
  clearInfo();
  const formData = new FormData();
  formData.append("title", editTitle.value);
  const file = editFile.files?.[0];
  if (file) {
    formData.append("file", file);
  }

  const button = document.getElementById("edit-submit");
  setBusy(button, true, "正在保存…");
  try {
    const { data } = await apiFetch(
      `/api/v1/courses/${courseId}/materials/${editingMaterial.id}`,
      {
        method: "PATCH",
        headers: { "X-Expected-Revision": String(editingMaterial.revision) },
        body: formData,
      },
    );
    cancelEdit();
    showInfo(`《${data.title}》已更新至版本 ${data.revision}。`);
    await Promise.all([loadHighlightedMaterial(), loadMaterials()]);
  } catch (error) {
    if (error.code === "STALE_REVISION") {
      error.message = "资料已被更新，请刷新当前版本后再编辑。";
    }
    showError(errorBox, error);
  } finally {
    setBusy(button, false);
  }
});

document.getElementById("edit-cancel").addEventListener("click", cancelEdit);

document.getElementById("clear-highlight").addEventListener("click", () => {
  highlightMaterialId = null;
  highlightSection.classList.add("hidden");
  loadMaterials();
});

document.getElementById("filters").addEventListener("submit", (event) => {
  event.preventDefault();
  state.q = document.getElementById("filter-q").value.trim();
  state.visibility = filterVisibility.value;
  state.page = 1;
  loadMaterials();
});

document.getElementById("filter-reset").addEventListener("click", () => {
  document.getElementById("filter-q").value = "";
  filterVisibility.value = user?.role === "teacher" ? "public" : "";
  state.q = "";
  state.visibility = "";
  state.page = 1;
  loadMaterials();
});

prevButton.addEventListener("click", () => {
  if (state.page > 1) {
    state.page -= 1;
    loadMaterials();
  }
});

nextButton.addEventListener("click", () => {
  state.page += 1;
  loadMaterials();
});

init();
