/**
 * Protein-Peptide Docking Platform — Frontend Application
 * 
 * Features:
 * - User authentication (JWT)
 * - Job submission
 * - Job history tracking
 * - Admin panel
 */

// ── LocalStorage Helpers ──────────────────────────────
const LS = {
  get: (k, def = "") => localStorage.getItem(k) || def,
  set: (k, v) => localStorage.setItem(k, v),
  del: (k) => localStorage.removeItem(k),
};

// ── API Configuration ─────────────────────────────────
const DEFAULT_API_BASE = "http://localhost:5000";

function apiBase() {
  const stored = LS.get("kif2c_api_base", DEFAULT_API_BASE);
  return stored.replace(/\/$/, "");
}

function setApiBase(url) {
  LS.set("kif2c_api_base", url);
}

function token() {
  return LS.get("kif2c_token");
}

function username() {
  return LS.get("kif2c_username");
}

function userRole() {
  return LS.get("kif2c_role", "user");
}

// ── API Helper ────────────────────────────────────────
async function api(path, opts = {}) {
  const base = apiBase();
  const headers = {
    "Content-Type": "application/json",
    ...opts.headers,
  };

  if (token()) {
    headers["Authorization"] = `Bearer ${token()}`;
  }

  try {
    const res = await fetch(base + path, {
      ...opts,
      headers,
    });

    if (res.status === 401) {
      doLogout();
      throw new Error("會話已過期，請重新登入");
    }

    const data = await res.json().catch(() => ({}));

    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }

    return data;
  } catch (e) {
    console.error(`API Error: ${path}`, e);
    throw e;
  }
}

// ── DOM Helpers ───────────────────────────────────────
const $ = (id) => document.getElementById(id);
const $q = (sel) => document.querySelector(sel);
const $qa = (sel) => document.querySelectorAll(sel);

function show(el) {
  if (el) el.hidden = false;
}

function hide(el) {
  if (el) el.hidden = true;
}

function setText(el, text) {
  if (el) el.textContent = text;
}

function setHtml(el, html) {
  if (el) el.innerHTML = html;
}

// ── Authentication ───────────────────────────────────
function switchAuthView(view) {
  if (view === "login") {
    hide($("registerView"));
    show($("loginView"));
  } else {
    hide($("loginView"));
    show($("registerView"));
  }
}

$("toRegister")?.addEventListener("click", (e) => {
  e.preventDefault();
  switchAuthView("register");
});

$("toLogin")?.addEventListener("click", (e) => {
  e.preventDefault();
  switchAuthView("login");
});

// API Base input
$("apiBase")?.addEventListener("change", () => {
  const url = $("apiBase").value.trim();
  if (url) {
    setApiBase(url);
    alert("✅ API Base updated");
  }
});

// API Base default display
setText($("defaultApiBase"), DEFAULT_API_BASE);
$("apiBase").value = LS.get("kif2c_api_base", DEFAULT_API_BASE);

// Login
$("loginBtn")?.addEventListener("click", async () => {
  const user = $("loginUser").value.trim();
  const pass = $("loginPass").value;

  if (!user || !pass) {
    setText($("loginError"), "請輸入帳號和密碼");
    return;
  }

  $("loginBtn").disabled = true;
  $("loginBtn").textContent = "登入中…";

  try {
    const data = await api("/api/login", {
      method: "POST",
      body: JSON.stringify({ username: user, password: pass }),
    });

    LS.set("kif2c_token", data.token);
    LS.set("kif2c_username", data.username);
    LS.set("kif2c_role", data.role || "user");

    enterApp();
  } catch (e) {
    setText($("loginError"), e.message);
  } finally {
    $("loginBtn").disabled = false;
    $("loginBtn").textContent = "登入";
  }
});

// Register
$("regBtn")?.addEventListener("click", async () => {
  const user = $("regUser").value.trim();
  const email = $("regEmail").value.trim();
  const pass = $("regPass").value;

  if (!user || !email || !pass) {
    setText($("regError"), "請填寫所有欄位");
    return;
  }

  try {
    const data = await api("/api/register", {
      method: "POST",
      body: JSON.stringify({ username: user, email, password: pass }),
    });

    $("regError").style.color = "var(--success)";
    setText($("regError"), data.message || "✅ 已送出，待管理員核准");
    setTimeout(() => switchAuthView("login"), 2000);
  } catch (e) {
    $("regError").style.color = "var(--error)";
    setText($("regError"), e.message);
  }
});

function doLogout() {
  LS.del("kif2c_token");
  LS.del("kif2c_username");
  LS.del("kif2c_role");
  hide($("app"));
  show($("loginOverlay"));
  $("loginPass").value = "";
  $("loginUser").value = "";
  switchAuthView("login");
}

// ── Main App ──────────────────────────────────────────
function enterApp() {
  hide($("loginOverlay"));
  show($("app"));

  const user = username();
  const role = userRole();
  const isAdmin = role === "admin";

  // Set user badge
  setHtml(
    $("userBadge"),
    `👤 ${user}${isAdmin ? " <b>[管理員]</b>" : ""} · <a href="#" id="logoutLink">登出</a>`
  );

  $("logoutLink").addEventListener("click", (e) => {
    e.preventDefault();
    doLogout();
  });

  // Show admin tab if admin
  if (isAdmin) {
    show($("adminTab"));
    loadAdminPanel();
  } else {
    hide($("adminTab"));
  }

  // Setup tab switching
  setupTabs();

  // Load jobs
  refreshJobs();
}

// ── Tabs ───────────────────────────────────────────
function setupTabs() {
  $qa(".tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tabName = btn.dataset.tab;
      
      // Remove active from all
      $qa(".tab").forEach((b) => b.classList.remove("active"));
      $qa(".tab-content").forEach((c) => c.classList.remove("active"));

      // Add active to clicked
      btn.classList.add("active");
      const content = $(`${tabName}Tab`);
      if (content) {
        content.classList.add("active");
      }

      if (tabName === "jobs") {
        refreshJobs();
      }
    });
  });

  // Set first tab active
  $(".tab")?.classList.add("active");
  $(".tab-content")?.classList.add("active");
}

// ── Job Submission ────────────────────────────────────

// Mode switching
$qa("[data-mode]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const mode = btn.dataset.mode;
    const prefix = mode.split("-")[0]; // "receptor" or "peptide"

    // Hide all inputs for this prefix
    $qa(`[id^="${prefix}"]`).forEach((el) => {
      if (el.id.match(/-input$/)) hide(el);
    });

    // Show selected input
    const inputId = `${mode}-input`;
    show($(inputId));

    // Update button states
    $qa(`[data-mode^="${prefix}-"]`).forEach((b) => {
      b.classList.remove("active");
    });
    btn.classList.add("active");
  });
});

// Submit job
$("submitBtn")?.addEventListener("click", async () => {
  try {
    // Collect form data
    const jobSpec = buildJobSpec();

    $("submitBtn").disabled = true;
    $("submitBtn").textContent = "提交中…";

    const data = await api("/api/jobs", {
      method: "POST",
      body: JSON.stringify(jobSpec),
    });

    setHtml(
      $("submitInfo"),
      `✅ 任務已提交！Job ID: <code>${data.job_id}</code><br>
       <small>請到「任務歷史」查看進度</small>`
    );

    // Clear form
    $("submitInfo").className = "info success";
    setTimeout(() => {
      $("submitInfo").className = "info";
      setHtml($("submitInfo"), "");
    }, 5000);

    // Refresh jobs list
    setTimeout(() => refreshJobs(), 1000);
  } catch (e) {
    setHtml($("submitInfo"), `❌ ${e.message}`);
    $("submitInfo").className = "info error";
  } finally {
    $("submitBtn").disabled = false;
    $("submitBtn").textContent = "🚀 提交任務";
  }
});

function buildJobSpec() {
  // Determine receptor mode
  let receptorData;
  if (!$("receptor-pdb-input").hidden) {
    const pdbContent = $("receptorPdb").value.trim();
    const file = $("receptorFile").files?.[0];
    
    if (!pdbContent && !file) {
      throw new Error("請上傳或貼上 Receptor PDB");
    }
    
    receptorData = {
      source: "pdb",
      path: file?.name || "receptor.pdb",
    };
  } else {
    const seq = $("receptorSeq").value.trim();
    if (!seq) throw new Error("請輸入 Receptor 序列");
    receptorData = {
      source: "sequence",
      sequence: seq,
    };
  }

  // Determine peptide mode
  let peptideData;
  if (!$("peptide-seq-input").hidden) {
    const seq = $("peptideSeq").value.trim();
    if (!seq) throw new Error("請輸入 Peptide 序列");
    peptideData = {
      source: "sequence",
      sequence: seq,
    };
  } else if (!$("peptide-pdb-input").hidden) {
    const pdbContent = $("peptidePdb").value.trim();
    if (!pdbContent) throw new Error("請貼上 Peptide PDB");
    peptideData = {
      source: "pdb",
      path: "peptide.pdb",
    };
  } else {
    throw new Error("請選擇 Peptide 輸入模式");
  }

  // Build spec
  const spec = {
    receptor: {
      ...receptorData,
      chain: $("receptorChain").value || "A",
    },
    peptide: {
      ...peptideData,
      chain: $("peptideChain").value || "B",
    },
    docking: {
      swarms: parseInt($("swarms").value) || 10,
      glowworms: parseInt($("glowworms").value) || 5,
      steps: parseInt($("steps").value) || 100,
    },
    output: {
      top_complexes: parseInt($("topComplexes").value) || 9,
    },
  };

  // Add optional constraint
  const constraint = $("bindingSite").value.trim();
  if (constraint) {
    spec.binding_site_residues = [constraint];
  }

  return spec;
}

// ── Jobs List ─────────────────────────────────────────
async function refreshJobs() {
  try {
    const data = await api("/api/jobs");
    const jobs = data.jobs || [];

    if (jobs.length === 0) {
      setHtml($("jobsList"), "<p class='muted'>暫無任務</p>");
      return;
    }

    const html = jobs
      .map((job) => {
        const created = new Date(job.created_at).toLocaleString("zh-TW");
        const status = job.status || "pending";
        const statusLabel = {
          pending: "⏳ 等待中",
          running: "⚙️ 執行中",
          completed: "✅ 完成",
          failed: "❌ 失敗",
        }[status] || status;

        return `
          <div class="job-item ${status}">
            <div class="job-info">
              <div>
                <strong>${statusLabel}</strong>
                <div class="job-id">Job ID: ${job.job_id}</div>
                <div class="job-time">${created}</div>
              </div>
            </div>
            <div class="job-actions">
              <button class="secondary" onclick="showJobDetails('${job.job_id}')">
                詳情
              </button>
              ${status === "completed" ? `
                <button class="secondary" onclick="downloadResults('${job.job_id}')">
                  下載
                </button>
              ` : ""}
            </div>
          </div>
        `;
      })
      .join("");

    setHtml($("jobsList"), html);
  } catch (e) {
    setHtml($("jobsList"), `<p class='error'>❌ ${e.message}</p>`);
  }
}

function showJobDetails(jobId) {
  alert(`Job ID: ${jobId}\n(詳情頁面開發中)`);
}

function downloadResults(jobId) {
  alert(`下載 Job ${jobId} 結果\n(下載功能開發中)`);
}

// ── Admin Panel ───────────────────────────────────────
async function loadAdminPanel() {
  try {
    const data = await api("/api/admin/users");
    const users = data.users || [];

    const html = `
      <div class="admin-section">
        <h3>用戶管理 (${users.length})</h3>
        <table class="users-table">
          <thead>
            <tr>
              <th>帳號</th>
              <th>Email</th>
              <th>角色</th>
              <th>狀態</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            ${users
              .map((u) => {
                const statusBadge = u.approved
                  ? `<span class="badge approved">已核准</span>`
                  : `<span class="badge pending">待核准</span>`;
                const roleBadge = `<span class="badge ${u.role}">${u.role === "admin" ? "管理員" : "使用者"}</span>`;

                return `
                  <tr>
                    <td>${u.username}</td>
                    <td>${u.email}</td>
                    <td>${roleBadge}</td>
                    <td>${statusBadge}</td>
                    <td>
                      ${!u.approved ? `
                        <button class="secondary" style="font-size: 10px; padding: 2px 8px;" 
                                onclick="approveUser('${u.username}')">
                          核准
                        </button>
                      ` : ""}
                    </td>
                  </tr>
                `;
              })
              .join("")}
          </tbody>
        </table>
      </div>
    `;

    setHtml($("adminPanel"), html);
  } catch (e) {
    setHtml($("adminPanel"), `<p class='error'>❌ ${e.message}</p>`);
  }
}

async function approveUser(username) {
  if (!confirm(`確認核准用戶 ${username}？`)) return;

  try {
    await api(`/api/admin/users/${username}/approve`, { method: "POST" });
    alert(`✅ 已核准 ${username}`);
    loadAdminPanel();
  } catch (e) {
    alert(`❌ ${e.message}`);
  }
}

// ── Initialization ────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
  if (token()) {
    enterApp();
  } else {
    show($("loginOverlay"));
    hide($("app"));
  }
});
