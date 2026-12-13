// --- UI Elements ---
const loginView = document.getElementById("login-view"),
  appView = document.getElementById("app-view"),
  loginForm = document.getElementById("login-form"),
  usernameInput = document.getElementById("username-input"),
  displayUsername = document.getElementById("display-username"),
  logoutBtn = document.getElementById("logout-btn"),
  chat = document.querySelector("#chat"),
  form = document.querySelector("#form"),
  input = document.querySelector("#question"),
  status = document.querySelector("#status"),
  preview = document.querySelector("#latex-preview"),
  sendBtn = document.querySelector("#send-btn"),
  convList = document.querySelector("#conv-list"),
  btnNewConv = document.querySelector("#new-conv-btn"),
  profileBox = document.getElementById("profile-box"),
  refreshProfileBtn = document.getElementById("refresh-profile-btn"),
  imageInput = document.getElementById("image-input"),
  uploadImgBtn = document.getElementById("upload-img-btn"),
  ocrStatus = document.getElementById("ocr-status"),
  ocrPanel = document.getElementById("ocr-panel"),
  ocrPreviewImg = document.getElementById("ocr-preview-img"),
  clearOcrBtn = document.getElementById("clear-ocr-btn");

// --- Global State ---
let currentUser = null; // {user_id, username}
let currentConvId = null;

// --- 思考模式：觀念講解先思考再回答（較完整但較慢）；記在瀏覽器，下次開啟沿用 ---
const THINK_KEY = "tutor-thinking";
const thinkToggle = document.getElementById("think-toggle");
try {
  thinkToggle.checked = localStorage.getItem(THINK_KEY) === "on";
} catch {
  // 無痕模式等情況讀不到 localStorage，預設關閉
}
thinkToggle.addEventListener("change", () => {
  try {
    localStorage.setItem(THINK_KEY, thinkToggle.checked ? "on" : "off");
  } catch {
    // 存不了也沒關係，只是下次不會記得
  }
});

// --- SymPy 模式：計算交給 SymPy 計算引擎（較快，但非計算部分錯誤較多）；記在瀏覽器，下次開啟沿用 ---
const SYMPY_KEY = "tutor-sympy";
const sympyToggle = document.getElementById("sympy-toggle");
try {
  sympyToggle.checked = localStorage.getItem(SYMPY_KEY) === "on";
} catch {
  // 讀不到 localStorage 時預設關閉（一般模式）
}
sympyToggle.addEventListener("change", () => {
  try {
    localStorage.setItem(SYMPY_KEY, sympyToggle.checked ? "on" : "off");
  } catch {
    // 存不了也沒關係，只是下次不會記得
  }
});

// --- API Helpers ---
async function fetchApi(path, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts),
    data = await res.json();
  if (!res.ok) throw new Error(data.error || "請求失敗");
  return data;
}

// --- Authentication Flow ---
loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const username = usernameInput.value.trim();
  if (!username) return;
  try {
    loginSuccess(await fetchApi("/api/login", "POST", { username }));
  } catch (err) {
    alert(err.message);
  }
});

logoutBtn.addEventListener("click", () => {
  localStorage.removeItem("calculus_user");
  currentUser = null;
  currentConvId = null;
  appView.style.display = "none";
  loginView.style.display = "flex";
  usernameInput.value = "";
  chat.textContent = "";
  profileBox.textContent = "尚未分析";
});

function loginSuccess(user) {
  currentUser = user;
  localStorage.setItem("calculus_user", JSON.stringify(user));
  displayUsername.textContent = `👤 ${user.username}`;
  loginView.style.display = "none";
  appView.style.display = "flex";
  loadConversations();
  loadProfile();
}

function checkSession() {
  const saved = localStorage.getItem("calculus_user");
  if (saved) {
    try {
      const user = JSON.parse(saved);
      if (user.user_id && user.username) loginSuccess(user);
    } catch (e) {
      localStorage.removeItem("calculus_user");
    }
  }
}

// --- Data Fetching & Rendering ---
async function loadConversations() {
  if (!currentUser) return;
  try {
    const convs = await fetchApi(
      `/api/conversations?user_id=${currentUser.user_id}`
    );
    convList.innerHTML = "";
    if (convs.length > 0) {
      if (!convs.find((c) => String(c.conversation_id) === String(currentConvId)))
        currentConvId = convs[0].conversation_id;
      convs.forEach((c) => {
        const li = document.createElement("li");
        li.textContent = c.title || "未命名對話";
        li.setAttribute("role", "option");
        li.dataset.id = c.conversation_id;
        if (String(c.conversation_id) === String(currentConvId)) {
          li.classList.add("active");
          li.setAttribute("aria-selected", "true");
        }
        li.addEventListener("click", () => switchConversation(c.conversation_id));
        convList.append(li);
      });
      sendBtn.disabled = false;
      await loadHistory();
    } else {
      currentConvId = null;
      sendBtn.disabled = true;
      chat.textContent = "尚無對話紀錄，請點擊「建立新對話」。";
    }
  } catch (err) {
    status.textContent = err.message;
  }
}

async function switchConversation(id) {
  if (currentConvId === id) return;
  currentConvId = id;
  document.querySelectorAll("#conv-list li").forEach((li) => {
    li.classList.toggle("active", li.dataset.id == id);
    li.setAttribute("aria-selected", String(li.dataset.id == id));
  });
  await loadHistory();
}

async function loadHistory() {
  if (!currentConvId) return;
  chat.textContent = "載入歷史紀錄中…";
  try {
    const rows = await fetchApi(`/api/history?conversation_id=${currentConvId}`);
    chat.textContent = "";
    if (rows.length === 0) chat.textContent = "這是一個全新的對話，請開始發問。";
    rows.forEach(add);
  } catch (err) {
    chat.textContent = "歷史紀錄載入失敗。";
  }
}

btnNewConv.addEventListener("click", async () => {
  if (!currentUser) return;
  try {
    const res = await fetchApi("/api/conversations", "POST", {
      user_id: currentUser.user_id,
      title: "新對話",
    });
    currentConvId = res.conversation_id;
    await loadConversations();
  } catch (err) {
    alert(err.message);
  }
});

// --- Learning Profile ---
function listHtml(title, items) {
  if (!Array.isArray(items) || !items.length) return "";
  return (
    '<div class="p-title">' +
    title +
    "</div><ul>" +
    items.map((i) => "<li>" + escapeHtml(String(i)) + "</li>").join("") +
    "</ul>"
  );
}

function renderProfile(p) {
  if (!p || !p.level) {
    profileBox.textContent = (p && p.message) || "尚未分析";
    return;
  }
  profileBox.innerHTML =
    '<span class="level-badge">' +
    escapeHtml(p.level) +
    "</span>" +
    '<div class="p-summary">' +
    escapeHtml(p.summary || "") +
    "</div>" +
    listHtml("掌握較好", p.strengths) +
    listHtml("需要加強", p.weaknesses) +
    listHtml("建議複習", p.recommendations) +
    '<div class="p-meta">依據 ' +
    p.analyzed_count +
    " 題提問分析（目前共 " +
    p.question_count +
    " 題）</div>";
}

async function loadProfile() {
  if (!currentUser) return;
  try {
    renderProfile(await fetchApi("/api/profile?user_id=" + currentUser.user_id));
  } catch (e) {}
}

refreshProfileBtn.addEventListener("click", async () => {
  if (!currentUser) return;
  refreshProfileBtn.disabled = true;
  refreshProfileBtn.textContent = "分析中…";
  try {
    renderProfile(
      await fetchApi("/api/profile/refresh", "POST", {
        user_id: currentUser.user_id,
      })
    );
  } catch (err) {
    profileBox.textContent = err.message;
  } finally {
    refreshProfileBtn.disabled = false;
    refreshProfileBtn.textContent = "重新分析";
  }
});

// --- Math Composer Logic ---
const templates = {
  // 基本運算
  "+": "+", "-": "-", ".": ".", "=": "=", "(": "(", ")": ")",
  "digit-0": "0", "digit-1": "1", "digit-2": "2", "digit-3": "3",
  "digit-4": "4", "digit-5": "5", "digit-6": "6", "digit-7": "7",
  "digit-8": "8", "digit-9": "9",
  plus: "+", minus: "-", decimal: ".", equals: "=",
  "left-paren": "(", "right-paren": ")",
  times: "\\times", divide: "\\div",
  lt: "<", gt: ">", le: "\\le", ge: "\\ge",
  power: "x^{\\placeholder{?}}",
  fraction: "\\frac{\\placeholder{?}}{\\placeholder{?}}",

  // 函數與對數
  function: "f(\\placeholder{?})",
  log: "\\log_{\\placeholder{?}}(\\placeholder{?})",
  ln: "\\ln(\\placeholder{?})",
  exp: "\\exp(\\placeholder{?})",
  sqrt: "\\sqrt{\\placeholder{?}}",
  square: "^{2}",
  abs: "\\left|\\placeholder{?}\\right|",

  // 三角函數（六大三角 + 六大反三角 + π）
  sin: "\\sin(\\placeholder{?})",
  cos: "\\cos(\\placeholder{?})",
  tan: "\\tan(\\placeholder{?})",
  cot: "\\cot(\\placeholder{?})",
  sec: "\\sec(\\placeholder{?})",
  csc: "\\csc(\\placeholder{?})",
  arcsin: "\\arcsin(\\placeholder{?})",
  arccos: "\\arccos(\\placeholder{?})",
  arctan: "\\arctan(\\placeholder{?})",
  arccot: "\\operatorname{arccot}(\\placeholder{?})",
  arcsec: "\\operatorname{arcsec}(\\placeholder{?})",
  arccsc: "\\operatorname{arccsc}(\\placeholder{?})",
  pi: "\\pi",

  // 微積分與極限（4×4）
  // 第一欄：極限與無窮
  limit: "\\lim_{\\placeholder{?}\\to\\placeholder{?}} \\placeholder{?}",
  "limit-right": "\\lim_{\\placeholder{?}\\to\\placeholder{?}^{+}} \\placeholder{?}",
  "limit-left": "\\lim_{\\placeholder{?}\\to\\placeholder{?}^{-}} \\placeholder{?}",
  infinity: "\\infty",

  // 第二欄：微分與偏導
  derivative: "\\frac{d}{dx} \\placeholder{?}",
  "derivative-var": "\\frac{d}{d\\placeholder{?}} \\placeholder{?}",
  "higher-derivative": "\\frac{d^{\\placeholder{?}}}{dx^{\\placeholder{?}}} \\placeholder{?}",
  "partial-derivative": "\\frac{\\partial}{\\partial x} \\placeholder{?}",

  // 第三欄：積分與級數
  "indefinite-integral": "\\int \\placeholder{?} \\, dx",
  "indefinite-integral-var": "\\int \\placeholder{?} \\, d\\placeholder{?}",
  integral: "\\int_{\\placeholder{?}}^{\\placeholder{?}} \\placeholder{?} \\, d\\placeholder{?}",
  sum: "\\sum_{\\placeholder{?}=\\placeholder{?}}^{\\placeholder{?}} \\placeholder{?}",

  // 第四欄：隱函數與常用符號
  "leibniz-derivative": "\\frac{dy}{dx}",
  "lagrange-derivative": "y'",
  differential: "dx",
  "sequence-term": "a_{n}",
};

function latexValue() {
  return input.getValue("latex").trim();
}

function updatePreview() {
  const value = latexValue();
  preview.textContent = value ? "LaTeX：" + value : "";
}

function insertLatex(latex) {
  input.focus();
  input.executeCommand("insert", latex, { selectionMode: "placeholder" });
  updatePreview();
}

function configureMathInput() {
  document.querySelectorAll(".math-key").forEach((button) => {
    button.disabled = false;
    button.addEventListener("click", () =>
      insertLatex(templates[button.dataset.template] || "")
    );
  });
  input.addEventListener("input", updatePreview);
  updatePreview();
}

document.querySelectorAll(".math-key").forEach((button) => (button.disabled = true));

document.querySelectorAll(".math-tab").forEach((tab) =>
  tab.addEventListener("click", () => {
    const name = tab.dataset.tab;
    document
      .querySelectorAll(".math-tab")
      .forEach((item) => item.setAttribute("aria-selected", String(item === tab)));
    document.querySelectorAll(".key-panel").forEach((panel) => {
      const active = panel.dataset.panel === name;
      panel.classList.toggle("is-active", active);
      panel.hidden = !active;
    });
  })
);

customElements.whenDefined("math-field").then(configureMathInput);

// --- Markdown & HTML Utilities ---
function escapeHtml(text) {
  const box = document.createElement("span");
  box.textContent = text;
  return box.innerHTML;
}

function renderInline(text) {
  const codes = [];
  const maths = [];
  let html = escapeHtml(text).replace(
    /`([^`]+)`/g,
    (_, code) => `\u0000${codes.push(code) - 1}\u0000`
  );
  // 數學式先收起來：裡面的 _ 和 * 是 LaTeX 的下標與乘號，不能被當成 Markdown 的斜體
  html = html.replace(
    /\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]|\$\$[\s\S]*?\$\$|\$[^$\n]+?\$/g,
    (math) => `\u0001${maths.push(math) - 1}\u0001`
  );
  html = html.replace(
    /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
  );
  html = html
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/__([^_]+)__/g, "<strong>$1</strong>");
  html = html
    .replace(/(?<!\*)\*([^*]+)\*(?!\*)/g, "<em>$1</em>")
    .replace(/(?<!_)_([^_]+)_(?!_)/g, "<em>$1</em>");
  html = html.replace(
    /\u0000(\d+)\u0000/g,
    (_, index) => `<code>${codes[index]}</code>`
  );
  html = html.replace(/\u0001(\d+)\u0001/g, (_, index) => maths[index]);
  // 計算引擎的步驟說明：⟪why⟫…⟪/why⟫ → 「為什麼？」按鈕，按了才展開（文字在前面已經跳脫過）
  return html.replace(
    /⟪why⟫([\s\S]*?)⟪\/why⟫/g,
    (_, text) =>
      `<button type="button" class="why-btn" aria-expanded="false">為什麼？</button>` +
      `<span class="why-text" hidden>${text}</span>`
  );
}

function toggleWhy(button) {
  const text = button.nextElementSibling;
  const open = button.getAttribute("aria-expanded") === "true";
  button.setAttribute("aria-expanded", String(!open));
  button.textContent = open ? "為什麼？" : "收起說明";
  text.hidden = open;
  if (!open && window.MathJax) MathJax.typesetPromise([text]);
}

function renderMarkdown(markdown) {
  const lines = String(markdown || "")
    .replace(/\r\n?/g, "\n")
    .split("\n");
  let html = "",
    list = null,
    code = null,
    math = null;
  const closeList = () => {
    if (list) {
      html += `</${list}>`;
      list = null;
    }
  };
  for (const line of lines) {
    if (line.trim() === "$$") {
      closeList();
      if (math === null) math = [];
      else {
        html += `<p>$$${escapeHtml(math.join("\n"))}$$</p>`;
        math = null;
      }
      continue;
    }
    if (math !== null) { math.push(line); continue; }
    if (line.startsWith("```")) {
      closeList();
      if (code === null) code = [];
      else {
        html += `<pre><code>${escapeHtml(code.join("\n"))}</code></pre>`;
        code = null;
      }
      continue;
    }
    if (code !== null) { code.push(line); continue; }
    if (!line.trim()) { closeList(); continue; }
    // 清單項目下方縮排的行（例如解題步驟的「理由：」）接在同一項裡，不中斷清單
    const continuation = list && /^\s{2,}\S/.test(line);
    if (continuation && !/^\s*([-*+]|\d+[.)])\s/.test(line)) {
      html = html.slice(0, -"</li>".length) + `<br>${renderInline(line.trim())}</li>`;
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.+)$/);
    const unordered = line.match(/^[-*+]\s+(.+)$/);
    const ordered = line.match(/^(\d+)[.)]\s+(.+)$/);
    if (heading) {
      closeList();
      const level = heading[1].length;
      html += `<h${level}>${renderInline(heading[2])}</h${level}>`;
      continue;
    }
    if (/^[-*_]{3,}\s*$/.test(line)) { closeList(); html += "<hr>"; continue; }
    if (line.startsWith("> ")) {
      closeList();
      html += `<blockquote>${renderInline(line.slice(2))}</blockquote>`;
      continue;
    }
    if (unordered || ordered) {
      const tag = unordered ? "ul" : "ol";
      if (list !== tag) { closeList(); list = tag; html += `<${tag}>`; }
      // 有序清單保留原本的編號：清單被其他內容打斷後，編號才不會又從 1 開始
      html += ordered
        ? `<li value="${ordered[1]}">${renderInline(ordered[2])}</li>`
        : `<li>${renderInline(unordered[1])}</li>`;
      continue;
    }
    closeList();
    html += `<p>${renderInline(line)}</p>`;
  }
  closeList();
  if (code !== null) html += `<pre><code>${escapeHtml(code.join("\n"))}</code></pre>`;
  if (math !== null) html += `<p>$$${escapeHtml(math.join("\n"))}$$</p>`;
  return html;
}

// --- Sources & Passages ---
function renderSources(sources, recordId) {
  if (!Array.isArray(sources) || !sources.length) return "";
  const items = sources
    .map((s) => {
      const text = `［${escapeHtml(String(s.number))}］${escapeHtml(s.label || "")}`;
      if (!recordId) return `<li>${text}</li>`;
      return (
        `<li><button type="button" class="source-link" aria-expanded="false"` +
        ` data-record="${escapeHtml(String(recordId))}"` +
        ` data-number="${escapeHtml(String(s.number))}"` +
        ` title="顯示檢索到的教材原文">${text}</button>` +
        `<div class="passages" hidden></div></li>`
      );
    })
    .join("");
  return (
    `<div class="sources"><strong>資料來源</strong>` +
    (recordId ? `<span class="hint">（點章節可看檢索原文）</span>` : "") +
    `<ol>${items}</ol></div>`
  );
}

async function togglePassages(button) {
  const panel = button.nextElementSibling;
  const open = button.getAttribute("aria-expanded") === "true";
  button.setAttribute("aria-expanded", String(!open));
  panel.hidden = open;
  if (open || panel.dataset.loaded) return;
  panel.textContent = "載入中…";
  try {
    const r = await fetch(
      `/api/passages?record=${encodeURIComponent(button.dataset.record)}&number=${encodeURIComponent(button.dataset.number)}`
    );
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || "載入失敗");
    panel.innerHTML = data.passages.length
      ? data.passages
          .map(
            (p) =>
              `<div class="passage"><div class="passage-label">${escapeHtml(p.label || "")}</div>${renderMarkdown(p.text)}</div>`
          )
          .join("")
      : '<p class="passage-empty">這則回答沒有保存檢索原文（較早的紀錄）。</p>';
    panel.dataset.loaded = "1";
    if (window.MathJax) MathJax.typesetPromise([panel]);
  } catch (err) {
    panel.textContent = "無法載入原文：" + err.message;
  }
}

chat.addEventListener("click", (e) => {
  const b = e.target.closest(".source-link");
  if (b) togglePassages(b);
  const why = e.target.closest(".why-btn");
  if (why) toggleWhy(why);
});

// --- Add Chat Record ---
function add(record) {
  if (
    chat.textContent === "這是一個全新的對話，請開始發問。" ||
    chat.textContent === "載入歷史紀錄中…"
  )
    chat.textContent = "";
  const q = document.createElement("div");
  q.className = "user";
  q.textContent = "你：" + record.question;
  const a = document.createElement("div");
  const source = record.answer_source || record.source;
  const isDemo = source === "demo";
  const label = isDemo ? "示範回覆" : source === "engine" ? "計算引擎回覆" : source === "steps" ? "解題步驟回覆" : "Ollama 回覆";
  a.className = "assistant " + (isDemo ? "demo" : source === "engine" ? "engine" : "");
  a.innerHTML =
    "<strong>" +
    label +
    "</strong>" +
    renderMarkdown(record.answer) +
    renderSources(record.sources, record.record_id);
  chat.append(q, a);
  chat.scrollTop = chat.scrollHeight;
  if (window.MathJax) MathJax.typesetPromise([a]);
}
// --- Image OCR Flow ---
function escapeTextMode(text) {
  return text
    .replace(/\r\n?/g, " ")
    .replace(/\n/g, " ")
    .replace(/\\\$/g, "$")
    .replace(/\\/g, "\\textbackslash{}")
    .replace(/([{}#$%&_])/g, "\\$1")
    .replace(/\^/g, "\\^{}")
    .replace(/~/g, "\\~{}");
}

function ocrTextToMathLive(text) {
  const parts = [];
  const pushText = (raw) => {
    if (!raw) return;
    if (!raw.trim()) {
      parts.push(" ");
      return;
    }
    parts.push(`\\text{${escapeTextMode(raw)}}`);
  };

  let i = 0;
  let textStart = 0;
  while (i < text.length) {
    if (text[i] === "\\" && i + 1 < text.length) {
      const next = text[i + 1];
      if (next === "(" || next === "[") {
        const close = next === "(" ? "\\)" : "\\]";
        const end = text.indexOf(close, i + 2);
        if (end !== -1) {
          pushText(text.slice(textStart, i));
          const inner = text.slice(i + 2, end).trim();
          if (inner) parts.push(inner);
          i = end + 2;
          textStart = i;
          continue;
        }
      }
      i += 2;
      continue;
    }
    if (text[i] === "$") {
      const isDouble = text[i + 1] === "$";
      const openLen = isDouble ? 2 : 1;
      let end = i + openLen;
      let found = -1;
      while (end < text.length) {
        if (text[end] === "\\" && end + 1 < text.length) {
          end += 2;
          continue;
        }
        if (isDouble ? text[end] === "$" && text[end + 1] === "$" : text[end] === "$") {
          found = end;
          break;
        }
        if (!isDouble && text[end] === "\n") break;
        end++;
      }
      if (found !== -1) {
        pushText(text.slice(textStart, i));
        const inner = text.slice(i + openLen, found).trim();
        if (inner) parts.push(inner);
        i = found + openLen;
        textStart = i;
        continue;
      }
    }
    i++;
  }
  pushText(text.slice(textStart));
  return parts.join("").trim();
}

function resetOcrPanel() {
  ocrPanel.hidden = true;
  ocrPreviewImg.src = "";
  ocrStatus.textContent = "";
  imageInput.value = "";
}
async function processImageFile(file) {
  if (!file || !file.type.startsWith("image/")) return;
  const reader = new FileReader();
  reader.onload = async (e) => {
    const base64Data = e.target.result;
    ocrPreviewImg.src = base64Data;
    ocrPanel.hidden = false;
    ocrStatus.textContent = "正在辨識圖片中的公式…（首次載入視覺模型約需 10～20 秒）";
    uploadImgBtn.disabled = true;

    try {
      const data = await fetchApi("/api/ocr", "POST", { image: base64Data });
      const value = data.latex || (data.text ? ocrTextToMathLive(data.text) : "");
      if (value) {
        // 統一轉成 MathLive 格式後填入下方可視化公式輸入框
        input.setValue(value);
        updatePreview();
        input.focus();
      }
      ocrStatus.textContent = "辨識完成，請確認下方公式無誤後按「送出問題」。";
    } catch (err) {
      ocrStatus.textContent = "辨識失敗：" + err.message;
    } finally {
      uploadImgBtn.disabled = false;
    }
  };
  reader.readAsDataURL(file);
}

uploadImgBtn.addEventListener("click", () => imageInput.click());
imageInput.addEventListener("change", (e) => {
  if (e.target.files && e.target.files[0]) processImageFile(e.target.files[0]);
});
clearOcrBtn.addEventListener("click", resetOcrPanel);

// 支援截圖後直接在頁面按 Ctrl+V 貼上
window.addEventListener("paste", (e) => {
  if (!currentConvId || !e.clipboardData) return;
  const item = Array.from(e.clipboardData.items).find((i) => i.type.startsWith("image/"));
  if (item) {
    e.preventDefault();
    processImageFile(item.getAsFile());
  }
});
// --- Submit Form ---
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!currentConvId) return alert("請先選擇或建立對話");
  const question = latexValue();
  if (!question) {
    status.textContent = "問題不可空白";
    input.focus();
    return;
  }
  input.readOnly = true;
  sendBtn.disabled = true;
  status.textContent = sympyToggle.checked
    ? "正在解題…（SymPy 模式，約需 15–30 秒）"
    : thinkToggle.checked
      ? "正在解題…（思考模式，約需 1 分鐘）"
      : "正在解題…（計算題約需 30–50 秒）";
  try {
    const data = await fetchApi("/api/chat", "POST", {
      question,
      conversation_id: currentConvId,
      think: thinkToggle.checked,
      mode: sympyToggle.checked ? "engine" : undefined,
    });
    add(data);
    input.setValue("");
    updatePreview();
    resetOcrPanel();
    status.textContent = data.notice || (
      data.source === "engine" ? "SymPy 模式解題完成。" : data.source === "steps" ? "解題完成。" : "已收到 Ollama 回覆。");
    loadProfile();
    setTimeout(loadProfile, 20000);
    // 若這是新對話的第一個問題，重新載入左側選單以更新標題
    const activeLi = document.querySelector("#conv-list li.active");
    if (activeLi && activeLi.textContent === "新對話") {
      await loadConversations();
    }
  } catch (error) {
    status.textContent = error.message;
  } finally {
    input.readOnly = false;
    sendBtn.disabled = false;
    input.focus();
  }
});

// Boot up
window.addEventListener("DOMContentLoaded", checkSession);
