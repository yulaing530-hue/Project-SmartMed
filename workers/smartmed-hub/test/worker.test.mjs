import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { DatabaseSync } from "node:sqlite";

import worker from "../src/index.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const MIGRATIONS_DIR = path.resolve(__dirname, "..", "migrations");
const TEST_PIN = "test-secret-pin-999";

function createD1Mock({ applyBoostMigration = true } = {}) {
  const db = new DatabaseSync(":memory:");
  const initSql = fs.readFileSync(path.join(MIGRATIONS_DIR, "0001_init.sql"), "utf-8");
  db.exec(initSql);
  if (applyBoostMigration) {
    const boostSql = fs.readFileSync(path.join(MIGRATIONS_DIR, "0002_boost.sql"), "utf-8");
    db.exec(boostSql);
  }

  function makeStmt(sql, params = []) {
    return {
      bind(...args) {
        return makeStmt(sql, args);
      },
      async first() {
        const stmt = db.prepare(sql);
        const row = stmt.get(...params);
        return row === undefined ? null : row;
      },
      async all() {
        const stmt = db.prepare(sql);
        const rows = stmt.all(...params);
        return { results: rows, success: true };
      },
      async run() {
        const stmt = db.prepare(sql);
        const info = stmt.run(...params);
        return {
          success: true,
          meta: {
            changes: Number(info.changes || 0),
            last_row_id: Number(info.lastInsertRowid || 0),
          },
        };
      },
    };
  }

  return {
    raw: db,
    prepare(sql) {
      return makeStmt(sql, []);
    },
  };
}

function makeEnv(opts = {}) {
  return {
    DB: createD1Mock(opts),
    TEAM_PIN: TEST_PIN,
  };
}

async function req(env, pathname, { method = "GET", body = null, pin = "", bearer = "", rawBody = null } = {}) {
  const headers = {};
  if (body !== null || rawBody !== null) headers["Content-Type"] = "application/json";
  if (pin) headers["X-Team-Pin"] = pin;
  if (bearer) headers["Authorization"] = `Bearer ${bearer}`;
  const request = new Request(`https://hub.example.test${pathname}`, {
    method,
    headers,
    body: rawBody !== null ? rawBody : (body !== null ? JSON.stringify(body) : undefined),
  });
  return worker.fetch(request, env);
}

async function seedSnapshot(env) {
  const res = await req(env, "/api/sync-snapshot", {
    method: "POST",
    pin: TEST_PIN,
    body: {
      project: { name: "智藥管家 SmartMed 2.0", stage: "Stage 1", repo_url: "https://example.test/repo" },
      git: { branch: "frank", commit: "abc1234", commit_msg: "test" },
      routes: [
        { method: "GET", path: "/api/v2/health", group: "系統與裝置認證" },
        { method: "POST", path: "/api/v2/pills/verify", group: "診所記憶與藥丸核對" },
      ],
      databases: {
        drugs: {
          path: "data/drugs.db",
          label: "靜態臨床知識庫",
          size_mb: 51.9,
          table_count: 1,
          tables: [{ name: "drugs", rows: 66610, columns: [{ name: "license_no", type: "TEXT", pk: true }] }],
        },
        app: {
          path: "data/smartmed_app.db",
          label: "運行時 App 資料",
          size_mb: 0.2,
          table_count: 1,
          tables: [{ name: "prescriptions", rows: 20, columns: [{ name: "id", type: "INTEGER", pk: true }] }],
        },
      },
      tracks: [
        { id: "ai-vision", name: "AI 與辨識核心", owner: "Frank", scope: "OCR / Pill" },
        { id: "backend-data", name: "後端 API 與資料庫", owner: "組員 B", scope: "FastAPI / SQLite" },
      ],
      decisions: [
        { id: "ADR-01", title: "雙 SQLite 分離", status: "locked", summary: "drugs.db 與 app.db 分離", reason: "不互相干擾" },
      ],
      resources: [
        { category: "雲端與協作", title: "GitHub", type: "link", url: "https://github.com/example/repo", desc: "主庫" },
      ],
      ai_rules: ["AI 只能設 pending_review，嚴禁設 done"],
      tasks: [
        {
          id: "T-001",
          title: "修復品牌查詢",
          track: "backend-data",
          owner: "組員 B",
          status: "in_progress",
          priority: "P0",
          files: ["server/clinical/kb.py"],
          acceptance: "精確品牌優先",
          notes: "",
        },
        {
          id: "T-002",
          title: "實作 10 碼健保碼",
          track: "backend-data",
          owner: "待認領",
          status: "done", // Should be downgraded by sync-snapshot!
          priority: "P0",
          files: ["server/clinical/kb.py", "server/db.py"],
          acceptance: "涵蓋 19,675+ 藥證",
          notes: "",
        },
      ],
      html_page: "<!doctype html><html><body>SmartMed Hub OK</body></html>",
    },
  });
  assert.equal(res.status, 200);
  return res.json();
}

test("auth checks, malformed JSON 400, and sync-snapshot human gate", async () => {
  const env = makeEnv();

  // Unauthenticated mutation rejected
  const unauth = await req(env, "/api/tasks", { method: "POST", body: { title: "x" } });
  assert.equal(unauth.status, 401);

  // Wrong PIN rejected
  const wrongPin = await req(env, "/api/auth/check", { method: "POST", pin: "wrong" });
  assert.equal(wrongPin.status, 401);

  // Valid Bearer PIN accepted
  const okPin = await req(env, "/api/auth/check", { method: "POST", bearer: TEST_PIN });
  assert.equal(okPin.status, 200);

  // Malformed JSON returns 400 (not 500)
  const badJson = await req(env, "/api/tasks", { method: "POST", pin: TEST_PIN, rawBody: "{broken" });
  assert.equal(badJson.status, 400);

  // Sync snapshot downgrades any raw status='done' to 'pending_review'
  const synced = await seedSnapshot(env);
  assert.equal(synced.inserted_tasks, 2);
  assert.equal(synced.html_updated, true);
  const t2 = synced.state.tasks.find((t) => t.id === "T-002");
  assert.equal(t2.status, "pending_review");
  assert.equal(t2.human_verified, false);

  // Root serves pushed HTML
  const home = await req(env, "/");
  assert.equal(home.status, 200);
  assert.match(await home.text(), /SmartMed Hub OK/);
});

test("human verification gate: confirm, request_changes, revert, and PATCH downgrade", async () => {
  const env = makeEnv();
  await seedSnapshot(env);

  // Direct PATCH to status='done' is forcibly downgraded to pending_review
  const patchRes = await req(env, "/api/tasks/T-001", {
    method: "PATCH",
    pin: TEST_PIN,
    body: { status: "done", actor: "AI" },
  });
  assert.equal(patchRes.status, 200);
  const patchJson = await patchRes.json();
  assert.equal(patchJson.forced_downgrade, true);
  const t1AfterPatch = patchJson.state.tasks.find((t) => t.id === "T-001");
  assert.equal(t1AfterPatch.status, "pending_review");
  assert.equal(t1AfterPatch.human_verified, false);

  // Confirm without reviewer fails 400
  const noRev = await req(env, "/api/tasks/T-001/verify", {
    method: "POST",
    pin: TEST_PIN,
    body: { action: "confirm", reviewer: "" },
  });
  assert.equal(noRev.status, 400);

  // Confirm with reviewer succeeds
  const confirmRes = await req(env, "/api/tasks/T-001/verify", {
    method: "POST",
    pin: TEST_PIN,
    body: { action: "confirm", reviewer: "Frank" },
  });
  assert.equal(confirmRes.status, 200);
  const confirmJson = await confirmRes.json();
  const t1Done = confirmJson.state.tasks.find((t) => t.id === "T-001");
  assert.equal(t1Done.status, "done");
  assert.equal(t1Done.human_verified, true);
  assert.equal(t1Done.verified_by, "Frank");

  // Revert moves back to pending_review
  const revRes = await req(env, "/api/tasks/T-001/verify", {
    method: "POST",
    pin: TEST_PIN,
    body: { action: "revert", actor: "Frank" },
  });
  const revJson = await revRes.json();
  assert.equal(revJson.state.tasks.find((t) => t.id === "T-001").status, "pending_review");

  // Request changes requires reason, moves to in_progress with feedback prepended
  const reqChgBad = await req(env, "/api/tasks/T-001/verify", {
    method: "POST",
    pin: TEST_PIN,
    body: { action: "request_changes", reviewer: "組員 D", reason: "" },
  });
  assert.equal(reqChgBad.status, 400);

  const reqChgOk = await req(env, "/api/tasks/T-001/verify", {
    method: "POST",
    pin: TEST_PIN,
    body: { action: "request_changes", reviewer: "組員 D", reason: "缺少 Voren 測試案例" },
  });
  assert.equal(reqChgOk.status, 200);
  const reqChgJson = await reqChgOk.json();
  const t1Back = reqChgJson.state.tasks.find((t) => t.id === "T-001");
  assert.equal(t1Back.status, "in_progress");
  assert.match(t1Back.notes, /退回修改 - 組員 D/);
  assert.match(t1Back.notes, /缺少 Voren 測試案例/);
});

test("file conflicts detection, handoffs, resources XSS protection, decisions, and delete task", async () => {
  const env = makeEnv();
  await seedSnapshot(env);

  // T-001 and T-002 both touch server/clinical/kb.py
  const confRes = await req(env, "/api/conflicts");
  const confJson = await confRes.json();
  assert.equal(confJson.items.length, 1);
  assert.equal(confJson.items[0].file, "server/clinical/kb.py");
  assert.equal(confJson.items[0].severity, "high");

  // Create handoff
  const hRes = await req(env, "/api/handoffs", {
    method: "POST",
    pin: TEST_PIN,
    body: {
      author: "Frank",
      track: "backend-data",
      task_id: "T-001",
      summary: "已完成兩階段精確品牌查詢初版",
      changed_files: ["server/clinical/kb.py"],
      test_result: "23/23 OK",
      next_steps: "請組員 B 補 Scanol 邊界測試",
    },
  });
  assert.equal(hRes.status, 201);
  const hJson = await hRes.json();
  assert.equal(hJson.state.handoffs.length, 1);
  assert.equal(hJson.state.handoffs[0].author, "Frank");

  // Resource XSS javascript: URL MUST be rejected
  const xssRes = await req(env, "/api/resources", {
    method: "POST",
    pin: TEST_PIN,
    body: {
      category: "測試",
      title: "Bad Link",
      type: "link",
      url: "javascript:alert(1)",
    },
  });
  assert.equal(xssRes.status, 400);

  // Valid resource succeeds and merges into state
  const goodRes = await req(env, "/api/resources", {
    method: "POST",
    pin: TEST_PIN,
    body: {
      category: "模型與訓練",
      title: "TFDA 藥品查詢網",
      type: "link",
      url: "https://lmspiq.fda.gov.tw/",
      desc: "官方查詢",
      added_by: "組員 B",
    },
  });
  assert.equal(goodRes.status, 201);
  const goodJson = await goodRes.json();
  assert.ok(goodJson.state.resources.some((r) => r.title === "TFDA 藥品查詢網"));

  // Delete cloud resource
  const delRes = await req(env, `/api/resources/${goodJson.id}`, { method: "DELETE", pin: TEST_PIN });
  assert.equal(delRes.status, 200);

  // Add new ADR decision auto-assigns ADR-02
  const decRes = await req(env, "/api/decisions", {
    method: "POST",
    pin: TEST_PIN,
    body: {
      title: "統一使用匈牙利演算法配對藥丸",
      summary: "所有多顆藥丸核對統一採用 linear_sum_assignment",
      reason: "解決貪婪法次優配對問題",
      proposed_by: "Frank",
    },
  });
  assert.equal(decRes.status, 201);
  const decJson = await decRes.json();
  assert.equal(decJson.id, "ADR-02");
  assert.ok(decJson.state.decisions.some((d) => d.id === "ADR-02"));

  // Create and delete a task
  const addT = await req(env, "/api/tasks", {
    method: "POST",
    pin: TEST_PIN,
    body: { title: "臨時測試任務", status: "done", track: "ai-vision" },
  });
  assert.equal(addT.status, 201);
  const addTJson = await addT.json();
  assert.equal(addTJson.id, "T-003");
  assert.equal(addTJson.state.tasks.find((t) => t.id === "T-003").status, "pending_review");

  const delT = await req(env, "/api/tasks/T-003?actor=Frank", { method: "DELETE", pin: TEST_PIN });
  assert.equal(delT.status, 200);
  const delTJson = await delT.json();
  assert.equal(delTJson.state.tasks.find((t) => t.id === "T-003"), undefined);
});

test("dynamic llms.txt, llms-full.txt, per-track llms-track/*.txt, health, and version endpoints", async () => {
  const env = makeEnv();
  await seedSnapshot(env);

  const health = await (await req(env, "/api/health")).json();
  assert.equal(health.ok, true);
  assert.equal(health.server_version, "2.3.0");

  const ver = await (await req(env, "/api/version")).json();
  assert.ok(ver.version.startsWith("v2:"));

  const llmsTxt = await (await req(env, "/llms.txt")).text();
  assert.match(llmsTxt, /llms-track\/backend-data\.txt/);

  const llmsFull = await (await req(env, "/llms-full.txt")).text();
  assert.match(llmsFull, /檔案重疊碰撞警告/);
  assert.match(llmsFull, /server\/clinical\/kb\.py/);

  const trackTxt = await (await req(env, "/llms-track/backend-data.txt")).text();
  assert.match(trackTxt, /後端 API 與資料庫/);
  assert.match(trackTxt, /T-001/);

  const unknownTrack = await req(env, "/llms-track/nonexistent.txt");
  assert.equal(unknownTrack.status, 404);
});

test("MCP 2.0 protocol: GET discovery, initialize, 11 tools, 6 resources, 3 prompts, and write gates", async () => {
  const env = makeEnv();
  await seedSnapshot(env);

  // GET /mcp discovery
  const disc = await (await req(env, "/mcp")).json();
  assert.equal(disc.tools_count, 11);
  assert.equal(disc.prompts_count, 3);

  const mcpCall = async (method, params = {}, pin = "") => {
    const res = await req(env, "/mcp", {
      method: "POST",
      bearer: pin,
      body: { jsonrpc: "2.0", id: 1, method, params },
    });
    assert.equal(res.status, 200);
    return res.json();
  };

  const init = await mcpCall("initialize");
  assert.equal(init.result.serverInfo.version, "2.3.0");
  assert.ok(init.result.capabilities.prompts);

  const toolsList = await mcpCall("tools/list");
  assert.equal(toolsList.result.tools.length, 11);

  const resList = await mcpCall("resources/list");
  assert.equal(resList.result.resources.length, 6);

  const trackRes = await mcpCall("resources/read", { uri: "smartmed://track/backend-data" });
  assert.match(trackRes.result.contents[0].text, /T-001/);

  const promptsList = await mcpCall("prompts/list");
  assert.equal(promptsList.result.prompts.length, 3);

  const checklist = await mcpCall("prompts/get", { name: "human_review_checklist", arguments: { task_id: "T-001" } });
  assert.match(checklist.result.messages[0].content.text, /人工驗收檢查表：T-001/);

  // get_db_schema tool
  const schemaOut = await mcpCall("tools/call", { name: "get_db_schema", arguments: { database: "drugs", keyword: "license_no" } });
  const schemaParsed = JSON.parse(schemaOut.result.content[0].text);
  assert.equal(schemaParsed[0].tables[0].name, "drugs");

  // check_file_conflicts tool
  const confOut = await mcpCall("tools/call", { name: "check_file_conflicts", arguments: { files: ["server/clinical/kb.py"] } });
  const confParsed = JSON.parse(confOut.result.content[0].text);
  assert.equal(confParsed.has_conflicts, true);
  assert.equal(confParsed.conflicts.length, 2);

  // submit_task_update rejects status='done' even with valid PIN
  const badDone = await mcpCall("tools/call", {
    name: "submit_task_update",
    arguments: { task_id: "T-001", status: "done" },
  }, TEST_PIN);
  assert.equal(badDone.result.isError, true);

  // claim_task + post_handoff with valid PIN
  const claimOut = await mcpCall("tools/call", {
    name: "claim_task",
    arguments: { task_id: "T-002", owner: "組員 B" },
  }, TEST_PIN);
  const claimParsed = JSON.parse(claimOut.result.content[0].text);
  assert.equal(claimParsed.ok, true);
  assert.equal(claimParsed.file_conflicts.length, 1);

  const handoffOut = await mcpCall("tools/call", {
    name: "post_handoff",
    arguments: {
      author: "組員 B (Cursor)",
      track: "backend-data",
      task_id: "T-002",
      summary: "完成健保碼解碼原型",
      changed_files: ["server/clinical/kb.py"],
      test_result: "23/23 OK",
    },
  }, TEST_PIN);
  assert.equal(JSON.parse(handoffOut.result.content[0].text).ok, true);

  const listH = await mcpCall("tools/call", { name: "list_handoffs", arguments: { task_id: "T-002" } });
  const handoffs = JSON.parse(listH.result.content[0].text);
  assert.equal(handoffs.length, 1);
  assert.equal(handoffs[0].task_id, "T-002");
});

test("graceful zero-downtime fallback when 0002_boost.sql has not been applied yet", async () => {
  const env = makeEnv({ applyBoostMigration: false });
  await seedSnapshot(env);

  // GET /api/state works without throwing even before migration 0002 is run
  const stateRes = await req(env, "/api/state");
  assert.equal(stateRes.status, 200);
  const state = await stateRes.json();
  assert.deepEqual(state.handoffs, []);

  // First write to /api/handoffs auto-creates missing boost tables seamlessly
  const hRes = await req(env, "/api/handoffs", {
    method: "POST",
    pin: TEST_PIN,
    body: { author: "Frank", summary: "自動初始化表測試" },
  });
  assert.equal(hRes.status, 201);
  const hJson = await hRes.json();
  assert.equal(hJson.state.handoffs.length, 1);
});

test("regression guards: MCP null params/notifications, AI cannot overwrite human-verified done, version tracks deletes, path normalization, track validation", async () => {
  const env = makeEnv();
  await seedSnapshot(env);

  // 1. MCP params: null returns clean JSON-RPC error (not 500)
  const nullParams = await req(env, "/mcp", {
    method: "POST",
    body: { jsonrpc: "2.0", id: 9, method: "tools/call", params: null },
  });
  assert.equal(nullParams.status, 200);
  const nullParamsJson = await nullParams.json();
  assert.equal(nullParamsJson.error.code, -32601);

  // 2. MCP non-object body returns 400 Invalid Request (-32600)
  const arrBody = await req(env, "/mcp", { method: "POST", rawBody: "[]" });
  assert.equal(arrBody.status, 400);
  assert.equal((await arrBody.json()).error.code, -32600);

  // 3. Any MCP notification without id returns 202 Accepted
  const notif = await req(env, "/mcp", {
    method: "POST",
    body: { jsonrpc: "2.0", method: "notifications/cancelled", params: { requestId: 1 } },
  });
  assert.equal(notif.status, 202);

  // 4. Human confirms T-001 -> AI MCP claim_task & submit_task_update MUST NOT wipe human verification
  const confirm = await req(env, "/api/tasks/T-001/verify", {
    method: "POST",
    pin: TEST_PIN,
    body: { action: "confirm", reviewer: "Frank" },
  });
  assert.equal(confirm.status, 200);

  const aiClaim = await req(env, "/mcp", {
    method: "POST",
    bearer: TEST_PIN,
    body: { jsonrpc: "2.0", id: 10, method: "tools/call", params: { name: "claim_task", arguments: { task_id: "T-001", owner: "AI" } } },
  });
  assert.equal((await aiClaim.json()).result.isError, true);

  const aiUpdate = await req(env, "/mcp", {
    method: "POST",
    bearer: TEST_PIN,
    body: { jsonrpc: "2.0", id: 11, method: "tools/call", params: { name: "submit_task_update", arguments: { task_id: "T-001", status: "in_progress" } } },
  });
  assert.equal((await aiUpdate.json()).result.isError, true);

  const afterAi = await (await req(env, "/api/state")).json();
  const t1 = afterAi.tasks.find((t) => t.id === "T-001");
  assert.equal(t1.status, "done");
  assert.equal(t1.human_verified, true);
  assert.equal(t1.verified_by, "Frank");

  // 5. POST /api/tasks rejects invalid track with 400
  const badTrack = await req(env, "/api/tasks", {
    method: "POST",
    pin: TEST_PIN,
    body: { title: "Invalid track task", track: "nonexistent-track" },
  });
  assert.equal(badTrack.status, 400);

  // 6. Windows backslash and ./ prefix path normalization in conflict radar
  const winTask = await req(env, "/api/tasks", {
    method: "POST",
    pin: TEST_PIN,
    body: { title: "Win path task", track: "backend-data", status: "in_progress", files: ["./server\\clinical\\kb.py"] },
  });
  assert.equal(winTask.status, 201);
  const confAfter = await (await req(env, "/api/conflicts")).json();
  assert.equal(confAfter.items.length, 1);
  assert.equal(confAfter.items[0].file, "server/clinical/kb.py");

  // 7. Version changes on DELETE /api/resources/:id, DELETE /api/handoffs/:id, and DELETE /api/decisions/:id
  const r1 = await (await req(env, "/api/resources", {
    method: "POST",
    pin: TEST_PIN,
    body: { category: "測試", title: "Temp Link", type: "link", url: "https://example.test" },
  })).json();
  const vBeforeResDel = (await (await req(env, "/api/version")).json()).version;
  await req(env, `/api/resources/${r1.id}?actor=Frank`, { method: "DELETE", pin: TEST_PIN });
  const vAfterResDel = (await (await req(env, "/api/version")).json()).version;
  assert.notEqual(vBeforeResDel, vAfterResDel);

  const d1 = await (await req(env, "/api/decisions", {
    method: "POST",
    pin: TEST_PIN,
    body: { title: "Temp ADR", summary: "Temp summary", proposed_by: "Frank" },
  })).json();
  const vBeforeDecDel = (await (await req(env, "/api/version")).json()).version;
  const delDec = await req(env, `/api/decisions/${d1.id}?actor=Frank`, { method: "DELETE", pin: TEST_PIN });
  assert.equal(delDec.status, 200);
  const vAfterDecDel = (await (await req(env, "/api/version")).json()).version;
  assert.notEqual(vBeforeDecDel, vAfterDecDel);
});

test("POST /api/git-event: auth, conflict detection, auto-handoff, dedup, and PR events", async () => {
  const env = makeEnv();
  await seedSnapshot(env);

  // Unauthenticated rejected
  const unauth = await req(env, "/api/git-event", {
    method: "POST",
    body: { event_type: "push", branch: "feat/x" },
  });
  assert.equal(unauth.status, 401);

  // Push touching server/clinical/kb.py triggers conflict detection and auto-handoff
  const pushRes = await req(env, "/api/git-event", {
    method: "POST",
    pin: TEST_PIN,
    body: {
      event_type: "push",
      actor: "teammate-b",
      branch: "feat/kb-fix",
      commit: "def5678",
      commit_msg: "fix brand lookup edge case",
      compare_url: "https://github.com/example/repo/compare/abc..def",
      changed_files: ["./server\\clinical\\kb.py"],
    },
  });
  assert.equal(pushRes.status, 201);
  const pushJson = await pushRes.json();
  assert.equal(pushJson.action, "git_push");
  assert.equal(pushJson.handoff_created, true);
  // Only T-001 (in_progress, owner 組員 B) is flagged; T-002 (pending_review) is ignored
  assert.equal(pushJson.conflicts.length, 1);
  assert.equal(pushJson.conflicts[0].task_id, "T-001");
  assert.equal(pushJson.state.handoffs.length, 1);
  assert.equal(pushJson.state.handoffs[0].track, "backend-data");
  assert.match(pushJson.state.handoffs[0].summary, /feat\/kb-fix@def5678/);

  // Same owner pushing their own in_progress task does NOT trigger a conflict alert
  const selfPushRes = await req(env, "/api/git-event", {
    method: "POST",
    pin: TEST_PIN,
    body: {
      event_type: "push",
      actor: "組員 B",
      branch: "feat/kb-self",
      commit: "bbb2222",
      commit_msg: "self update",
      changed_files: ["server/clinical/kb.py"],
    },
  });
  assert.equal(selfPushRes.status, 201);
  assert.equal((await selfPushRes.json()).conflicts.length, 0);

  // Same commit re-sent does NOT create duplicate handoff
  const dupRes = await req(env, "/api/git-event", {
    method: "POST",
    pin: TEST_PIN,
    body: {
      event_type: "push",
      actor: "teammate-b",
      branch: "feat/kb-fix",
      commit: "def5678",
      commit_msg: "fix brand lookup edge case",
      changed_files: ["server/clinical/kb.py"],
    },
  });
  assert.equal(dupRes.status, 201);
  const dupJson = await dupRes.json();
  assert.equal(dupJson.handoff_created, false);
  assert.equal(dupJson.state.handoffs.length, 2);

  // PR event logs pr_event with target_id PR #7
  const prRes = await req(env, "/api/git-event", {
    method: "POST",
    pin: TEST_PIN,
    body: {
      event_type: "pull_request",
      actor: "teammate-c",
      branch: "fix/android-nav",
      commit: "aaa1111",
      pr_number: "7",
      pr_action: "merged",
      pr_title: "fix Android back navigation",
      changed_files: ["App/app/src/main/java/com/example/smartmed/MainActivity.java"],
    },
  });
  assert.equal(prRes.status, 201);
  const prJson = await prRes.json();
  assert.equal(prJson.action, "pr_event");
  assert.equal(prJson.handoff_created, true);
  assert.equal(prJson.state.activity_logs[0].target_id, "PR #7");
  assert.equal(prJson.state.handoffs[0].track, "android-app");
});

test("Discord webhook notifications: embed content, SSRF guard, graceful failure, silent_notify, and test endpoint", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  let mockStatus = 204;
  let shouldThrow = false;
  globalThis.fetch = async (url, init) => {
    calls.push({ url, body: JSON.parse(init.body) });
    if (shouldThrow) throw new Error("network down");
    return new Response(mockStatus === 204 ? null : "", { status: mockStatus });
  };

  try {
    // 1. Invalid URL rejected -> health reports false, test endpoint returns 400, no fetch fired
    const badEnv = { ...makeEnv(), DISCORD_WEBHOOK_URL: "https://evil.example.com/api/webhooks/1/2", __AWAIT_WEBHOOK_FOR_TEST: true };
    await seedSnapshot(badEnv);
    const badHealth = await (await req(badEnv, "/api/health")).json();
    assert.equal(badHealth.server_version, "2.3.0");
    assert.equal(badHealth.discord_configured, false);
    const badTest = await req(badEnv, "/api/integrations/discord/test", { method: "POST", pin: TEST_PIN });
    assert.equal(badTest.status, 400);
    assert.equal(calls.length, 0);

    // 2. Valid Discord webhook fires embed for git_push (with files + conflicts) and human_confirm
    const okEnv = {
      ...makeEnv(),
      DISCORD_WEBHOOK_URL: "https://discord.com/api/webhooks/123456789/abcdef-token",
      __AWAIT_WEBHOOK_FOR_TEST: true,
    };
    await seedSnapshot(okEnv);
    // seedSnapshot above sends sync_snapshot without silent_notify -> 1 call
    assert.equal(calls.length, 1);

    const okHealth = await (await req(okEnv, "/api/health")).json();
    assert.equal(okHealth.discord_configured, true);
    assert.equal(okHealth.discord_webhook_url, undefined);

    // Public avatar endpoint serves valid PNG for Discord webhook
    const avatarRes = await req(okEnv, "/brand/avatar.png");
    assert.equal(avatarRes.status, 200);
    assert.equal(avatarRes.headers.get("content-type"), "image/png");
    const avatarBytes = new Uint8Array(await avatarRes.arrayBuffer());
    assert.ok(avatarBytes.length > 500);
    assert.equal(avatarBytes[0], 0x89);
    assert.equal(avatarBytes[1], 0x50);
    assert.equal(avatarBytes[2], 0x4e);
    assert.equal(avatarBytes[3], 0x47);
    assert.match(calls[0].body.avatar_url, /\/brand\/avatar\.png(\?v=[a-z0-9_-]+)?$/);
    assert.match(calls[0].body.embeds[0].footer.icon_url, /\/brand\/avatar\.png(\?v=[a-z0-9_-]+)?$/);

    // silent_notify suppresses webhook on sync-snapshot
    const beforeSilent = calls.length;
    await req(okEnv, "/api/sync-snapshot", {
      method: "POST",
      pin: TEST_PIN,
      body: { silent_notify: true, routes: [], tasks: [] },
    });
    assert.equal(calls.length, beforeSilent);

    // git_push includes rich details: branch/commit, track, diff_stat, commits, files, conflicts, links
    await req(okEnv, "/api/git-event", {
      method: "POST",
      pin: TEST_PIN,
      body: {
        event_type: "push",
        actor: "Frank",
        branch: "main",
        commit: "abc9999",
        commit_msg: "update kb",
        compare_url: "https://github.com/example/repo/compare/1..2",
        changed_files: ["server/clinical/kb.py"],
        diff_stat: "1 file changed, 12 insertions(+), 3 deletions(-)",
        commits: ["abc9999|Frank|update kb brand lookup"],
      },
    });
    const pushEmbed = calls[calls.length - 1].body.embeds[0];
    assert.match(pushEmbed.title, /Git 推送｜main/);
    assert.equal(pushEmbed.url, "https://github.com/example/repo/compare/1..2");
    assert.ok(pushEmbed.fields.some((f) => f.name.includes("受影響軌道")));
    const zhField = pushEmbed.fields.find((f) => f.name === "📝 這次大概改了什麼");
    assert.ok(zhField);
    assert.match(zhField.value, /後端與臨床／視覺核心/);
    assert.match(zhField.value, /臨床安全與交互作用引擎/);
    const scaleField = pushEmbed.fields.find((f) => f.name === "變更規模");
    assert.ok(scaleField);
    assert.equal(scaleField.value, "1 個檔案異動（+12 行 / -3 行）");
    assert.ok(pushEmbed.fields.some((f) => f.name.includes("Commit 清單")));
    assert.ok(pushEmbed.fields.some((f) => f.name.includes("異動檔案")));
    assert.ok(pushEmbed.fields.some((f) => f.name.includes("檔案碰撞提醒")));
    assert.ok(pushEmbed.fields.some((f) => f.name.includes("快捷連結")));

    // multi-module feat push generates detailed Chinese plain-language summary
    await req(okEnv, "/api/git-event", {
      method: "POST",
      pin: TEST_PIN,
      body: {
        event_type: "push",
        actor: "Frank",
        branch: "main",
        commit: "d535168",
        commit_msg: "feat(smartmed): add clinical A4 print summary, caregiver webhooks, QR pairing",
        changed_files: [
          "App/app/src/main/java/com/example/smartmed/widget/SmartMedWidgetProvider.java",
          "server/web/app.js",
          "server/notifications.py",
          "server/qr_code.py",
          "server/Dockerfile",
          "docs/api.md",
          "tests/test_boost_features.py",
        ],
        diff_stat: "51 files changed, 4661 insertions(+), 207 deletions(-)",
      },
    });
    const multiEmbed = calls[calls.length - 1].body.embeds[0];
    const multiZh = multiEmbed.fields.find((f) => f.name === "📝 這次大概改了什麼");
    assert.ok(multiZh);
    for (const token of [
      "新增功能",
      "Android 長輩端 App",
      "桌面小工具",
      "家屬網頁戰情室",
      "家屬主動通知",
      "QR Code 配對",
      "Docker 容器部署設定",
      "API 參考手冊",
    ]) {
      assert.ok(multiZh.value.includes(token), `expected multiZh to include ${token}, got: ${multiZh.value}`);
    }
    assert.equal(multiEmbed.fields.find((f) => f.name === "變更規模").value, "51 個檔案異動（+4,661 行 / -207 行）");

    // explicit zh_summary overrides auto-generated summary
    await req(okEnv, "/api/git-event", {
      method: "POST",
      pin: TEST_PIN,
      body: {
        event_type: "push",
        actor: "Frank",
        branch: "main",
        commit: "ovr0001",
        commit_msg: "chore: manual summary check",
        zh_summary: "這是一段自訂的中文改動白話摘要。",
        changed_files: ["README.md"],
        diff_stat: "1 file changed, 2 deletions(-)",
      },
    });
    const ovrEmbed = calls[calls.length - 1].body.embeds[0];
    assert.equal(ovrEmbed.fields.find((f) => f.name === "📝 這次大概改了什麼").value, "這是一段自訂的中文改動白話摘要。");
    assert.equal(ovrEmbed.fields.find((f) => f.name === "變更規模").value, "1 個檔案異動（-2 行）");

    // pr_event also includes Chinese summary field
    await req(okEnv, "/api/git-event", {
      method: "POST",
      pin: TEST_PIN,
      body: {
        event_type: "pull_request",
        actor: "Frank",
        branch: "feat/demo",
        pr_number: "12",
        pr_action: "opened",
        pr_title: "fix(app): fix widget height",
        changed_files: ["App/app/src/main/java/com/example/smartmed/widget/SmartMedWidgetProvider.java"],
        diff_stat: "1 file changed, 4 insertions(+)",
      },
    });
    const prEmbed = calls[calls.length - 1].body.embeds[0];
    const prZh = prEmbed.fields.find((f) => f.name === "📝 這次大概改了什麼");
    assert.ok(prZh);
    assert.match(prZh.value, /修復問題/);
    assert.match(prZh.value, /桌面小工具/);
    assert.equal(prEmbed.fields.find((f) => f.name === "變更規模").value, "1 個檔案異動（+4 行）");

    // human_confirm sends rich green embed with task title, status transition, progress summary
    await req(okEnv, "/api/tasks/T-001/verify", {
      method: "POST",
      pin: TEST_PIN,
      body: { action: "confirm", reviewer: "王品翔" },
    });
    const confirmEmbed = calls[calls.length - 1].body.embeds[0];
    assert.match(confirmEmbed.title, /人工驗收/);
    assert.equal(confirmEmbed.color, 0x16a34a);
    assert.ok(confirmEmbed.fields.some((f) => f.name === "任務標題"));
    assert.ok(confirmEmbed.fields.some((f) => f.name === "狀態變更"));
    assert.ok(confirmEmbed.fields.some((f) => f.name === "全組進度"));

    // post_handoff sends test_result, next_steps, and blockers
    await req(okEnv, "/api/handoffs", {
      method: "POST",
      pin: TEST_PIN,
      body: {
        author: "Frank",
        track: "backend-data",
        task_id: "T-002",
        summary: "完成資料庫連線重構與測試",
        changed_files: ["server/db.py"],
        test_result: "45/45 OK",
        next_steps: "請組員確認 Android 端同步",
        blockers: "待重建 drugs.db",
      },
    });
    const handoffEmbed = calls[calls.length - 1].body.embeds[0];
    assert.match(handoffEmbed.title, /交接紀錄/);
    assert.ok(handoffEmbed.fields.some((f) => f.name === "測試結果" && f.value === "45/45 OK"));
    assert.ok(handoffEmbed.fields.some((f) => f.name === "下一步"));
    assert.ok(handoffEmbed.fields.some((f) => f.name === "卡點"));

    // Test endpoint succeeds
    const testOk = await req(okEnv, "/api/integrations/discord/test", { method: "POST", pin: TEST_PIN, body: { actor: "Frank" } });
    assert.equal(testOk.status, 200);
    assert.equal((await testOk.json()).ok, true);

    // 3. Webhook 500 or thrown network error MUST NOT fail primary API call
    mockStatus = 500;
    const res500 = await req(okEnv, "/api/tasks", { method: "POST", pin: TEST_PIN, body: { title: "Survives 500" } });
    assert.equal(res500.status, 201);

    shouldThrow = true;
    const resThrow = await req(okEnv, "/api/tasks", { method: "POST", pin: TEST_PIN, body: { title: "Survives throw" } });
    assert.equal(resThrow.status, 201);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("HttpOnly session cookie auth: login sets cookie, authorizes writes, logout clears cookie, tampered & CSRF rejected", async () => {
  const env = makeEnv();
  await seedSnapshot(env);

  // Initially locked
  const s0 = await (await req(env, "/api/auth/session")).json();
  assert.equal(s0.unlocked, false);

  // Login via header PIN sets HttpOnly; SameSite=Lax; Secure cookie
  const loginRes = await req(env, "/api/auth/check", { method: "POST", pin: TEST_PIN });
  assert.equal(loginRes.status, 200);
  const setCookie = loginRes.headers.get("Set-Cookie") || "";
  assert.match(setCookie, /^smartmed_hub_session=v1\.\d+\.[0-9a-f]{64};/);
  assert.match(setCookie, /HttpOnly/);
  assert.match(setCookie, /SameSite=Lax/);
  assert.match(setCookie, /Secure/);
  const cookiePair = setCookie.split(";")[0];

  // Helper with Cookie header
  const reqCookie = (pathname, { method = "GET", body = null, cookie = cookiePair, origin = "" } = {}) => {
    const headers = {};
    if (body !== null) headers["Content-Type"] = "application/json";
    if (cookie) headers["Cookie"] = cookie;
    if (origin) headers["Origin"] = origin;
    return worker.fetch(new Request(`https://hub.example.test${pathname}`, {
      method,
      headers,
      body: body !== null ? JSON.stringify(body) : undefined,
    }), env);
  };

  // Session reports unlocked
  const s1 = await (await reqCookie("/api/auth/session")).json();
  assert.equal(s1.unlocked, true);

  // Same-origin write with cookie succeeds (no X-Team-Pin header!)
  const createOk = await reqCookie("/api/tasks", {
    method: "POST",
    origin: "https://hub.example.test",
    body: { title: "Cookie auth task", track: "backend-data" },
  });
  assert.equal(createOk.status, 201);

  // Cross-origin CSRF write with cookie MUST be rejected (401)
  const csrfRes = await reqCookie("/api/tasks", {
    method: "POST",
    origin: "https://evil.example.com",
    body: { title: "CSRF task", track: "backend-data" },
  });
  assert.equal(csrfRes.status, 401);

  // Tampered cookie signature rejected (401)
  const tampered = cookiePair.slice(0, -1) + (cookiePair.endsWith("0") ? "1" : "0");
  const tamperRes = await reqCookie("/api/tasks", {
    method: "POST",
    cookie: tampered,
    body: { title: "Tampered task", track: "backend-data" },
  });
  assert.equal(tamperRes.status, 401);

  // Logout clears cookie with Max-Age=0
  const logoutRes = await reqCookie("/api/auth/logout", { method: "POST" });
  assert.equal(logoutRes.status, 200);
  const clearHdr = logoutRes.headers.get("Set-Cookie") || "";
  assert.match(clearHdr, /Max-Age=0/);
  assert.match(clearHdr, /HttpOnly/);
});

test("bug reports D1 persistence: ingest key auth, Discord embed, resolve with TEAM_PIN", async () => {
  const originalFetch = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, body: JSON.parse(init.body) });
    return new Response(null, { status: 204 });
  };
  try {
    const env = {
      ...makeEnv(),
      BUG_INGEST_KEY: "ingest-secret-xyz",
      DISCORD_WEBHOOK_URL: "https://discord.com/api/webhooks/123456789/abcdef-token",
      __AWAIT_WEBHOOK_FOR_TEST: true,
    };
    await seedSnapshot(env);
    calls.length = 0;

    // 1. Unauthorized POST rejected
    const bad = await worker.fetch(new Request("https://hub.example.test/api/bug-reports", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Bug-Ingest-Key": "wrong" },
      body: JSON.stringify({ description: "nope" }),
    }), env);
    assert.equal(bad.status, 401);

    // 2. Valid POST with X-Bug-Ingest-Key persists to D1 & pushes Discord embed
    const ok = await worker.fetch(new Request("https://hub.example.test/api/bug-reports", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Bug-Ingest-Key": "ingest-secret-xyz" },
      body: JSON.stringify({
        reporter_name: "林宥良",
        category: "ui",
        screen_name: "SettingsFamilyActivity",
        description: "回報測試",
        app_version: "2.0.1",
        device_model: "samsung SM-S9280",
        android_sdk: "17",
      }),
    }), env);
    assert.equal(ok.status, 201);
    const created = await ok.json();
    assert.equal(created.ok, true);
    assert.equal(created.report.status, "open");
    assert.equal(calls.length, 1);
    assert.match(calls[0].body.embeds[0].title, /測試錯誤回報 #1/);

    // 3. Ingest key CANNOT resolve bug reports (requires TEAM_PIN)
    const forbidResolve = await worker.fetch(new Request(`https://hub.example.test/api/bug-reports/${created.report.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json", "X-Bug-Ingest-Key": "ingest-secret-xyz" },
      body: JSON.stringify({ status: "resolved", resolved_by: "attacker" }),
    }), env);
    assert.equal(forbidResolve.status, 401);

    // 4. Human TEAM_PIN marks report resolved & pushes green Discord embed
    const resolveRes = await req(env, `/api/bug-reports/${created.report.id}`, {
      method: "PATCH",
      pin: TEST_PIN,
      body: { status: "resolved", resolved_by: "Frank", resolved_note: "已修正 notifications.py 引號" },
    });
    assert.equal(resolveRes.status, 200);
    const resolvedJson = await resolveRes.json();
    assert.equal(resolvedJson.report.status, "resolved");
    assert.equal(resolvedJson.report.resolved_by, "Frank");
    assert.equal(resolvedJson.state.metrics.open_bugs_count, 0);
    assert.match(calls[calls.length - 1].body.embeds[0].title, /已修正 #1/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
