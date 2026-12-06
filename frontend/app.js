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
// Permanent public endpoint: cloudflared named tunnel -> local server :5000.
// The backend URL is now fixed, so there is no in-page API Base setting; the
// endpoint is hardcoded here. Clear any stale override a browser may still hold
// from the earlier ephemeral-tunnel era (otherwise it would point at a dead URL
// with no UI left to fix it).
const DEFAULT_API_BASE = "https://ppdock.biobug.ai";
LS.del("ppdock_api_base");

function apiBase() {
  return DEFAULT_API_BASE.replace(/\/$/, "");
}

function token() {
  return LS.get("ppdock_token");
}

function username() {
  return LS.get("ppdock_username");
}

function userRole() {
  return LS.get("ppdock_role", "user");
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

// Login
$("loginBtn")?.addEventListener("click", async () => {
  const user = $("loginUser").value.trim();
  const pass = $("loginPass").value;

  // Clear any stale banner (e.g. "會話已過期") from a previous attempt.
  setText($("loginError"), "");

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

    LS.set("ppdock_token", data.token);
    LS.set("ppdock_username", data.username);
    LS.set("ppdock_role", data.role || "user");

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
  LS.del("ppdock_token");
  LS.del("ppdock_username");
  LS.del("ppdock_role");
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

  // Set user badge: subtle pill (avatar + name) + separate sign-out link
  setHtml(
    $("userBadge"),
    `<span class="user-pill">👤 ${user}${isAdmin ? " <b>[管理員]</b>" : ""}</span>` +
      `<a href="#" id="logoutLink" class="signout-link">登出</a>`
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

// ── Structure Upload ──────────────────────────────────

const STANDARD_AA = "ACDEFGHIKLMNPQRSTVWY";

// What the last submission actually uploaded and sent. Surfaced in the submit
// confirmation so the user can verify it rather than trusting the form.
let lastSubmitNotes = [];

/**
 * Send a structure to the server and return its stored path.
 *
 * The job contract (receptor.path / peptide.path) names a *server-side* file,
 * so the bytes must reach the server before a job can reference them. This
 * deliberately bypasses api(): that helper forces
 * "Content-Type: application/json", but a multipart body needs the browser to
 * set the header itself so it can include the boundary.
 */
async function uploadStructure(blob, filename) {
  const form = new FormData();
  form.append("file", blob, filename);

  const headers = {};
  if (token()) headers["Authorization"] = `Bearer ${token()}`;

  const res = await fetch(apiBase() + "/api/upload", {
    method: "POST",
    headers,
    body: form,
  });

  if (res.status === 401) {
    doLogout();
    throw new Error("會話已過期，請重新登入");
  }
  if (res.status === 413) {
    throw new Error(`${filename} 太大，超過伺服器上傳上限`);
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `上傳失敗 (HTTP ${res.status})`);
  }
  return data; // { path, filename, size_bytes, atom_records }
}

/** Upload whichever of (file picker, pasted text) the user supplied. */
async function resolveStructureInput({ fileEl, textEl, label }) {
  const file = fileEl?.files?.[0];
  if (file) {
    const text = await file.text();
    const info = await uploadStructure(file, file.name);
    return { spec: { source: "pdb", path: info.path }, info, chains: detectChains(text) };
  }

  const pasted = textEl?.value.trim();
  if (pasted) {
    const blob = new Blob([pasted], { type: "chemical/x-pdb" });
    const info = await uploadStructure(blob, `${label}.pdb`);
    return { spec: { source: "pdb", path: info.path }, info, chains: detectChains(pasted) };
  }

  throw new Error(`請上傳或貼上 ${label} 的 PDB`);
}

/**
 * Chain IDs present in a PDB, read from column 22 of ATOM/HETATM records.
 * Returns [] when none carry a chain ID (e.g. a legacy single-chain file).
 */
function detectChains(pdbText) {
  const chains = new Set();
  for (const line of pdbText.split(/\r?\n/)) {
    if (line.startsWith("ATOM") || line.startsWith("HETATM")) {
      const c = line.charAt(21).trim();
      if (c) chains.add(c);
    }
  }
  return [...chains];
}

/**
 * Decide which chain in an uploaded PDB is the receptor/peptide.
 *
 * The chain field says "which chain in my file is this molecule" — it must name
 * a chain that actually exists, or the server rejects the job (has_chain fails).
 * The form ships fixed defaults (receptor "A", peptide "B"), so a file whose
 * chain differs — e.g. demo/sample-peptide.pdb is chain A, not B — would fail
 * server-side with an opaque error. Prefer the user's choice when it matches;
 * otherwise fall back to the sole chain when there is exactly one, and fail with
 * the real options when the choice is ambiguous.
 */
function resolveUploadedChain({ userValue, fallback, chains, label }) {
  const wanted = (userValue || "").trim();

  // Can't verify (no chain IDs in the file): keep the user's value / fallback.
  if (!chains.length) return { chain: wanted || fallback, note: null };

  if (wanted && chains.includes(wanted)) return { chain: wanted, note: null };

  if (chains.length === 1) {
    const only = chains[0];
    const note =
      wanted && wanted !== only
        ? `${label}：指定鏈 ${wanted} 不在上傳的 PDB 中，改用檔案中唯一的鏈 ${only}`
        : null;
    return { chain: only, note };
  }

  throw new Error(
    `${label} 指定的鏈 ${wanted || "(未填)"} 不在上傳的 PDB 中。可用的鏈：${chains.join(", ")}`
  );
}

/**
 * Expand binding-site shorthand into the format the job contract accepts.
 *
 * The contract takes only ["A:152", ...] — chain, colon, integer. Users
 * naturally type ranges and comma-separated lists, so those are expanded here;
 * anything else is rejected by name rather than being sent off to fail
 * server-side. Residue-letter forms like "A:Y45" are NOT accepted, because the
 * pipeline looks the residue name up from the structure itself.
 */
function parseBindingSite(raw) {
  const residues = [];

  for (const part of raw.split(/[,;\s]+/).filter(Boolean)) {
    const m = part.match(/^([A-Za-z0-9]):(\d+)(?:-(\d+))?$/);
    if (!m) {
      throw new Error(
        `結合位點格式無法解析：「${part}」。` +
          `可用格式：A:152（單一殘基）、A:120-140（範圍）、A:152,A:156（多個）`
      );
    }

    const chain = m[1];
    const start = parseInt(m[2], 10);
    const end = m[3] ? parseInt(m[3], 10) : start;

    if (end < start) {
      throw new Error(`結合位點範圍起訖顛倒：「${part}」`);
    }
    if (end - start > 200) {
      throw new Error(`結合位點範圍過大（${end - start + 1} 個殘基）：「${part}」`);
    }

    for (let n = start; n <= end; n++) residues.push(`${chain}:${n}`);
  }

  if (!residues.length) throw new Error("結合位點為空");
  return [...new Set(residues)];
}

function intField(id, fallback) {
  const value = parseInt($(id)?.value, 10);
  return Number.isFinite(value) && value > 0 ? value : fallback;
}

// Submit job
$("submitBtn")?.addEventListener("click", async () => {
  try {
    $("submitBtn").disabled = true;
    $("submitBtn").textContent = "上傳結構中…";
    setHtml($("submitInfo"), "");
    $("submitInfo").className = "info";

    // Uploads happen inside buildJobSpec, so this must be awaited.
    const jobSpec = await buildJobSpec();

    $("submitBtn").textContent = "提交中…";

    const data = await api("/api/jobs", {
      method: "POST",
      body: JSON.stringify(jobSpec),
    });

    setHtml(
      $("submitInfo"),
      `✅ 任務已提交！Job ID: <code>${data.job_id}</code><br>` +
        lastSubmitNotes.map((n) => `<small>· ${n}</small>`).join("<br>") +
        `<br><small>請到「任務歷史」查看進度</small>`
    );
    $("submitInfo").className = "info success";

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

async function buildJobSpec() {
  const notes = [];

  // Receptor: PDB only. Receptor-from-sequence is not offered, because the
  // pipeline has no structure-prediction step to fold a sequence with — the
  // server rejects such a job outright.
  const receptor = await resolveStructureInput({
    fileEl: $("receptorFile"),
    textEl: $("receptorPdb"),
    label: "Receptor",
  });
  notes.push(`Receptor: ${receptor.info.filename} (${receptor.info.atom_records} atoms)`);

  // Peptide: either a sequence, which the server builds into an extended
  // conformer with PyRosetta, or an uploaded PDB.
  let peptide;
  let peptideChain;
  if (!$("peptide-seq-input").hidden) {
    const seq = $("peptideSeq").value.trim().toUpperCase().replace(/\s+/g, "");
    if (!seq) throw new Error("請輸入 Peptide 序列");

    const invalid = [...new Set([...seq].filter((c) => !STANDARD_AA.includes(c)))];
    if (invalid.length) {
      throw new Error(
        `Peptide 序列含非標準殘基代碼：${invalid.join("")}` +
          `（僅接受 20 種標準胺基酸 ${STANDARD_AA}）`
      );
    }
    if (seq.length > 100) {
      throw new Error(`Peptide 序列 ${seq.length} 個殘基，超過上限 100；請改用 PDB 上傳`);
    }

    peptide = { spec: { source: "sequence", sequence: seq } };
    // Sequence mode: the server builds the peptide on this chain, so the field
    // value (default "B") is a target, not something that must already exist.
    peptideChain = $("peptideChain").value.trim() || "B";
    notes.push(`Peptide: ${seq} (${seq.length} 殘基，伺服器端建延伸構型，鏈 ${peptideChain})`);
  } else if (!$("peptide-pdb-input").hidden) {
    peptide = await resolveStructureInput({
      fileEl: $("peptideFile"),
      textEl: $("peptidePdb"),
      label: "Peptide",
    });
    const resolved = resolveUploadedChain({
      userValue: $("peptideChain").value,
      fallback: "B",
      chains: peptide.chains,
      label: "Peptide",
    });
    peptideChain = resolved.chain;
    if (resolved.note) notes.push(`⚠️ ${resolved.note}`);
    notes.push(`Peptide: ${peptide.info.filename} (${peptide.info.atom_records} atoms，鏈 ${peptideChain})`);
  } else {
    throw new Error("請選擇 Peptide 輸入模式");
  }

  // Receptor is always an uploaded PDB — resolve its chain the same way.
  const receptorChainResolved = resolveUploadedChain({
    userValue: $("receptorChain").value,
    fallback: "A",
    chains: receptor.chains,
    label: "Receptor",
  });
  if (receptorChainResolved.note) notes.push(`⚠️ ${receptorChainResolved.note}`);

  const spec = {
    receptor: {
      ...receptor.spec,
      chain: receptorChainResolved.chain,
    },
    peptide: {
      ...peptide.spec,
      chain: peptideChain,
    },
    docking: {
      swarms: intField("swarms", 10),
      glowworms: intField("glowworms", 5),
      steps: intField("steps", 100),
    },
    filtering: {
      retain_poses: intField("retainPoses", 10),
    },
    refinement: {
      decoys_per_pose: intField("decoysPerPose", 1),
    },
    output: {
      top_complexes: intField("topComplexes", 9),
    },
  };

  const constraint = $("bindingSite").value.trim();
  if (constraint) {
    spec.binding_site_residues = parseBindingSite(constraint);
    notes.push(`結合位點: ${spec.binding_site_residues.length} 個殘基`);
  }

  lastSubmitNotes = notes;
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
