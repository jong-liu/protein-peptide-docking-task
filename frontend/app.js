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
      throw new Error("Session expired, please sign in again");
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

/** Escape text before interpolating it into innerHTML (e.g. job error text). */
function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

/** Chosen starting-structure method for sequence-derived peptides. */
function peptideStructureMethod() {
  return $("peptideStructureMethod")?.value || "auto";
}

/** Human-readable label for a peptide structure-method value. */
function structureMethodLabel(method) {
  return {
    auto: "ESMFold predicted (falls back to extended)",
    esmfold: "ESMFold predicted",
    extended: "extended backbone",
  }[method] || method;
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

  // Clear any stale banner (e.g. "Session expired") from a previous attempt.
  setText($("loginError"), "");

  if (!user || !pass) {
    setText($("loginError"), "Please enter username and password");
    return;
  }

  $("loginBtn").disabled = true;
  $("loginBtn").textContent = "Signing in…";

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
    $("loginBtn").textContent = "Sign in";
  }
});

// Register
$("regBtn")?.addEventListener("click", async () => {
  const user = $("regUser").value.trim();
  const email = $("regEmail").value.trim();
  const pass = $("regPass").value;

  if (!user || !email || !pass) {
    setText($("regError"), "Please fill in all fields");
    return;
  }

  try {
    const data = await api("/api/register", {
      method: "POST",
      body: JSON.stringify({ username: user, email, password: pass }),
    });

    $("regError").style.color = "var(--success)";
    setText($("regError"), data.message || "Submitted, awaiting admin approval");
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
    `<span class="user-pill">👤 ${user}${isAdmin ? " <b>[admin]</b>" : ""}</span>` +
      `<a href="#" id="logoutLink" class="signout-link">Sign out</a>`
  );

  $("logoutLink").addEventListener("click", (e) => {
    e.preventDefault();
    doLogout();
  });

  // Show admin tab button if admin (the section id is adminTab; the button is
  // adminTabBtn -- they must not share an id or getElementById is ambiguous).
  if (isAdmin) {
    show($("adminTabBtn"));
    loadAdminPanel();
  } else {
    hide($("adminTabBtn"));
  }

  // Setup tab switching
  setupTabs();

  // Load jobs
  refreshJobs();
}

// ── Tabs ───────────────────────────────────────────
function setupTabs() {
  // Toggle BOTH the `.active` class and the `hidden` attribute on each content
  // section. The global `[hidden] { display: none !important }` rule (needed so
  // the login overlay can be hidden) otherwise beats `.tab-content.active`, so
  // a tab that kept its `hidden` attribute would never show — which is why the
  // Job History and Admin panels came up blank.
  const activate = (tabName) => {
    $qa(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
    $qa(".tab-content").forEach((c) => {
      const on = c.id === `${tabName}Tab`;
      c.classList.toggle("active", on);
      c.hidden = !on;
    });
    if (tabName === "jobs") {
      refreshJobs();
    }
  };

  $qa(".tab").forEach((btn) => {
    btn.addEventListener("click", () => activate(btn.dataset.tab));
  });

  // Default to the Submit tab.
  activate("submit");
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

    // The structure-method row is shared by the two sequence-based peptide
    // modes (single + CSV); a PDB upload already has coordinates, so hide it.
    if (prefix === "peptide") {
      const methodRow = $("peptide-method-row");
      if (mode === "peptide-pdb") hide(methodRow);
      else show(methodRow);
    }

    // Update button states
    $qa(`[data-mode^="${prefix}-"]`).forEach((b) => {
      b.classList.remove("active");
    });
    btn.classList.add("active");
  });
});

// "Load chains": fetch the structure by PDB ID and populate the chain picker so
// the user can choose the receptor chain before submitting.
$("receptorLoadChains")?.addEventListener("click", async () => {
  const btn = $("receptorLoadChains");
  const status = $("receptorChainStatus");
  const pdbId = $("receptorPdbId").value.trim().toUpperCase();

  if (!/^[0-9A-Z]{4}$/.test(pdbId)) {
    setText(status, "Enter a valid 4-character PDB ID first (e.g. 1HPV)");
    return;
  }

  btn.disabled = true;
  setText(status, `Fetching ${pdbId} from RCSB…`);
  try {
    const r = await fetchReceptorById(pdbId);
    receptorCache = { pdbId, path: r.info.path, chains: r.chains, atom_records: r.info.atom_records };
    populateChainSelect(r.chains, $("receptorChain").value);
    setText(
      status,
      r.chains.length > 1
        ? `Chains in ${pdbId}: ${r.chains.join(", ")} — pick the receptor chain (used as Chain A)`
        : `${pdbId} has a single chain (${r.chains.join(", ") || "unlabeled"}); it will be used as Chain A`
    );
  } catch (e) {
    setText(status, `❌ ${e.message}`);
  } finally {
    btn.disabled = false;
  }
});

// On selecting an upload, read its chains locally and populate the picker.
$("receptorFile")?.addEventListener("change", async () => {
  const file = $("receptorFile").files?.[0];
  const status = $("receptorChainStatus");
  if (!file) return;
  try {
    const chains = detectChains(await file.text());
    populateChainSelect(chains, $("receptorChain").value);
    setText(
      status,
      chains.length > 1
        ? `Chains in file: ${chains.join(", ")} — pick the receptor chain (used as Chain A)`
        : chains.length === 1
          ? `Single chain (${chains[0]}) detected; it will be used as Chain A`
          : "No chain IDs in file; the receptor will be used as Chain A"
    );
  } catch {
    // Non-fatal: chain resolution still runs at submit time.
  }
});

// On selecting a peptide upload, read its chains locally and populate the picker.
$("peptideFile")?.addEventListener("change", async () => {
  const file = $("peptideFile").files?.[0];
  const status = $("peptidePdbStatus");
  if (!file) return;
  try {
    const chains = detectChains(await file.text());
    populateChainSelect(chains, "B", $("peptidePdbChain"));
    setText(
      status,
      chains.length > 1
        ? `Chains in file: ${chains.join(", ")} — pick the peptide chain (relabeled to B)`
        : chains.length === 1
          ? `Single chain (${chains[0]}) detected; it will be isolated and relabeled Chain B`
          : "No chain IDs in file; the peptide will be relabeled Chain B"
    );
  } catch {
    // Non-fatal: chain resolution still runs at submit time.
  }
});

// Preview the peptide CSV: show how many valid peptides were parsed.
$("peptideCsv")?.addEventListener("change", async () => {
  const file = $("peptideCsv").files?.[0];
  const preview = $("csvPreview");
  if (!preview) return;
  if (!file) {
    setText(preview, "");
    return;
  }
  try {
    const rows = parsePeptideCsv(await file.text());
    rows.forEach((r) => validatePeptideSeq(r.sequence, `Peptide "${r.name}"`));
    setText(
      preview,
      `✓ ${rows.length} peptide(s) parsed: ${rows.slice(0, 3).map((r) => r.name).join(", ")}` +
        (rows.length > 3 ? ", …" : "")
    );
    preview.className = "muted";
  } catch (e) {
    setText(preview, `❌ ${e.message}`);
    preview.className = "error";
  }
});

// Decoys-per-pose only matters when refinement runs; grey it out otherwise so
// the form reflects that an off refinement ignores the value.
$("refineEnabled")?.addEventListener("change", () => {
  const decoys = $("decoysPerPose");
  if (decoys) decoys.disabled = !$("refineEnabled").checked;
});

// ── Structure Upload ──────────────────────────────────

const STANDARD_AA = "ACDEFGHIKLMNPQRSTVWY";

// Caches the last receptor fetched by PDB ID, so clicking "Load chains" (to
// populate the chain picker) and then submitting does not fetch RCSB twice.
let receptorCache = { pdbId: null, path: null, chains: [], atom_records: 0 };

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
    throw new Error("Session expired, please sign in again");
  }
  if (res.status === 413) {
    throw new Error(`${filename} is too large (exceeds the server upload limit)`);
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Upload failed (HTTP ${res.status})`);
  }
  return data; // { path, filename, size_bytes, atom_records }
}

/**
 * Fetch a receptor by RCSB PDB ID.
 *
 * The server downloads the structure from RCSB and stores it, so the job
 * references a server-side path exactly as it does for an upload. The pipeline's
 * Preparation stage then preprocesses it (strip heteroatoms/waters, rebuild
 * missing atoms) before docking. Returns the same shape as
 * resolveStructureInput, including the chains the server detected.
 */
async function fetchReceptorById(pdbId) {
  const headers = { "Content-Type": "application/json" };
  if (token()) headers["Authorization"] = `Bearer ${token()}`;

  const res = await fetch(apiBase() + "/api/fetch-pdb", {
    method: "POST",
    headers,
    body: JSON.stringify({ pdb_id: pdbId }),
  });

  if (res.status === 401) {
    doLogout();
    throw new Error("Session expired, please sign in again");
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `PDB fetch failed (HTTP ${res.status})`);
  }
  return { spec: { source: "pdb", path: data.path }, info: data, chains: data.chains || [] };
}

/**
 * Fill the receptor chain <select> with the chains detected in a structure, so
 * the user can pick which chain is the receptor. Preserves the current pick when
 * it is still available; otherwise selects the first chain.
 */
function populateChainSelect(chains, preferred, sel = $("receptorChain")) {
  if (!sel) return;
  if (!chains || !chains.length) {
    // No chain IDs detected (e.g. a legacy single-chain file): keep a plain
    // default so a job can still be submitted.
    sel.innerHTML = '<option value="A">A</option>';
    sel.value = "A";
    return;
  }
  sel.innerHTML = chains
    .map((c) => `<option value="${c}">${c}</option>`)
    .join("");
  sel.value = preferred && chains.includes(preferred) ? preferred : chains[0];
}

/** Upload whichever of (file picker, pasted text) the user supplied. */
async function resolveStructureInput({ fileEl, label }) {
  const file = fileEl?.files?.[0];
  if (!file) throw new Error(`Please upload a PDB file for ${label}`);

  const text = await file.text();
  const info = await uploadStructure(file, file.name);
  return { spec: { source: "pdb", path: info.path }, info, chains: detectChains(text) };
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
        ? `${label}: chain ${wanted} is not in the uploaded PDB; using the only chain present, ${only}`
        : null;
    return { chain: only, note };
  }

  throw new Error(
    `${label}: chain ${wanted || "(none)"} is not in the uploaded PDB. Available chains: ${chains.join(", ")}`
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
        `Cannot parse binding site: "${part}". ` +
          `Accepted formats: A:152 (single residue), A:120-140 (range), A:152,A:156 (list)`
      );
    }

    const chain = m[1];
    const start = parseInt(m[2], 10);
    const end = m[3] ? parseInt(m[3], 10) : start;

    if (end < start) {
      throw new Error(`Binding-site range is reversed: "${part}"`);
    }
    if (end - start > 200) {
      throw new Error(`Binding-site range too large (${end - start + 1} residues): "${part}"`);
    }

    for (let n = start; n <= end; n++) residues.push(`${chain}:${n}`);
  }

  if (!residues.length) throw new Error("Binding site is empty");
  return [...new Set(residues)];
}

function intField(id, fallback) {
  const value = parseInt($(id)?.value, 10);
  return Number.isFinite(value) && value > 0 ? value : fallback;
}

const MAX_BATCH_PEPTIDES = 50;

/**
 * Resolve the shared receptor (PDB ID fetch or upload) once, isolate the chosen
 * chain and return the job-spec receptor block plus human-readable notes.
 * Used by both single and batch submission.
 *
 * Receptor-from-sequence is not offered: the pipeline has no structure-
 * prediction step to fold a sequence with, so the server rejects such a job.
 */
async function resolveReceptor() {
  const notes = [];
  let receptor;
  let displayId = "";

  if (!$("receptor-id-input").hidden) {
    const pdbId = $("receptorPdbId").value.trim().toUpperCase();
    if (!/^[0-9A-Z]{4}$/.test(pdbId)) {
      throw new Error("Please enter a valid 4-character PDB ID (e.g. 1HPV)");
    }
    // Reuse the structure already fetched by "Load chains" when the ID matches,
    // so we do not download from RCSB twice.
    if (receptorCache.pdbId === pdbId && receptorCache.path) {
      receptor = {
        spec: { source: "pdb", path: receptorCache.path },
        info: receptorCache,
        chains: receptorCache.chains,
      };
    } else {
      receptor = await fetchReceptorById(pdbId);
      receptorCache = {
        pdbId,
        path: receptor.info.path,
        chains: receptor.chains,
        atom_records: receptor.info.atom_records,
      };
    }
    displayId = pdbId;
    notes.push(
      `Receptor: PDB ${pdbId} from RCSB (${receptor.info.atom_records} atoms` +
        (receptor.chains.length ? `, chains ${receptor.chains.join("/")}` : "") + ")"
    );
  } else {
    receptor = await resolveStructureInput({
      fileEl: $("receptorFile"),
      label: "Receptor",
    });
    displayId = (receptor.info.filename || "").replace(/\.pdb$/i, "");
    notes.push(`Receptor: ${receptor.info.filename} (${receptor.info.atom_records} atoms)`);
  }

  const chainResolved = resolveUploadedChain({
    userValue: $("receptorChain").value,
    fallback: "A",
    chains: receptor.chains,
    label: "Receptor",
  });
  if (chainResolved.note) notes.push(`⚠️ ${chainResolved.note}`);
  notes.push(`Receptor chain: ${chainResolved.chain} → isolated and used as Chain A`);

  return { spec: { ...receptor.spec, chain: chainResolved.chain }, notes, id: displayId };
}

/** Docking/filtering/refinement/output config + optional binding-site block. */
function buildConfig() {
  const notes = [];
  const config = {
    docking: {
      swarms: intField("swarms", 10),
      glowworms: intField("glowworms", 5),
      steps: intField("steps", 100),
      // Peptide backbone flexibility (LightDock ANM). On by default; the server
      // caps the mode count for short peptides.
      use_anm: $("useAnm") ? $("useAnm").checked : true,
    },
    filtering: { retain_poses: intField("retainPoses", 10) },
    refinement: {
      enabled: $("refineEnabled").checked,
      decoys_per_pose: intField("decoysPerPose", 1),
    },
    output: { top_complexes: intField("topComplexes", 9) },
  };
  if (!config.refinement.enabled) {
    notes.push("Refinement OFF — ranking rigid-body LightDock poses (faster, no FlexPepDock)");
  }
  notes.push(
    config.docking.use_anm
      ? "Peptide backbone flexibility: ON (ANM)"
      : "Peptide backbone flexibility: OFF (rigid-body docking)"
  );

  const constraint = $("bindingSite").value.trim();
  if (constraint) {
    config.binding_site_residues = parseBindingSite(constraint);
    notes.push(`Binding site: ${config.binding_site_residues.length} residues`);
  }
  return { config, notes };
}

/** Validate and normalise a single peptide sequence. */
function validatePeptideSeq(raw, label = "Peptide") {
  const seq = (raw || "").trim().toUpperCase().replace(/\s+/g, "");
  if (!seq) throw new Error(`${label}: empty sequence`);

  const invalid = [...new Set([...seq].filter((c) => !STANDARD_AA.includes(c)))];
  if (invalid.length) {
    throw new Error(
      `${label}: non-standard residue codes "${invalid.join("")}" ` +
        `(only the 20 standard amino acids are accepted: ${STANDARD_AA})`
    );
  }
  if (seq.length > 100) {
    throw new Error(`${label}: ${seq.length} residues, over the 100-residue limit`);
  }
  return seq;
}

/**
 * Parse a peptide CSV into [{name, sequence}]. Each row is "name,sequence"
 * (comma or tab); a single-column row is accepted and auto-named. A leading
 * header row (name/sequence) is skipped. Enforces the batch size cap.
 */
function parsePeptideCsv(text) {
  const rows = [];
  const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);

  lines.forEach((line, i) => {
    const parts = line.split(/[,\t]/).map((p) => p.trim());
    let name, sequence;
    if (parts.length >= 2) {
      [name, sequence] = parts;
    } else {
      name = `peptide_${rows.length + 1}`;
      sequence = parts[0];
    }
    // Skip an optional header row.
    if (i === 0 && /^(name|id)$/i.test(name) && /^(seq|sequence|peptide)$/i.test(sequence)) {
      return;
    }
    rows.push({ name: name || `peptide_${rows.length + 1}`, sequence });
  });

  if (!rows.length) throw new Error("No peptide rows found in the CSV");
  if (rows.length > MAX_BATCH_PEPTIDES) {
    throw new Error(`CSV has ${rows.length} peptides; the limit is ${MAX_BATCH_PEPTIDES}`);
  }
  return rows;
}

// Submit job(s)
$("submitBtn")?.addEventListener("click", async () => {
  const batchMode = !$("peptide-csv-input").hidden;
  const pdbMode = !$("peptide-pdb-input").hidden;
  try {
    $("submitBtn").disabled = true;
    setHtml($("submitInfo"), "");
    $("submitInfo").className = "info";
    // Clear any progress panel left from a previous submission.
    if (_trackTimer) { clearInterval(_trackTimer); _trackTimer = null; }
    hide($("submitProgress"));
    setHtml($("submitProgress"), "");
    if (batchMode) {
      await submitBatch();
    } else if (pdbMode) {
      await submitSinglePdb();
    } else {
      await submitSingle();
    }
    setTimeout(() => refreshJobs(), 1000);
  } catch (e) {
    setHtml($("submitInfo"), `❌ ${e.message}`);
    $("submitInfo").className = "info error";
  } finally {
    $("submitBtn").disabled = false;
    $("submitBtn").textContent = "Submit job";
  }
});

/** Single peptide (sequence) against the receptor. */
async function submitSingle() {
  $("submitBtn").textContent = "Uploading structures…";
  const receptor = await resolveReceptor();
  const seq = validatePeptideSeq($("peptideSeq").value, "Peptide");
  const peptideChain = $("peptideChain").value.trim() || "B";
  const { config, notes: cfgNotes } = buildConfig();

  const jobName = $("jobName").value.trim();
  const structureMethod = peptideStructureMethod();
  const spec = {
    receptor: receptor.spec,
    peptide: { source: "sequence", sequence: seq, chain: peptideChain, structure_method: structureMethod },
    ...config,
  };
  if (jobName) spec.job_name = jobName;

  const notes = [
    `Job name: ${jobName || `(blank → receptor ID "${receptor.id}")`}`,
    ...receptor.notes,
    `Peptide: ${seq} (${seq.length} residues, chain ${peptideChain}, starting structure: ${structureMethodLabel(structureMethod)})`,
    ...cfgNotes,
  ];

  $("submitBtn").textContent = "Submitting…";
  const data = await api("/api/jobs", { method: "POST", body: JSON.stringify(spec) });

  setHtml(
    $("submitInfo"),
    `✅ Job submitted. Job ID: <code>${data.job_id}</code><br>` +
      notes.map((n) => `<small>· ${n}</small>`).join("<br>") +
      `<br><small>Live progress below; full history in the Job History tab.</small>`
  );
  $("submitInfo").className = "info success";

  // Show live stage-by-stage progress right here on the submit page.
  trackJob(data.job_id);
}

/** Single peptide from an uploaded PDB structure against the receptor. */
async function submitSinglePdb() {
  $("submitBtn").textContent = "Uploading structures…";
  const receptor = await resolveReceptor();

  const peptide = await resolveStructureInput({ fileEl: $("peptideFile"), label: "Peptide" });
  const picked = resolveUploadedChain({
    userValue: $("peptidePdbChain").value,
    fallback: "B",
    chains: peptide.chains,
    label: "Peptide",
  });

  const { config, notes: cfgNotes } = buildConfig();
  const jobName = $("jobName").value.trim();
  const spec = {
    receptor: receptor.spec,
    // Upload keeps its own 3D conformation; the chosen chain is isolated and
    // relabeled to B server-side (see prepare_peptide extract/relabel).
    peptide: { source: "pdb", path: peptide.spec.path, chain: picked.chain },
    ...config,
  };
  if (jobName) spec.job_name = jobName;

  const notes = [
    `Job name: ${jobName || `(blank → receptor ID "${receptor.id}")`}`,
    ...receptor.notes,
    `Peptide: uploaded PDB, chain ${picked.chain} → relabeled B (keeps its own 3D conformation)`,
    ...(picked.note ? [picked.note] : []),
    ...cfgNotes,
  ];

  $("submitBtn").textContent = "Submitting…";
  const data = await api("/api/jobs", { method: "POST", body: JSON.stringify(spec) });

  setHtml(
    $("submitInfo"),
    `✅ Job submitted. Job ID: <code>${data.job_id}</code><br>` +
      notes.map((n) => `<small>· ${n}</small>`).join("<br>") +
      `<br><small>Live progress below; full history in the Job History tab.</small>`
  );
  $("submitInfo").className = "info success";
  trackJob(data.job_id);
}

/** Multiple peptides from a CSV — one docking job per row, shared receptor. */
async function submitBatch() {
  const file = $("peptideCsv").files?.[0];
  if (!file) throw new Error("Please choose a CSV file of peptides");

  const rows = parsePeptideCsv(await file.text());
  // Validate every sequence up front so a bad row fails before any job starts.
  const peptides = rows.map((r) => ({
    name: r.name,
    sequence: validatePeptideSeq(r.sequence, `Peptide "${r.name}"`),
  }));

  const peptideChain = $("peptideChain").value.trim() || "B";
  const structureMethod = peptideStructureMethod();

  $("submitBtn").textContent = "Resolving receptor…";
  const receptor = await resolveReceptor();
  const { config, notes: cfgNotes } = buildConfig();

  // Shared receptor across the batch, so a blank job name defaults to the
  // receptor ID; the peptide's CSV name is appended to keep rows distinct.
  const jobNameBase = $("jobName").value.trim() || receptor.id;

  const results = [];
  for (let i = 0; i < peptides.length; i++) {
    const p = peptides[i];
    $("submitBtn").textContent = `Submitting ${i + 1}/${peptides.length}…`;
    const spec = {
      receptor: receptor.spec,
      peptide: { source: "sequence", sequence: p.sequence, chain: peptideChain, structure_method: structureMethod },
      ...config,
    };
    if (jobNameBase) spec.job_name = `${jobNameBase} - ${p.name}`;
    try {
      const data = await api("/api/jobs", { method: "POST", body: JSON.stringify(spec) });
      results.push({ name: p.name, job_id: data.job_id, ok: true });
    } catch (e) {
      results.push({ name: p.name, error: e.message, ok: false });
    }
  }

  const ok = results.filter((r) => r.ok);
  const failed = results.filter((r) => !r.ok);

  setHtml(
    $("submitInfo"),
    `✅ Submitted ${ok.length}/${peptides.length} peptide job(s) against the same receptor.<br>` +
      [
        `Starting structure: ${structureMethodLabel(structureMethod)}`,
        ...receptor.notes,
        ...cfgNotes,
      ].map((n) => `<small>· ${n}</small>`).join("<br>") +
      "<br>" +
      ok.map((r) => `<small>· ${r.name}: <code>${r.job_id}</code></small>`).join("<br>") +
      (failed.length
        ? "<br>" + failed.map((r) => `<small>❌ ${r.name}: ${r.error}</small>`).join("<br>")
        : "") +
      `<br><small>Jobs run a few at a time; track them in Job History.</small>`
  );
  $("submitInfo").className = failed.length ? "info" : "info success";
}

// ── Job progress rendering ────────────────────────────
const STATUS_LABELS = {
  pending: "⏳ Pending",
  running: "⚙️ Running",
  completed: "✅ Completed",
  failed: "❌ Failed",
};

/** A small progress bar built from a job's persisted stage progress. */
function progressBarHtml(job) {
  const status = job.status || "pending";
  if (status === "completed") {
    return `<div class="progress"><div class="progress-bar done" style="width:100%"></div></div>`;
  }
  const p = job.progress;
  if (!p || !p.total) {
    // Queued but no stage has reported yet.
    return status === "running"
      ? `<div class="progress"><div class="progress-bar" style="width:6%"></div></div><small class="muted">Starting…</small>`
      : "";
  }
  const pct = Math.max(3, Math.round((p.completed / p.total) * 100));
  const cls = status === "failed" ? "progress-bar failed" : "progress-bar";
  const label =
    status === "running"
      ? `Stage ${Math.min(p.completed + 1, p.total)}/${p.total}: ${p.current_stage}`
      : `${p.completed}/${p.total} stages`;
  return `<div class="progress"><div class="${cls}" style="width:${pct}%"></div></div><small class="muted">${escapeHtml(label)}</small>`;
}

/** Compact Top 1–5 docking scores for a completed job in the history list. */
function topScoresHtml(job) {
  const scores = job.top_scores || [];
  if (!scores.length) return "";
  const hint = scoreHint(job.score_type || "");
  const chips = scores
    .map((s) => {
      const v = s.score == null ? "—" : Number(s.score).toFixed(2);
      return `<span class="score-chip"><span class="score-rank">#${s.rank}</span> ${v}</span>`;
    })
    .join("");
  return (
    `<div class="job-scores"><small class="muted">Top ${scores.length} docking score${hint}</small>` +
    `<div class="score-chips">${chips}</div></div>`
  );
}

// ── Jobs List ─────────────────────────────────────────
let _jobsPollTimer = null;

async function refreshJobs() {
  try {
    const data = await api("/api/jobs");
    const jobs = data.jobs || [];

    if (jobs.length === 0) {
      setHtml($("jobsList"), "<p class='muted'>No jobs yet</p>");
      stopJobsPolling();
      return;
    }

    const html = jobs
      .map((job) => {
        const created = new Date(job.created_at).toLocaleString("en-US");
        const status = job.status || "pending";
        const statusLabel = STATUS_LABELS[status] || status;

        return `
          <div class="job-item ${status}">
            <div class="job-info">
              <div style="flex:1; min-width:0">
                <strong>${escapeHtml(job.job_name || job.job_id)}</strong>
                <span class="badge ${status}">${statusLabel}</span>
                <div class="job-id">Job ID: ${job.job_id}</div>
                <div class="job-time">${created}</div>
                ${progressBarHtml(job)}
                ${status === "completed" ? topScoresHtml(job) : ""}
                ${status === "failed" && job.error ? `<small class="error">${escapeHtml(job.error)}</small>` : ""}
              </div>
            </div>
            <div class="job-actions">
              ${status === "completed" ? `
                <button class="primary" onclick="openJobViewer('${job.job_id}')">🔬 View</button>
                <button class="secondary" onclick="downloadResults('${job.job_id}')">⬇ Download</button>
              ` : ""}
              <button class="danger" onclick="deleteJob('${job.job_id}')">🗑 Delete</button>
            </div>
          </div>
        `;
      })
      .join("");

    setHtml($("jobsList"), html);

    // Auto-refresh only while something is still in flight.
    if (jobs.some((j) => j.status === "pending" || j.status === "running")) {
      startJobsPolling();
    } else {
      stopJobsPolling();
    }
  } catch (e) {
    setHtml($("jobsList"), `<p class='error'>❌ ${e.message}</p>`);
    stopJobsPolling();
  }
}

function startJobsPolling() {
  if (!_jobsPollTimer) _jobsPollTimer = setInterval(refreshJobs, 3000);
}

function stopJobsPolling() {
  if (_jobsPollTimer) {
    clearInterval(_jobsPollTimer);
    _jobsPollTimer = null;
  }
}

/** Download a completed job's results as a .zip (JWT sent via fetch header). */
async function downloadResults(jobId) {
  try {
    const res = await fetch(apiBase() + `/api/download/${jobId}`, {
      headers: { Authorization: `Bearer ${token()}` },
    });
    if (!res.ok) {
      const d = await res.json().catch(() => ({}));
      throw new Error(d.error || `HTTP ${res.status}`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ppdock_${jobId}_results.zip`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (e) {
    alert(`❌ Download failed: ${e.message}`);
  }
}

/** Delete a job and its results after confirmation. */
async function deleteJob(jobId) {
  if (!confirm(`Delete job ${jobId}? This permanently removes its results.`)) return;
  try {
    await api(`/api/jobs/${jobId}`, { method: "DELETE" });
    if (_viewer.jobId === jobId) closeJobViewer(); // stop viewing a job we just deleted
    refreshJobs();
  } catch (e) {
    alert(`❌ Delete failed: ${e.message}`);
  }
}

// ── Inline 3D structure viewer (Job History tab) ──────
// A 3Dmol viewer embedded in the job list so a completed docking can be
// inspected in place. Chain A (receptor) is blue, chain B (peptide) orange.
const _viewer = {
  gl: null,        // $3Dmol GLViewer instance
  jobId: null,     // job currently loaded
  pdb: null,       // raw PDB text of the pose on screen (for download)
  rep: "cartoon",  // active representation
  surface: false,
  spinning: false,
};
const CHAIN_COLOR = { A: "#5b8cff", B: "#d29922" };

/** Apply the active representation, colouring receptor (A) vs peptide (B). */
function viewerSetRep(mode) {
  if (!_viewer.gl) return;
  _viewer.rep = mode;
  _viewer.gl.setStyle({}, {}); // clear styles (leave any surface in place)
  if (mode === "cartoon") {
    _viewer.gl.setStyle({ chain: "A" }, { cartoon: { color: CHAIN_COLOR.A } });
    // Peptides are short; back the cartoon with a thin stick so B stays visible.
    _viewer.gl.setStyle({ chain: "B" }, { cartoon: { color: CHAIN_COLOR.B }, stick: { color: CHAIN_COLOR.B, radius: 0.15 } });
  } else if (mode === "stick") {
    _viewer.gl.setStyle({ chain: "A" }, { stick: { color: CHAIN_COLOR.A, radius: 0.18 } });
    _viewer.gl.setStyle({ chain: "B" }, { stick: { color: CHAIN_COLOR.B, radius: 0.22 } });
  } else if (mode === "sphere") {
    _viewer.gl.setStyle({ chain: "A" }, { sphere: { color: CHAIN_COLOR.A } });
    _viewer.gl.setStyle({ chain: "B" }, { sphere: { color: CHAIN_COLOR.B } });
  }
  _viewer.gl.render();
  $qa(".vrep").forEach((b) => b.classList.toggle("active", b.dataset.rep === mode));
}

function viewerToggleSurface() {
  if (!_viewer.gl) return;
  if (_viewer.surface) {
    _viewer.gl.removeAllSurfaces();
    _viewer.surface = false;
  } else {
    _viewer.gl.addSurface($3Dmol.SurfaceType.VDW, { opacity: 0.7, color: "#8b90a0" }, { chain: "A" });
    _viewer.surface = true;
  }
  _viewer.gl.render();
  $("btnSurface").classList.toggle("active", _viewer.surface);
}

function viewerToggleSpin() {
  if (!_viewer.gl) return;
  _viewer.spinning = !_viewer.spinning;
  _viewer.gl.spin(_viewer.spinning ? "y" : false);
  $("btnSpin").classList.toggle("active", _viewer.spinning);
}

function viewerReset() {
  if (!_viewer.gl) return;
  if (_viewer.surface) { _viewer.gl.removeAllSurfaces(); _viewer.surface = false; $("btnSurface").classList.remove("active"); }
  if (_viewer.spinning) { _viewer.spinning = false; _viewer.gl.spin(false); $("btnSpin").classList.remove("active"); }
  viewerSetRep("cartoon");
  _viewer.gl.zoomTo();
  _viewer.gl.render();
}

/** Label a score with its direction so a higher/lower number is not misread. */
function scoreHint(scoreType) {
  if (!scoreType) return "";
  if (scoreType.startsWith("lightdock")) return " (LightDock rigid-body; higher is better)";
  if (scoreType.startsWith("flexpepdock")) return " (FlexPepDock REU; lower is better)";
  return "";
}

/** Open the viewer for a completed job: list its ranked poses, show the top one. */
async function openJobViewer(jobId) {
  _viewer.jobId = jobId;
  show($("viewerCard"));
  $("viewerCard").scrollIntoView({ behavior: "smooth", block: "start" });
  setText($("viewerJobName"), `Job ID ${jobId}`);
  setText($("poseMeta"), "Loading poses…");
  $("poseSelect").innerHTML = "";
  $("posedownloadBtn").disabled = true;

  try {
    const data = await api(`/api/results/${jobId}/poses`);
    const name = data.job_name || jobId;
    const poses = (data.poses || []).filter((p) => p.available);
    if (poses.length === 0) {
      setText($("viewerJobName"), `${name} · Job ID ${jobId}`);
      setText($("poseMeta"), "No viewable structures were produced for this job.");
      return;
    }
    _viewer.poses = poses;
    _viewer.scoreType = data.score_type || "";
    $("poseSelect").innerHTML = poses
      .map((p) => {
        const s = p.score == null ? "—" : p.score.toFixed(3);
        return `<option value="${p.rank}">Top ${p.rank} · score ${s}</option>`;
      })
      .join("");
    const nc = data.num_clusters != null ? ` · ${data.num_clusters} cluster(s)` : "";
    setText($("viewerJobName"), `${name} · Job ID ${jobId}${nc}`);
    await loadPose(poses[0].rank);
  } catch (e) {
    setText($("poseMeta"), `❌ ${e.message}`);
  }
}

/** Fetch and render one ranked pose by its rank. */
async function loadPose(rank) {
  if (!_viewer.jobId) return;
  rank = Number(rank);
  if ($("poseSelect").value !== String(rank)) $("poseSelect").value = String(rank);
  setText($("poseMeta"), `Loading Top ${rank}…`);
  try {
    const res = await fetch(apiBase() + `/api/results/${_viewer.jobId}/structure/${rank}`, {
      headers: { Authorization: `Bearer ${token()}` },
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    _viewer.pdb = await res.text();

    const el = $("jobViewer");
    el.innerHTML = "";
    _viewer.gl = $3Dmol.createViewer(el, { backgroundColor: "#0d0f16" });
    _viewer.gl.addModel(_viewer.pdb, "pdb");
    _viewer.surface = false;
    _viewer.spinning = false;
    $("btnSurface").classList.remove("active");
    $("btnSpin").classList.remove("active");
    viewerSetRep(_viewer.rep);
    _viewer.gl.zoomTo();
    _viewer.gl.render();
    $("posedownloadBtn").disabled = false;

    const pose = (_viewer.poses || []).find((p) => p.rank === rank) || {};
    const s = pose.score == null ? "—" : pose.score.toFixed(3);
    const cl = pose.cluster_id ? ` · cluster ${pose.cluster_id}` : "";
    setText($("poseMeta"), `Top ${rank} · score ${s}${scoreHint(_viewer.scoreType)}${cl}`);
  } catch (e) {
    setText($("poseMeta"), `❌ Failed to load pose: ${e.message}`);
  }
}

function closeJobViewer() {
  if (_viewer.gl) {
    try { _viewer.gl.clear(); } catch (_) { /* viewer may already be gone */ }
  }
  _viewer.gl = null;
  _viewer.jobId = null;
  _viewer.pdb = null;
  $("jobViewer").innerHTML = "";
  hide($("viewerCard"));
}

/** Download the pose currently on screen as a .pdb file. */
function downloadCurrentPose() {
  if (!_viewer.pdb) return;
  const rank = $("poseSelect").value || "01";
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([_viewer.pdb], { type: "chemical/x-pdb" }));
  a.download = `${_viewer.jobId}_top_${rank}.pdb`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(a.href);
}

/** Wire the viewer's static controls once, after the DOM is ready. */
function setupViewerControls() {
  $qa(".vrep").forEach((b) => (b.onclick = () => viewerSetRep(b.dataset.rep)));
  $("btnSurface").onclick = viewerToggleSurface;
  $("btnSpin").onclick = viewerToggleSpin;
  $("btnReset").onclick = viewerReset;
  $("viewerCloseBtn").onclick = closeJobViewer;
  $("posedownloadBtn").onclick = downloadCurrentPose;
  $("poseSelect").onchange = (e) => loadPose(e.target.value);
}

// ── Submit-page live progress ─────────────────────────
let _trackTimer = null;

/** Poll one job and render its live progress into the submit page panel. */
function trackJob(jobId) {
  const box = $("submitProgress");
  if (!box) return;
  show(box);
  if (_trackTimer) clearInterval(_trackTimer);

  const tick = async () => {
    try {
      const job = await api(`/api/jobs/${jobId}`);
      const status = job.status || "pending";
      const statusLabel = STATUS_LABELS[status] || status;
      setHtml(
        box,
        `<div class="track-head"><strong>${statusLabel}</strong> · <code>${jobId}</code></div>` +
          progressBarHtml(job) +
          (status === "failed" && job.error ? `<small class="error">${escapeHtml(job.error)}</small>` : "") +
          (status === "completed"
            ? `<div style="margin-top:8px"><button class="secondary" onclick="downloadResults('${jobId}')">⬇ Download results</button></div>`
            : "")
      );
      box.className = status === "failed" ? "info error" : status === "completed" ? "info success" : "info";
      if (status === "completed" || status === "failed") {
        clearInterval(_trackTimer);
        _trackTimer = null;
      }
    } catch (e) {
      // Transient polling error; keep trying on the next tick.
    }
  };
  tick();
  _trackTimer = setInterval(tick, 2500);
}

// ── Admin Panel ───────────────────────────────────────
async function loadAdminPanel() {
  try {
    const data = await api("/api/admin/users");
    const users = data.users || [];

    const html = `
      <div class="admin-section">
        <h3>User Management (${users.length})</h3>
        <table class="users-table">
          <thead>
            <tr>
              <th>Username</th>
              <th>Email</th>
              <th>Role</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            ${users
              .map((u) => {
                const statusBadge = u.approved
                  ? `<span class="badge approved">Approved</span>`
                  : `<span class="badge pending">Pending</span>`;
                const roleBadge = `<span class="badge ${u.role}">${u.role === "admin" ? "admin" : "user"}</span>`;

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
                          Approve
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
  if (!confirm(`Approve user ${username}?`)) return;

  try {
    await api(`/api/admin/users/${username}/approve`, { method: "POST" });
    alert(`Approved ${username}`);
    loadAdminPanel();
  } catch (e) {
    alert(`❌ ${e.message}`);
  }
}

// ── Initialization ────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
  setupViewerControls();
  if (token()) {
    enterApp();
  } else {
    show($("loginOverlay"));
    hide($("app"));
  }
});
