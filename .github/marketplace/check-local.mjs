#!/usr/bin/env node
// Local pre-commit/pre-push replica of the Omarchy plugin marketplace checks:
// 1) Manifest & package structure rules (matching scripts/build-catalog.mjs)
// 2) Official automated security baseline (scripts/security-baseline-scanner.mjs)
//    executed directly against the uncommitted local working tree.
//
// Security model:
// - Never uses shared temporary directories such as /tmp.
// - Checks out omacom/omarchy-plugin-marketplace into a user-private (0700),
//   ownership-verified cache directory under the OS user's home directory.
// - Pins the validator to an exact commit SHA and verifies the SHA-256 digest
//   of every script module in the imported dependency graph before importing.
//
// Usage:
//   node .github/marketplace/check-local.mjs
//   node .github/marketplace/check-local.mjs [--marketplace=/path/to/checkout]
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  chmodSync,
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  renameSync,
  rmSync,
} from "node:fs";
import { userInfo } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const SUPPORTED_KINDS = new Set(["bar", "bar-widget", "menu", "overlay", "panel", "service"]);
const SUPPORTED_BAR_SECTIONS = new Set(["left", "centerBegin", "center", "centerEnd", "tray", "right"]);
const SKIP_DIRS = new Set([".git", "node_modules", ".mypy_cache", ".ruff_cache", "__pycache__", "test-artifacts"]);

export const MARKETPLACE_REPO = "https://github.com/omacom/omarchy-plugin-marketplace.git";
export const MARKETPLACE_COMMIT = "f02b6df65bd53c8c73017e36f6f7b375d3630304";

// Complete transitive module closure imported by security-baseline-{scanner,report,policy}.mjs
// at MARKETPLACE_COMMIT. Every file is verified for ownership, mode, and SHA-256 before import.
export const PINNED_SCRIPT_SHA256 = Object.freeze({
  "github-repository.mjs": "e96411491611bff28094b338cc43ee08e66297de031a11306c2ccad4af1c523b",
  "security-baseline-analysis.mjs": "c116b29ec67402d851557dd57f2b5f554279893eacf780e461a07f9ac80e8c92",
  "security-baseline-error.mjs": "daad46e7e45fd28acf6d4f0355cb7d8a70699ce9f16a98a980856e43ae36cb18",
  "security-baseline-limits.mjs": "9c9270244a7494e4469f4544aa823678a14bf8d2aba7de083d83a443c67bbdfe",
  "security-baseline-policy.mjs": "78850aadf57f64b4b6d2037b73c634b8c4ea75683666cff12a3954ec9d2fcf9e",
  "security-baseline-record.mjs": "e46d212953123e3e50c1ff8c182b045adc7de1b709f39d24f89410d3d7567241",
  "security-baseline-report.mjs": "39562ba5423e9c9b6194131898fa460366cda3f49043dace55555a744fb2a404",
  "security-baseline-scanner.mjs": "8f608899689df9dfc9617a9c759f0633901fb84299d81c01f8f84cb9a9c3e3ab",
  "security-baseline-scope.mjs": "32b6ec3735ec8437b39e2366d0e4ffa7b96b9940894ebc9d597d12abc84cad18",
  "security-github-snapshot.mjs": "2c6b5edabc761c5278f7d7c4723c6cb742002c1fcce2d898c7d5ba20542a476d",
});

function argValue(name) {
  const prefix = `--${name}=`;
  return process.argv.find((a) => a.startsWith(prefix))?.slice(prefix.length) || "";
}

function currentUid() {
  if (typeof process.getuid !== "function") {
    throw new Error("POSIX uid verification is required to run the local marketplace validator");
  }
  return process.getuid();
}

function runGit(args, options = {}) {
  return execFileSync(
    "git",
    ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", ...args],
    options,
  );
}

export function assertSafeAncestors(targetPath, uid) {
  const abs = resolve(targetPath);
  let cur = dirname(abs);
  while (true) {
    const st = lstatSync(cur);
    if (st.isSymbolicLink()) {
      throw new Error(`refusing marketplace path with symlink ancestor: ${cur}`);
    }
    if (!st.isDirectory()) {
      throw new Error(`refusing marketplace path with non-directory ancestor: ${cur}`);
    }
    if (st.uid !== uid && st.uid !== 0) {
      throw new Error(`refusing marketplace path with untrusted ancestor owner (uid=${st.uid}): ${cur}`);
    }
    if ((st.mode & 0o022) !== 0) {
      throw new Error(`refusing marketplace path under group/world-writable directory: ${cur}`);
    }
    const parent = dirname(cur);
    if (parent === cur) break;
    cur = parent;
  }
}

export function assertOwnedDir(dirPath, uid, { requirePrivate = false } = {}) {
  const st = lstatSync(dirPath);
  if (st.isSymbolicLink() || !st.isDirectory()) {
    throw new Error(`expected non-symlink directory: ${dirPath}`);
  }
  if (st.uid !== uid) {
    throw new Error(`refusing directory not owned by current user (uid=${st.uid}): ${dirPath}`);
  }
  if ((st.mode & 0o022) !== 0) {
    throw new Error(`refusing group/world-writable directory: ${dirPath}`);
  }
  if (requirePrivate && (st.mode & 0o077) !== 0) {
    throw new Error(`refusing non-private directory (expected mode 0700): ${dirPath}`);
  }
}

function assertOwnedRegularFile(filePath, uid) {
  const st = lstatSync(filePath);
  if (st.isSymbolicLink() || !st.isFile()) {
    throw new Error(`expected regular non-symlink file: ${filePath}`);
  }
  if (st.uid !== uid) {
    throw new Error(`refusing file not owned by current user (uid=${st.uid}): ${filePath}`);
  }
  if ((st.mode & 0o022) !== 0) {
    throw new Error(`refusing group/world-writable file: ${filePath}`);
  }
}

export function verifyMarketplaceCheckout(checkoutDir, uid, { requirePrivate = false } = {}) {
  const dir = resolve(checkoutDir);
  assertSafeAncestors(dir, uid);
  assertOwnedDir(dir, uid, { requirePrivate });

  const gitMeta = join(dir, ".git");
  const gitStat = lstatSync(gitMeta);
  if (gitStat.isSymbolicLink() || (!gitStat.isDirectory() && !gitStat.isFile())) {
    throw new Error(`refusing invalid .git entry: ${gitMeta}`);
  }
  if (gitStat.uid !== uid || (gitStat.mode & 0o022) !== 0) {
    throw new Error(`refusing untrusted .git metadata: ${gitMeta}`);
  }
  if (requirePrivate && (!gitStat.isDirectory() || (gitStat.mode & 0o077) !== 0)) {
    throw new Error(`refusing non-private .git directory: ${gitMeta}`);
  }

  const scriptsDir = join(dir, "scripts");
  assertOwnedDir(scriptsDir, uid, { requirePrivate });

  const head = runGit(["-C", dir, "rev-parse", "--verify", "HEAD"], { encoding: "utf8" }).trim().toLowerCase();
  if (head !== MARKETPLACE_COMMIT) {
    throw new Error(
      `marketplace checkout revision mismatch: expected ${MARKETPLACE_COMMIT}, got ${head}`,
    );
  }

  const dirty = runGit(
    ["-C", dir, "status", "--porcelain", "--untracked-files=all"],
    { encoding: "utf8" },
  ).trim();
  if (dirty) {
    throw new Error(`marketplace checkout has modified or untracked files:\n${dirty}`);
  }

  for (const [name, expectedSha] of Object.entries(PINNED_SCRIPT_SHA256)) {
    const filePath = join(scriptsDir, name);
    assertOwnedRegularFile(filePath, uid);
    const actualSha = createHash("sha256").update(readFileSync(filePath)).digest("hex");
    if (actualSha !== expectedSha) {
      throw new Error(
        `integrity mismatch for scripts/${name}: expected sha256=${expectedSha}, got ${actualSha}`,
      );
    }
  }

  return dir;
}

function pathExistsNoFollow(targetPath) {
  try {
    lstatSync(targetPath);
    return true;
  } catch (err) {
    if (err && err.code === "ENOENT") return false;
    throw err;
  }
}

function privateCacheRoot(uid) {
  const home = userInfo().homedir;
  if (!home || !home.startsWith("/")) {
    throw new Error("unable to resolve authenticated user home directory");
  }
  assertSafeAncestors(home, uid);
  assertOwnedDir(home, uid, { requirePrivate: false });

  const xdgCache = join(home, ".cache");
  if (!pathExistsNoFollow(xdgCache)) {
    mkdirSync(xdgCache, { mode: 0o700 });
  }
  assertOwnedDir(xdgCache, uid, { requirePrivate: false });

  const cacheRoot = join(xdgCache, "cyberghost-marketplace-check");
  if (!pathExistsNoFollow(cacheRoot)) {
    mkdirSync(cacheRoot, { mode: 0o700 });
  }
  assertOwnedDir(cacheRoot, uid, { requirePrivate: true });
  return cacheRoot;
}

function ensureMarketplaceCheckout() {
  const uid = currentUid();
  const explicit = argValue("marketplace");
  if (explicit) {
    return verifyMarketplaceCheckout(explicit, uid, { requirePrivate: false });
  }

  const cacheRoot = privateCacheRoot(uid);
  const pinnedDir = join(cacheRoot, MARKETPLACE_COMMIT);
  if (!pathExistsNoFollow(pinnedDir)) {
    const staging = mkdtempSync(join(cacheRoot, ".staging-"));
    try {
      chmodSync(staging, 0o700);
      console.log(`Fetching pinned omacom/omarchy-plugin-marketplace@${MARKETPLACE_COMMIT.slice(0, 12)} into private cache...`);
      runGit(["init", "-q", staging], { stdio: "inherit" });
      runGit(["-C", staging, "remote", "add", "origin", MARKETPLACE_REPO], { stdio: "inherit" });
      runGit(["-C", staging, "config", "core.sparseCheckout", "true"], { stdio: "inherit" });
      runGit(["-C", staging, "sparse-checkout", "set", "scripts"], { stdio: "inherit" });
      runGit(["-C", staging, "fetch", "--depth", "1", "--no-tags", "--filter=blob:none", "origin", MARKETPLACE_COMMIT], { stdio: "inherit" });
      runGit(["-C", staging, "checkout", "-q", "--detach", "FETCH_HEAD"], { stdio: "inherit" });
      chmodSync(staging, 0o700);
      chmodSync(join(staging, ".git"), 0o700);
      chmodSync(join(staging, "scripts"), 0o700);
      for (const name of Object.keys(PINNED_SCRIPT_SHA256)) {
        const scriptPath = join(staging, "scripts", name);
        if (existsSync(scriptPath) && !lstatSync(scriptPath).isSymbolicLink()) {
          chmodSync(scriptPath, 0o600);
        }
      }
      verifyMarketplaceCheckout(staging, uid, { requirePrivate: true });
      try {
        renameSync(staging, pinnedDir);
      } catch (err) {
        if (existsSync(pinnedDir)) {
          rmSync(staging, { recursive: true, force: true });
        } else {
          throw err;
        }
      }
    } catch (err) {
      rmSync(staging, { recursive: true, force: true });
      throw err;
    }
  }

  return verifyMarketplaceCheckout(pinnedDir, uid, { requirePrivate: true });
}

function validateManifestLocally(root) {
  const manifest = JSON.parse(readFileSync(join(root, "manifest.json"), "utf8"));
  if (manifest.schemaVersion !== 1) throw new Error("manifest.schemaVersion must be 1");
  for (const field of ["id", "name", "version", "author", "description"]) {
    if (typeof manifest[field] !== "string" || !manifest[field].trim()) {
      throw new Error(`manifest.${field} is required`);
    }
  }
  if (manifest.id !== manifest.id.toLowerCase()) throw new Error("community manifest id must be lowercase");
  if (manifest.id.startsWith("omarchy.")) throw new Error("omarchy.* namespace is reserved");
  if (!Array.isArray(manifest.kinds) || manifest.kinds.length === 0 || manifest.kinds.some((k) => !SUPPORTED_KINDS.has(k))) {
    throw new Error("manifest.kinds contains unsupported values");
  }
  if (!manifest.entryPoints || typeof manifest.entryPoints !== "object" || Array.isArray(manifest.entryPoints)) {
    throw new Error("manifest.entryPoints must be an object");
  }
  if (manifest.barWidget?.defaultSection && !SUPPORTED_BAR_SECTIONS.has(manifest.barWidget.defaultSection)) {
    throw new Error(`invalid barWidget.defaultSection: ${manifest.barWidget.defaultSection}`);
  }
  for (const kind of manifest.kinds) {
    const key = kind === "bar-widget" ? "barWidget" : kind;
    const ep = manifest.entryPoints[key];
    if (typeof ep !== "string" || !ep.trim() || ep.startsWith("/") || ep.includes("..") || /[\\:\r\n\0]/.test(ep)) {
      throw new Error(`invalid entryPoint for kind "${kind}": ${ep}`);
    }
    const full = join(root, ep);
    if (!existsSync(full) || lstatSync(full).isSymbolicLink()) {
      throw new Error(`declared entryPoint missing or symlink: ${ep}`);
    }
  }
  for (const doc of ["README.md", "LICENSE"]) {
    if (!existsSync(join(root, doc))) throw new Error(`missing required repo doc: ${doc}`);
  }
  return manifest;
}

async function main() {
  const root = process.cwd();
  const manifest = validateManifestLocally(root);
  const marketplace = ensureMarketplaceCheckout();
  const { buildSecurityBaseline, isSecurityScanPath } = await import(
    pathToFileURL(join(marketplace, "scripts", "security-baseline-scanner.mjs")).href
  );
  const { buildSecurityBaselineReport } = await import(
    pathToFileURL(join(marketplace, "scripts", "security-baseline-report.mjs")).href
  );
  const { verifiedPublicationDisposition } = await import(
    pathToFileURL(join(marketplace, "scripts", "security-baseline-policy.mjs")).href
  );

  const files = [];
  function walk(dir, prefix) {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const rel = prefix ? `${prefix}/${entry.name}` : entry.name;
      if (SKIP_DIRS.has(entry.name)) continue;
      const full = join(dir, entry.name);
      if (lstatSync(full).isSymbolicLink()) {
        throw new Error(`symlinks are not allowed in plugin repo: ${rel}`);
      }
      if (entry.isDirectory()) {
        walk(full, rel);
      } else if (isSecurityScanPath(rel)) {
        const content = readFileSync(full, "utf8");
        files.push({ path: rel, content, bytes: Buffer.byteLength(content, "utf8") });
      }
    }
  }
  walk(root, "");

  const raw = buildSecurityBaseline({
    repository: "27mfp/miguel.cyberghost",
    repoUrl: "https://github.com/27mfp/miguel.cyberghost",
    commitSha: "a".repeat(40),
    files,
  }, {
    requiredPaths: Object.values(manifest.entryPoints),
    listedPlugins: [{ pluginId: manifest.id, manifestPathHint: "manifest.json" }],
  });
  const result = { ...raw, pluginIds: [manifest.id] };

  const allowedPath = join(root, ".github", "marketplace", "allowed-capabilities.json");
  const allowed = existsSync(allowedPath) ? JSON.parse(readFileSync(allowedPath, "utf8")) : [];
  const findings = (result.findings || []).map((f) => `${f.ruleId} @ ${f.path}:${f.line}`);
  const capabilities = (result.capabilities || []).map((c) => c.id || c.capabilityId || String(c));
  const unexpected = capabilities.filter((c) => !allowed.includes(c));
  const disposition = verifiedPublicationDisposition(result);

  console.log(buildSecurityBaselineReport(result, { context: "update" }));
  console.log(`Local marketplace check: ${files.length} files scanned | outcome=${result.outcome} | disposition=${disposition} | findings=${findings.length} | capabilities=${capabilities.length}`);

  if (findings.length > 0 || unexpected.length > 0 || result.blocksApproval) {
    if (findings.length) console.error("Findings:", findings);
    if (unexpected.length) console.error("Unexpected capabilities:", unexpected);
    process.exitCode = 1;
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((err) => {
    console.error("Local marketplace check failed:", err.message || err);
    process.exitCode = 1;
  });
}
