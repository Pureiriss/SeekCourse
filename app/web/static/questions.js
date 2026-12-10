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
const match = window.location.pathname.match(/^\/courses\/(\d+)\/questions$/);
if (!match) {
  window.location.replace("/courses");
}
const courseId = match ? match[1] : null;

const state = { page: 1, pageSize: 8, total: 0 };
let activeController = null;

const errorBox = document.getElementById("error");
const roleNotice = document.getElementById("role-notice");
const qaWorkspace = document.getElementById("qa-workspace");
const pageTitle = document.getElementById("page-title");
const pageSubtitle = document.getElementById("page-subtitle");
const backCourse = document.getElementById("back-course");
const goMaterials = document.getElementById("go-materials");
const answerCard = document.getElementById("answer-card");
const answerQuestion = document.getElementById("answer-question");
const answerBadges = document.getElementById("answer-badges");
const answerBody = document.getElementById("answer-body");
const answerMeta = document.getElementById("answer-meta");
const citationsWrap = document.getElementById("citations-wrap");
const citationsList = document.getElementById("citations-list");
const historyList = document.getElementById("history-list");
const pageInfo = document.getElementById("page-info");
const prevButton = document.getElementById("prev-page");
const nextButton = document.getElementById("next-page");

if (courseId) {
  backCourse.href = `/courses/${courseId}`;
  goMaterials.href = `/courses/${courseId}/materials`;
}

function resetAnswerView() {
  answerCard.classList.add("hidden");
  answerQuestion.textContent = "";
  answerBadges.replaceChildren();
  answerBody.textContent = "";
  answerMeta.textContent = "";
  citationsList.replaceChildren();
  citationsWrap.classList.add("hidden");
}

function renderQA(qa) {
  answerCard.classList.remove("hidden");
  answerQuestion.textContent = `问题：${qa.question}`;
  const isAnswered = qa.status === "answered";
  answerBadges.replaceChildren(
    badge(isAnswered ? "已回答" : "暂无资料", isAnswered ? "green" : "amber"),
  );
  if (qa.model) {
    answerBadges.append(badge(qa.model, "slate"));
  }
  answerBody.textContent = qa.answer;
  answerMeta.textContent = `记录 ID ${qa.id} · ${formatTime(qa.created_at)}`;

  citationsList.replaceChildren();
  if (qa.citations?.length) {
    citationsWrap.classList.remove("hidden");
    for (const cit of qa.citations) {
      const kind = cit.visibility === "public" ? "公共资料" : "个人笔记";
      const pageLabel = cit.page_number ? `第 ${cit.page_number} 页` : "全文";
      const link = el("a", {
        href: `/courses/${courseId}/materials?material_id=${cit.material_id}`,
        className: "nav-link",
        text: `[${cit.n}] ${cit.title}（${kind}，${pageLabel}）`,
      });
      citationsList.append(
        el(
          "li",
          { className: "rounded-lg bg-slate-50 p-3 flex items-center justify-between gap-2" },
          link,
          badge(`分块 ${cit.chunk_id}`, "slate"),
        ),
      );
    }
  } else {
    citationsWrap.classList.add("hidden");
  }
}

function syncPagination(total) {
  const totalPages = Math.max(1, Math.ceil(total / state.pageSize));
  pageInfo.textContent = `第 ${state.page} / ${totalPages} 页，共 ${total} 条记录`;
  prevButton.disabled = state.page <= 1;
  nextButton.disabled = state.page >= totalPages;
}

async function openQuestionDetail(qaId) {
  clearError(errorBox);
  if (activeController) activeController.abort();
  activeController = new AbortController();
  try {
    const { data } = await apiFetch(`/api/v1/courses/${courseId}/questions/${qaId}`, {
      signal: activeController.signal,
    });
    renderQA(data);
  } catch (error) {
    if (error.name === "AbortError") return;
    if (error.code === "QA_CONTEXT_CHANGED") {
      resetAnswerView();
      error.message = "该回答引用的资料已更新或删除，历史详情已撤回。";
    }
    showError(errorBox, error);
  }
}

function renderHistory(items, total) {
  historyList.replaceChildren();
  if (!items.length) {
    historyList.append(
      el("div", { className: "rounded-lg bg-slate-50 p-3 text-sm text-slate-500" }, "暂无提问记录。"),
    );
  } else {
    for (const item of items) {
      const btn = el(
        "button",
        {
          type: "button",
          className: "w-full rounded-lg border border-slate-200 bg-slate-50 p-3 text-left hover:bg-slate-100",
          onclick: () => openQuestionDetail(item.id),
        },
        el(
          "div",
          { className: "flex items-center justify-between gap-2" },
          el("span", { className: "font-semibold text-slate-900 text-sm", text: item.question }),
          badge(item.status === "answered" ? "已回答" : "无资料", item.status === "answered" ? "green" : "amber"),
        ),
        el("p", {
          className: "muted mt-1",
          text: `#${item.id} · ${formatTime(item.created_at)}`,
        }),
      );
      historyList.append(btn);
    }
  }
  syncPagination(total);
}

async function loadHistory() {
  clearError(errorBox);
  prevButton.disabled = true;
  nextButton.disabled = true;
  const params = new URLSearchParams({
    page: String(state.page),
    page_size: String(state.pageSize),
  });
  try {
    const { data } = await apiFetch(`/api/v1/courses/${courseId}/questions?${params.toString()}`);
    state.total = data.total;
    renderHistory(data.items, data.total);
  } catch (error) {
    historyList.replaceChildren();
    syncPagination(state.total);
    showError(errorBox, error);
  }
}

async function init() {
  if (!courseId) return;
  resetAnswerView();
  if (user?.role !== "student") {
    roleNotice.classList.remove("hidden");
    return;
  }
  try {
    const { data: course } = await apiFetch(`/api/v1/courses/${courseId}`);
    pageTitle.textContent = `${course.title} · 课程问答`;
    pageSubtitle.textContent = `授课教师：${course.teacher.display_name}`;

    if (!course.is_enrolled) {
      showError(errorBox, new Error("尚未选择该课程，请先选课后再使用课程问答。"));
      return;
    }

    qaWorkspace.classList.remove("hidden");
    await loadHistory();
  } catch (error) {
    showError(errorBox, error);
  }
}

document.getElementById("ask-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError(errorBox);
  const input = document.getElementById("question-input");
  const button = document.getElementById("ask-submit");
  setBusy(button, true, "检索与生成中…");
  try {
    const { data } = await apiFetch(`/api/v1/courses/${courseId}/questions`, {
      method: "POST",
      body: JSON.stringify({ question: input.value }),
    });
    input.value = "";
    renderQA(data);
    state.page = 1;
    await loadHistory();
  } catch (error) {
    if (error.code === "QA_CONTEXT_CHANGED") {
      error.message = "生成期间课程选课状态或参考资料已变化，回答已丢弃，请重新提问。";
    }
    showError(errorBox, error);
  } finally {
    setBusy(button, false);
  }
});

document.getElementById("refresh-history").addEventListener("click", loadHistory);

prevButton.addEventListener("click", () => {
  if (state.page > 1) {
    state.page -= 1;
    loadHistory();
  }
});

nextButton.addEventListener("click", () => {
  state.page += 1;
  loadHistory();
});

window.addEventListener("beforeunload", () => {
  if (activeController) activeController.abort();
  resetAnswerView();
});

init();
