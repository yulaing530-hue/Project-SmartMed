const SERVER_VERSION = "2.3.0";
const SESSION_COOKIE_NAME = "smartmed_hub_session";
const SESSION_TTL_SEC = 7 * 24 * 60 * 60;

// G5-B C3 SmartMed Discord avatar (256x256 palette PNG, #F4EDE0 background)
const DISCORD_AVATAR_PNG_BASE64 =
  "iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAMAAABrrFhUAAAAwFBMVEX////+//7+/v79/f38/f38/Pz/+e75+/X/9+r39+r+9uj68+f08OX07eDu7eb07ODz7N/z697z6t7z6t3y7N/y69/y697s6uHp5dvRyr/kubHHuJ7eoJ27vqqhraaiqadhlntMjm4+jmg9jmi+eXZhbGR6VE9ATkcwZ00mNjAjNC4jMy0TVTQQUjEPUjASPim5LDK5KzG4KjC5KS+4KTC4KS+4KC62Iyq0HSQxKSYZKyQWKCMUJiASJR8RIx0PIhxRCG+CAAALz0lEQVR42u2deXeiShOHWxAVlbjNOOB1IYkcgkSDzhv1gMv3/1ZvNZrcbLI00KC36o9kcs4c8fd0dVNdXRRE+Y8bQQAIAAEgAASAABAAAkAACAABIAAEgAAQAAJAAAgAASAABIAAEAACQAAIAAEgAASAABAAAkAACAABIAAEgAAQAAJAAAgAASAABIAAEAACQAAIAAEggG/W6vR63Q5H6/Z6nVZRALS6naacgzU73VYBALR6iiyrg+GUsw0HqiwrvVbeALqK3BtOnc2Wu22c6bAnwxfIFUAP5DvwZVYOd1sBdAcQ9HIE0GrLAweGYrl6zcFWS3A8ZyC3W3kBaCnycLNxclF/ZuBsNkNZaeUDoKU0p9vV8jVXW66202YSAkkAyNNtnsP/5gTbqZwLgJ483DqvBTBnO0ywEjID6MqDzSpk/Fep+EfoVV43A7mbgwc4m+D5v3TW61XSObJyXtdrJ+RCG4e/B4RPAAgPHGe9XSdaJZfwAQ79pMwmAUngAIGDu4RbdLehTlebBASWm9VUbXQh2Aj8kFUCFyAZOQCszRKhpoaAChGm+h8iTcOuxuwCjAA6jWngoCy3U5FIgiBKZLBldoHldkAkURAkIk43IZeTOzwBtJqqs14FDgl8dTp2gkgc1kkAixsRBd8DAGOQC6zWjtpscQTQoffAwC+07IJ0aiKZsoYLMI3I+UOE7jIQ+AruhB2OAMKWABiRJhHOAIbsAIZnAAJphnkc6yLACmBaNABTrgC6RQTQRQAIABdBfh4wDAxvAEDrDYCQBIDwBqAVDGAJALp844B1SBCrphsHqCEB9ZpvHBC6F6Le60eColhh3gzAVqAiiqdIMGTKse+GiJLVKtgD8fTrT9nzRtQFTp+iZrUGMm+GQmJhGscP6NhVh9sk2+HtsEo/ZRCyn2CPhJmnQDtkOwgENtMhnBltE6WEVluHfsomWD84QKPNOSFCXSAkUfW/0wFWwoynf+j2GpYTY3YA9oxQRw6d3Et6gJU87e2EpAT9FaDDPSlKUwKbYqTFN8zJgERZYZgEf9fL/PUv13/ZJ0Cik6EeREP5+4CzgRiol8/haI+eDed7OAYHY04i/cmOx3uy5kDefpWf/PXW0ZJVCJCE9REdqI/YLHOoEIDqgCWUBwxbCSskElaIdBRZndISkTUc4fG01zUtEJmqstJRcq0RavWasgoBn/N3w9X+OhAiqnIzcZVU8jI5ikBW1AFnU6E4Lbn8dAolW92uwr1SsKl00ygTTK1UttXhbC2lcLXCbY6mFKtWuN3v9xXOBpdsFwNAu/+rUavUlX6Po/WVeqXW+JUCA5JYvlJpaGPdMDmboY+1RkVJjCAhAJCvTgxrt995Llfz4JKWMVEBQZ4A+rXexNx79syyrBlXoxe0vb056dX6uQFotysj8+DOLNvdH/i6gLc77F3bmrkHc1RJdFMgSdy/obvubGbvXdOYjDSuNpoYpre3ZzPX1RtJpgE7gH5TMY42yLcNzc9d87aqZsDFZ/bRUJp9/gDA7YwDDP/O0OjRjSSVRY5WhgvCZTVjB05wMPyvwxtAg+p3Z2N6diPk4QECPXeawFcAAg3uAPqVyRH0WxopiyQ3E8tEs4DAcVLp8wXQr2uuDfrV0xFofiYRFQjYrlbv8/WApunNbFvLWz8loNn2zDObXD0AJsAept4kf/2UwAQWo/2EMSBi9QDTtTyDSKX8AZQkYngz1+TpAf3ayLVtTyuCA/iTwLNtd8TmAowAjL21M4hICmEiuIC1N/gBaCsqzIDDuBgOQF1gfLBcU2WKhgjbPdC2betPah4glKUyBJJl+CUwecAfC74Q252QCUBtsrM8U0gp/iuXL/8VEaBgetaO7T7ABKCi762Dkc4MoGH0HaSU7sEgyXPnP2IQew4YB2uvV/h5AKyBx1SCAAHGW9OfFy8vLwv/x7MOe6u4EwFCgSPrKsgIYGelEgXBWGv3i5fF/Plsc/jjQSMxVxcaC8FdiR+AekoAyqSqL0D9fPFu/h96lZQZANSvDUCZqE8v8+fFF3uevzypsQhcKQDYyD0vvsn3ESyetTgErhMARLAX9PsE1BjrwFUCCNJPCTxVo8cZ1wggWD8QeNGjT4IrBBCmnxIYRSZwfQDC9S/miydJuFUAEfSfXEC6TQDlKPrhP9xHvRFcGQAxkn6KQCXCDQKAB6Ai6n+JmnK5LgBlor9E0e/fCW8QQIlIT4t5JACwCAj/ZQD0RkhKtzcFpKhTAABUo7nAdQEQhLunSIvgrQIATX8iEbjVKUDvA5EIzBcPpVtaBCH/WSqXYhCIviG8CgDCx1+RCNxWICSSu7Guj6UYBOaLqFmhKwAA+c/7RzDI94oRCcTYDxcfgK//ASwGgegzoPgAQP+Drz8Ggfni+Y7ciAe8j38cAtQBbiQl9mH8oxOgaWHxNlJin8Y/KgHYLWk3khX+Mv7RCMznMSZAsQH8oD+cgK9fuomjMfEn/WEE4uovMADY+N3/oD+YQEz/LzIAQajqP+oPIhB7/AGAUFQAZHxB/2UCDPpPJTIFBAALwEX9lwiw6IeNlunOCghAEPQAAD8SYNW/t60jxyqxaADgBChI/3cCcygQYtO/m812ptpsFw3AOBjAFwJQKLdIor/BrVY4GoASqd6HAPhE4E5/fn4akTJf/RkCKIfNgM8E4Ofdn7gFgsn1ZwpgHA7gAwFaNMp9/LMEIEYC4BN4S5gKpbj59cT6M10D9CgAPhIIvKdK3zKEp/G39yf9hZsCJCIASiC8Iu7HteGPuYcn5s7jX7taAA+P49C1TyTVsfG9SQN9dM89/1u/1ilwmgSlkGAfntPff3tA36YPiszo0/Se5x5HBasWj7gIUgD3IQBEMtm50KXgWxeBs1EMM3dUsL1AOToAPXgNgJgaHhL3LNO4YBY8xLfX67+vMBA6AdAC1wDIKsBmzzX+uWAD3ab6a+2CrQECubuPdh8cBd8GYQE4wGOqg0sADI/qr/wqGgBQFWkVfAyL/+GRKNjt/hOsv8baTydDANHmQKh+AGl4rhky/v22Urw4oCSFu8BjlP2f6V5cARKOf9YpsVAXiKQ/AEDS8c84KSqGrQLR9F8GkHj8M0+Ly4E3goj6LwJIPv7ZH4yoj4+J9V8CkIb+rI/G6J3g0tFIZP0XAJz1/24rBQbw/XD8X/3Rz79/BJDK+HM5Hr/TvzsBlEvFeDj0JwAp6edQIEEfkP6C4PHxHgrmouc/fwCQln4eJTKQ6auO9McPpo/vCInxiPx3AOnM/0SPz8fpH0DHWh1BoaTfJGGkgu+X4+Q/vwFITz+nBgql03Svgp0WhngdEr4CSM3/k7TQ2BvxkvjCW9M1MX73tS8A0tTP3EQFWjfF7yFTAmOpr/8MIEX/ZwXQoG10bJVwaqQkfALg65+kpZ+1mRptpMSrlZrwyQPSHX/WVlp0EfBMSShx6RN1Z9me8Xn8++1ce4uf2inuRzxcgJ5/edYbgNT1s75vsGHQZbCafTNRv/5l9uYB6etnXQNqI2gnfdAzd4Gz/jOADPSz9xQ14Hvtsp4Eb/pPAN7Wf0UpAICGduplSiQhc/3QvpoCyGL8k7TVHe/gZNYekeyc4KQf6h9MF85FstHP3li5X9MP1DfhZJdIYilL/SoFoJ/1K0pBALTalMDMhvbu1AVor+uU7V1/wzwdhKcZ/6TQXL0NBHbQ1dndmRO1nIEHvOuHuNN2M9KfpL0+EBhbe7/Jvw399VO3d/3Qwzer8U/4hol+RTO8nW3RNywcj4eUDYLNc/0XnI4nPf/I6hUbjfrIcOFdD/SVF2nbzHqrfwMAWelP+pKV3/1aQ9NNe7ff79I273iuf6vpRy8r/cnfM9T/Va/0tYlupG/6e/3jaFRvZ6M/jTdNwVum4E1LtVo9bau9vzmjVv+tKIUF4M+ETKz9gXGxAVyxIQAEgAAQAAJAAAgAASAABIAAEAACQAAIAAEgAASAABAAAkAACAABIAAEgAAQAAJAAAgAASAABIAAEAACQAAIAAEgAASAABAAAkAACAABIIBbs/8D1ehsuiSj2hkAAAAASUVORK5CYII=";

let cachedAvatarBytes = null;
function getDiscordAvatarBytes() {
  if (!cachedAvatarBytes) {
    const bin = atob(DISCORD_AVATAR_PNG_BASE64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    cachedAvatarBytes = bytes;
  }
  return cachedAvatarBytes;
}

const TRACK_LABELS = {
  "ai-vision": "AI 與辨識核心",
  "backend-data": "後端 API 與資料庫",
  "web-clinical": "家屬 Web 與臨床規則",
  "android-app": "Android 長輩端 App",
  all: "全專案／跨軌道",
};

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, X-Team-Pin, X-Bug-Ingest-Key, Authorization, Mcp-Session-Id",
  "Cache-Control": "no-cache, max-age=0",
};

const ALLOWED_STATUSES = new Set(["todo", "in_progress", "pending_review", "blocked"]);
const ALLOWED_PRIORITIES = new Set(["P0", "P1", "P2"]);
const ALLOWED_RESOURCE_TYPES = new Set(["link", "command", "path"]);
const ALLOWED_TRACKS = new Set(["ai-vision", "backend-data", "web-clinical", "android-app"]);

const STATUS_LABELS = {
  done: "已人工確認完成",
  pending_review: "待人工確認",
  in_progress: "進行中",
  todo: "待開始",
  blocked: "受阻",
};

function taipeiNow() {
  const ms = Date.now() + 8 * 60 * 60 * 1000;
  const d = new Date(ms);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
}

function taipeiNowFull() {
  return `${taipeiNow()} +08:00`;
}

function jsonRes(data, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...CORS_HEADERS,
      ...extraHeaders,
    },
  });
}

function textRes(body, contentType = "text/plain; charset=utf-8", status = 200) {
  return new Response(body, {
    status,
    headers: {
      "Content-Type": contentType,
      ...CORS_HEADERS,
    },
  });
}

function extractPin(request) {
  const hdr = request.headers.get("X-Team-Pin");
  if (hdr && hdr.trim()) return hdr.trim();
  const auth = request.headers.get("Authorization") || "";
  if (auth.toLowerCase().startsWith("bearer ")) {
    const token = auth.slice(7).trim();
    if (token) return token;
  }
  return "";
}

function timingSafeBytesEqual(aBuf, bBuf) {
  if (typeof crypto.subtle.timingSafeEqual === "function") {
    return crypto.subtle.timingSafeEqual(aBuf, bBuf);
  }
  const a = new Uint8Array(aBuf);
  const b = new Uint8Array(bBuf);
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a[i] ^ b[i];
  return diff === 0;
}

function getCookieValue(request, name) {
  const cookieHeader = request.headers.get("Cookie") || "";
  if (!cookieHeader) return "";
  const parts = cookieHeader.split(";");
  for (const part of parts) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    const k = part.slice(0, idx).trim();
    if (k === name) return part.slice(idx + 1).trim();
  }
  return "";
}

function bytesToHex(buf) {
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function hexToBytes(hex) {
  if (typeof hex !== "string" || hex.length === 0 || hex.length % 2 !== 0 || !/^[0-9a-f]+$/i.test(hex)) {
    return null;
  }
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) {
    out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  }
  return out;
}

async function importSessionKey(pin) {
  const encoder = new TextEncoder();
  return crypto.subtle.importKey(
    "raw",
    encoder.encode(`smartmed-hub-session:${pin}`),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign", "verify"]
  );
}

async function createSessionToken(pin, ttlSec = SESSION_TTL_SEC) {
  const exp = Math.floor(Date.now() / 1000) + ttlSec;
  const payload = `v1.${exp}`;
  const key = await importSessionKey(pin);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(payload));
  return `${payload}.${bytesToHex(sig)}`;
}

async function verifySessionCookie(request, env) {
  const expected = typeof env.TEAM_PIN === "string" ? env.TEAM_PIN : "";
  if (!expected) return false;
  const token = getCookieValue(request, SESSION_COOKIE_NAME);
  if (!token) return false;
  const parts = token.split(".");
  if (parts.length !== 3 || parts[0] !== "v1") return false;
  if (!/^\d+$/.test(parts[1])) return false;
  const exp = Number(parts[1]);
  const nowSec = Math.floor(Date.now() / 1000);
  if (!Number.isFinite(exp) || exp <= nowSec || exp > nowSec + SESSION_TTL_SEC + 300) {
    return false;
  }
  const sigBytes = hexToBytes(parts[2]);
  if (!sigBytes || sigBytes.byteLength !== 32) return false;
  const payload = `${parts[0]}.${parts[1]}`;
  const key = await importSessionKey(expected);
  return crypto.subtle.verify("HMAC", key, sigBytes, new TextEncoder().encode(payload));
}

function buildSessionCookieHeader(token, isHttps) {
  const secure = isHttps ? "; Secure" : "";
  return `${SESSION_COOKIE_NAME}=${token}; Path=/; Max-Age=${SESSION_TTL_SEC}; HttpOnly; SameSite=Lax${secure}`;
}

function buildClearSessionCookieHeader(isHttps) {
  const secure = isHttps ? "; Secure" : "";
  return `${SESSION_COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax${secure}`;
}

async function verifyHeaderPinOnly(request, env) {
  const expected = typeof env.TEAM_PIN === "string" ? env.TEAM_PIN : "";
  if (!expected) return false;
  const provided = extractPin(request);
  if (!provided) return false;
  const encoder = new TextEncoder();
  const [providedHash, expectedHash] = await Promise.all([
    crypto.subtle.digest("SHA-256", encoder.encode(provided)),
    crypto.subtle.digest("SHA-256", encoder.encode(expected)),
  ]);
  return timingSafeBytesEqual(providedHash, expectedHash);
}

async function verifyPin(request, env) {
  if (extractPin(request)) {
    return await verifyHeaderPinOnly(request, env);
  }
  const cookieOk = await verifySessionCookie(request, env);
  if (!cookieOk) return false;
  const originHeader = request.headers.get("Origin");
  if (originHeader) {
    const expectedOrigin = new URL(request.url).origin;
    if (originHeader !== expectedOrigin) return false;
  }
  return true;
}

async function verifyBugIngest(request, env) {
  if (await verifyPin(request, env)) {
    return true;
  }
  const expected = typeof env.BUG_INGEST_KEY === "string" ? env.BUG_INGEST_KEY.trim() : "";
  const provided = String(request.headers.get("X-Bug-Ingest-Key") || "").trim();
  if (!expected || !provided) return false;
  const encoder = new TextEncoder();
  const [providedHash, expectedHash] = await Promise.all([
    crypto.subtle.digest("SHA-256", encoder.encode(provided)),
    crypto.subtle.digest("SHA-256", encoder.encode(expected)),
  ]);
  return timingSafeBytesEqual(providedHash, expectedHash);
}

const BUG_CATEGORY_LABELS = {
  crash: "系統閃退",
  ocr: "藥單辨識錯誤",
  pill_verify: "藥丸核對異常",
  ui: "畫面排版異常",
  network: "連線或同步問題",
  other: "其他建議",
};

function rowToBugReport(r) {
  return {
    id: Number(r.id),
    source_report_id: Number(r.source_report_id || 0),
    device_id: r.device_id || "",
    reporter_name: r.reporter_name || "",
    category: r.category || "other",
    screen_name: r.screen_name || "",
    description: r.description || "",
    app_version: r.app_version || "",
    device_model: r.device_model || "",
    android_sdk: r.android_sdk || "",
    server_url: r.server_url || "",
    log_excerpt: r.log_excerpt || "",
    status: r.status === "resolved" ? "resolved" : "open",
    resolved_by: r.resolved_by || "",
    resolved_note: r.resolved_note || "",
    resolved_at: r.resolved_at || "",
    created_at: r.created_at || "",
  };
}

function safeJsonParse(raw, fallback) {
  try {
    return JSON.parse(raw);
  } catch {
    return fallback;
  }
}

function isSafeHttpUrl(raw) {
  if (typeof raw !== "string" || !raw.trim()) return false;
  try {
    const parsed = new URL(raw.trim());
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

function normalizeFilePath(raw) {
  let s = String(raw || "").trim().replace(/\\/g, "/");
  s = s.replace(/\/+/g, "/");
  while (s.startsWith("./")) s = s.slice(2);
  if (s.length > 1 && s.endsWith("/")) s = s.slice(0, -1);
  return s;
}

function normalizeFilesList(input) {
  const rawList = Array.isArray(input)
    ? input
    : (typeof input === "string" ? input.split(",") : []);
  const seen = new Set();
  const out = [];
  for (const item of rawList) {
    const f = normalizeFilePath(item);
    if (!f) continue;
    const key = f.toLowerCase();
    if (!seen.has(key)) {
      seen.add(key);
      out.push(f);
    }
    if (out.length >= 30) break;
  }
  return out;
}

function rowToTask(row) {
  const verified = Boolean(row.human_verified) && row.status === "done";
  const status = row.status === "done" && !verified ? "pending_review" : row.status;
  return {
    id: row.id,
    title: row.title,
    track: row.track,
    owner: row.owner || "待認領",
    status,
    human_verified: verified,
    verified_by: verified ? (row.verified_by || "") : "",
    verified_at: verified ? (row.verified_at || "") : "",
    priority: row.priority || "P1",
    files: safeJsonParse(row.files_json, []),
    acceptance: row.acceptance || "",
    notes: row.notes || "",
    updated_at: row.updated_at || "",
  };
}

function rowToHandoff(row) {
  return {
    id: row.id,
    author: row.author || "組員",
    track: row.track || "all",
    task_id: row.task_id || "",
    summary: row.summary || "",
    changed_files: safeJsonParse(row.changed_files_json, []),
    test_result: row.test_result || "",
    next_steps: row.next_steps || "",
    blockers: row.blockers || "",
    created_at: row.created_at || "",
  };
}

function rowToResource(row) {
  return {
    id: row.id,
    cloud_id: row.id,
    category: row.category || "團隊補充",
    title: row.title || "",
    type: row.type || "link",
    url: row.url || "",
    value: row.value || "",
    desc: row.desc || "",
    added_by: row.added_by || "組員",
    created_at: row.created_at || "",
    editable: true,
  };
}

function rowToDecision(row) {
  return {
    id: row.id,
    title: row.title || "",
    status: row.status || "locked",
    summary: row.summary || "",
    reason: row.reason || "",
    proposed_by: row.proposed_by || "團隊共識",
    created_at: row.created_at || "",
    editable: true,
  };
}

async function ensureBoostTables(env) {
  const stmts = [
    `CREATE TABLE IF NOT EXISTS handoffs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      author TEXT NOT NULL,
      track TEXT NOT NULL DEFAULT 'all',
      task_id TEXT NOT NULL DEFAULT '',
      summary TEXT NOT NULL,
      changed_files_json TEXT NOT NULL DEFAULT '[]',
      test_result TEXT NOT NULL DEFAULT '',
      next_steps TEXT NOT NULL DEFAULT '',
      blockers TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL
    )`,
    `CREATE TABLE IF NOT EXISTS shared_resources (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      category TEXT NOT NULL,
      title TEXT NOT NULL,
      type TEXT NOT NULL DEFAULT 'link',
      url TEXT NOT NULL DEFAULT '',
      value TEXT NOT NULL DEFAULT '',
      desc TEXT NOT NULL DEFAULT '',
      added_by TEXT NOT NULL DEFAULT '組員',
      created_at TEXT NOT NULL
    )`,
    `CREATE TABLE IF NOT EXISTS decisions (
      id TEXT PRIMARY KEY,
      title TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'locked',
      summary TEXT NOT NULL,
      reason TEXT NOT NULL DEFAULT '',
      proposed_by TEXT NOT NULL DEFAULT '團隊共識',
      created_at TEXT NOT NULL
    )`,
    `CREATE TABLE IF NOT EXISTS bug_reports (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      source_report_id INTEGER DEFAULT 0,
      device_id TEXT DEFAULT '',
      reporter_name TEXT DEFAULT '',
      category TEXT DEFAULT 'other',
      screen_name TEXT DEFAULT '',
      description TEXT NOT NULL,
      app_version TEXT DEFAULT '',
      device_model TEXT DEFAULT '',
      android_sdk TEXT DEFAULT '',
      server_url TEXT DEFAULT '',
      log_excerpt TEXT DEFAULT '',
      status TEXT DEFAULT 'open',
      resolved_by TEXT DEFAULT '',
      resolved_note TEXT DEFAULT '',
      resolved_at TEXT DEFAULT '',
      created_at TEXT NOT NULL
    )`,
  ];
  for (const sql of stmts) {
    await env.DB.prepare(sql).run();
  }
}

async function safeQueryAll(env, sql, ...binds) {
  try {
    const stmt = binds.length ? env.DB.prepare(sql).bind(...binds) : env.DB.prepare(sql);
    const res = await stmt.all();
    return res.results || [];
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    if (msg.toLowerCase().includes("no such table")) {
      return [];
    }
    throw err;
  }
}

function isValidDiscordWebhookUrl(raw) {
  if (typeof raw !== "string" || !raw.trim()) return false;
  try {
    const parsed = new URL(raw.trim());
    if (parsed.protocol !== "https:") return false;
    const host = parsed.hostname.toLowerCase();
    const allowedHosts = new Set(["discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com"]);
    if (!allowedHosts.has(host)) return false;
    return parsed.pathname.startsWith("/api/webhooks/");
  } catch {
    return false;
  }
}

function inferTrackFromFiles(files) {
  const counts = new Map();
  for (const raw of files || []) {
    const f = normalizeFilePath(raw).toLowerCase();
    let track = "";
    if (f.startsWith("app/")) track = "android-app";
    else if (f.startsWith("server/vision/") || f.startsWith("models/") || f.startsWith("notebooks/")) track = "ai-vision";
    else if (f.startsWith("server/web/")) track = "web-clinical";
    else if (f.startsWith("server/clinical/") || f === "server/main.py" || f === "server/db.py" || f.startsWith("data/")) track = "backend-data";
    if (track) counts.set(track, (counts.get(track) || 0) + 1);
  }
  if (counts.size === 1) return [...counts.keys()][0];
  return "all";
}

function normalizeCommitsList(input) {
  let raw = [];
  if (Array.isArray(input)) {
    raw = input;
  } else if (typeof input === "string" && input.trim()) {
    raw = input.split(/\r?\n/);
  }
  const out = [];
  for (const item of raw) {
    if (!item) continue;
    if (typeof item === "string") {
      const line = item.trim();
      if (!line) continue;
      const parts = line.split("|");
      if (parts.length >= 3) {
        out.push({
          sha: parts[0].trim().slice(0, 12),
          author: parts[1].trim().slice(0, 40),
          message: parts.slice(2).join("|").trim().slice(0, 140),
        });
      } else {
        out.push({ sha: "", author: "", message: line.slice(0, 140) });
      }
    } else if (typeof item === "object") {
      const msg = String(item.message || item.msg || "").trim().slice(0, 140);
      if (!msg) continue;
      out.push({
        sha: String(item.sha || "").trim().slice(0, 12),
        author: String(item.author || "").trim().slice(0, 40),
        message: msg,
      });
    }
    if (out.length >= 5) break;
  }
  return out;
}

async function getTaskProgressSummary(env) {
  try {
    const row = await env.DB.prepare(
      `SELECT COUNT(*) AS total,
              SUM(CASE WHEN status = 'done' AND human_verified = 1 THEN 1 ELSE 0 END) AS done,
              SUM(CASE WHEN status = 'pending_review' THEN 1 ELSE 0 END) AS pending_review,
              SUM(CASE WHEN status = 'in_progress' THEN 1 ELSE 0 END) AS in_progress
       FROM tasks`
    ).first();
    const total = Number(row?.total || 0);
    if (!total) return "";
    const done = Number(row?.done || 0);
    const pending = Number(row?.pending_review || 0);
    const inProg = Number(row?.in_progress || 0);
    const pct = Math.round((done / total) * 100);
    return `${done} / ${total} 已人工確認（${pct}%）· ${pending} 項待驗收 · ${inProg} 項進行中`;
  } catch {
    return "";
  }
}

function formatDiffStatZh(diffStat) {
  const raw = String(diffStat || "").trim();
  if (!raw) return "";
  const fileMatch = raw.match(/(\d+)\s+files?\s+changed/i);
  if (!fileMatch) return raw.slice(0, 180);
  const files = Number(fileMatch[1]).toLocaleString("en-US");
  const insMatch = raw.match(/(\d+)\s+insertions?\(\+\)/i);
  const delMatch = raw.match(/(\d+)\s+deletions?\(-\)/i);
  const parts = [];
  if (insMatch) parts.push(`+${Number(insMatch[1]).toLocaleString("en-US")} 行`);
  if (delMatch) parts.push(`-${Number(delMatch[1]).toLocaleString("en-US")} 行`);
  return parts.length ? `${files} 個檔案異動（${parts.join(" / ")}）` : `${files} 個檔案異動`;
}

function inferCommitActionLabelZh(commitMsg) {
  const raw = String(commitMsg || "").trim();
  const m = raw.match(/^(feat|fix|docs|refactor|test|chore|ci|perf|style|build)(?:\([^)]*\))?!?:\s*/i);
  if (!m) return "";
  const labels = {
    feat: "新增功能",
    fix: "修復問題",
    docs: "更新文件",
    refactor: "重構優化",
    test: "補齊測試",
    chore: "專案整理",
    ci: "CI 自動化",
    perf: "效能優化",
    style: "樣式調整",
    build: "建置設定",
  };
  return labels[m[1].toLowerCase()] || "";
}

function summarizeChangesZh({ changedFiles, commitMsg, zhSummary }) {
  const explicit = String(zhSummary || "").trim();
  if (explicit) return explicit.slice(0, 900);

  const actionLabel = inferCommitActionLabelZh(commitMsg);
  const files = Array.isArray(changedFiles) ? changedFiles : [];
  if (!files.length) {
    const cleanMsg = String(commitMsg || "").trim().slice(0, 160);
    if (actionLabel && cleanMsg) return `本次屬於「${actionLabel}」：${cleanMsg}`;
    if (actionLabel) return `本次屬於「${actionLabel}」（無檔案異動清單）`;
    return cleanMsg || "本次無檔案異動清單";
  }

  const groupOrder = [
    "Android 長輩端 App",
    "家屬網頁戰情室",
    "後端與臨床／視覺核心",
    "自動化測試與 CI",
    "雲端團隊 Hub",
    "文件與專案設定",
    "其他檔案",
  ];
  const groups = new Map();
  const record = (groupName, subLabel) => {
    let g = groups.get(groupName);
    if (!g) {
      g = { label: groupName, count: 0, subs: [] };
      groups.set(groupName, g);
    }
    g.count += 1;
    if (subLabel && !g.subs.includes(subLabel) && g.subs.length < 5) {
      g.subs.push(subLabel);
    }
  };

  for (const item of files) {
    const norm = String(item || "").replace(/\\/g, "/").replace(/^\.\/+/, "");
    const low = norm.toLowerCase();
    if (!norm) continue;

    if (norm.startsWith("App/")) {
      let sub = "";
      if (low.includes("/widget/")) sub = "桌面小工具";
      else if (low.includes("/reminder/") || low.includes("bootcompleted") || low.includes("dosereminder")) sub = "用藥與開機鬧鐘";
      else if (low.includes("multipacketenroll")) sub = "多包藥自動建檔";
      else if (low.includes("pillverify")) sub = "藥丸核對";
      else if (low.includes("settingsfamily") || low.includes("pairingcode")) sub = "親情配對與設定";
      else if (low.includes("scanresult")) sub = "藥單掃描結果";
      else if (low.includes("smartmedapiclient") || low.includes("network_security_config")) sub = "網路與連線設定";
      else if (low.endsWith("build.gradle") || low.endsWith("androidmanifest.xml")) sub = "版本與權限設定";
      else if (low.includes("/res/layout/") || low.includes("/res/values/")) sub = "畫面排版與文案";
      else if (low.includes("/src/test/")) sub = "App 單元測試";
      record("Android 長輩端 App", sub);
    } else if (norm.startsWith("server/web/")) {
      let sub = "";
      if (low.endsWith("/index.html")) sub = "頁面版型";
      else if (low.endsWith("/styles.css")) sub = "樣式與列印排版";
      else if (low.endsWith("/app.js")) sub = "互動與即時同步";
      record("家屬網頁戰情室", sub);
    } else if (norm.startsWith("server/")) {
      let sub = "";
      if (low.endsWith("/main.py") || low.endsWith("/schemas.py")) sub = "API 端點與資料格式";
      else if (low.endsWith("/db.py")) sub = "資料庫與查詢";
      else if (low.endsWith("/notifications.py")) sub = "家屬主動通知";
      else if (low.endsWith("/qr_code.py")) sub = "QR Code 配對";
      else if (norm.startsWith("server/clinical/")) sub = "臨床安全與交互作用引擎";
      else if (norm.startsWith("server/vision/")) sub = "藥單辨識與藥丸視覺核對";
      else if (low.endsWith("/dockerfile")) sub = "Docker 容器部署設定";
      else if (low.endsWith("/requirements.txt")) sub = "Python 套件相依";
      record("後端與臨床／視覺核心", sub);
    } else if (norm.startsWith("tests/") || norm.startsWith(".github/workflows/")) {
      let sub = "";
      if (norm.startsWith(".github/workflows/")) sub = "GitHub Actions 工作流程";
      else if (norm.startsWith("tests/")) sub = "後端與功能測試";
      record("自動化測試與 CI", sub);
    } else if (
      norm.startsWith("workers/smartmed-hub/") ||
      norm.startsWith("hub/") ||
      norm === "AGENTS.md" ||
      norm === "tools/sync_hub.py"
    ) {
      let sub = "";
      if (norm.startsWith("workers/smartmed-hub/")) sub = "Hub 伺服器與 Discord 推播";
      else if (norm === "AGENTS.md" || norm.startsWith("hub/")) sub = "AI 上下文與 Hub 快照";
      else if (norm === "tools/sync_hub.py") sub = "同步工具";
      record("雲端團隊 Hub", sub);
    } else if (
      norm.startsWith("docs/") ||
      norm === "README.md" ||
      norm === ".dockerignore" ||
      norm.startsWith("tools/")
    ) {
      let sub = "";
      if (norm === "docs/api.md") sub = "API 參考手冊";
      else if (norm === "docs/deployment.md") sub = "部署指南";
      else if (norm === "docs/architecture.md") sub = "架構文件";
      else if (norm === "README.md") sub = "專案說明";
      else if (norm === ".dockerignore") sub = "容器打包忽略規則";
      else if (norm.startsWith("tools/")) sub = "輔助腳本";
      record("文件與專案設定", sub);
    } else {
      record("其他檔案", "");
    }
  }

  const header = actionLabel ? `本次屬於「${actionLabel}」，主要改動範圍：` : "本次主要改動範圍：";
  const lines = [header];
  let shownGroups = 0;
  for (const name of groupOrder) {
    const g = groups.get(name);
    if (!g) continue;
    if (shownGroups >= 6) break;
    const subs = g.subs.length ? `：${g.subs.join("、")}` : "";
    const line = `• **${g.label}**（${g.count} 檔）${subs}`;
    if (lines.join("\n").length + 1 + line.length > 1000) break;
    lines.push(line);
    shownGroups += 1;
  }
  return lines.join("\n");
}

function formatDiscordPayload({ actor, action, targetId, detail, extra, origin }) {
  const metaMap = {
    human_confirm: { title: "✅ 人工驗收通過", color: 0x16a34a },
    request_changes: { title: "↩️ 退回修改", color: 0xdc2626 },
    revert_review: { title: "↩️ 退回待驗收", color: 0xdc2626 },
    post_handoff: { title: "📝 新增交接紀錄", color: 0x0d9488 },
    git_push: { title: "📦 Git 推送動態", color: 0x2563eb },
    pr_event: { title: "🔀 Pull Request 動態", color: 0x2563eb },
    create_task: { title: "🆕 新增任務", color: 0x4f46e5 },
    update_task: { title: "🛠️ 更新任務", color: 0x4f46e5 },
    claim_task: { title: "🙋 認領任務", color: 0x4f46e5 },
    mcp_update: { title: "🤖 AI 更新任務", color: 0x4f46e5 },
    delete_task: { title: "🗑️ 刪除任務", color: 0x4f46e5 },
    add_decision: { title: "📌 新增架構決策", color: 0x7c3aed },
    delete_decision: { title: "🗑️ 移除架構決策", color: 0x7c3aed },
    add_resource: { title: "🔗 新增共享資源", color: 0x0891b2 },
    delete_resource: { title: "🗑️ 移除共享資源", color: 0x0891b2 },
    sync_snapshot: { title: "🔄 快照已同步", color: 0x0891b2 },
    announcement: { title: "📢 團隊協作公告", color: 0xd97706 },
    bug_report: { title: "🐛 測試錯誤回報", color: 0xd97706 },
    bug_resolved: { title: "✅ 測試回報已修正", color: 0x16a34a },
    discord_test: { title: "🔔 Discord 通知連線測試", color: 0x16a34a },
  };
  const meta = metaMap[action] || { title: "📣 團隊動態", color: 0x4f46e5 };
  const safeActor = String(actor || "組員").slice(0, 60);
  const safeTarget = String(targetId || "-").slice(0, 80);
  const safeDetail = String(detail || "").slice(0, 900);
  const trackLabel = extra?.track ? (TRACK_LABELS[extra.track] || String(extra.track)) : "";
  const hubUrl = origin && isSafeHttpUrl(origin) ? origin.replace(/\/$/, "") : "";
  let title = meta.title;
  const fields = [];

  if (action === "git_push") {
    if (extra?.branch) title = `📦 Git 推送｜${String(extra.branch).slice(0, 40)}`;
    fields.push({ name: "操作者", value: safeActor, inline: true });
    const branchText = extra?.branch ? `\`${String(extra.branch).slice(0, 80)}\`` : `\`${safeTarget}\``;
    const commitPart = extra?.commit ? ` @ \`${String(extra.commit).slice(0, 12)}\`` : "";
    fields.push({ name: "分支 / Commit", value: `${branchText}${commitPart}`, inline: true });
    if (trackLabel) fields.push({ name: "受影響軌道", value: trackLabel, inline: true });
    const changedFiles = Array.isArray(extra?.changed_files) ? extra.changed_files : [];
    const zhSummary = summarizeChangesZh({
      changedFiles,
      commitMsg: extra?.commit_msg || safeDetail,
      zhSummary: extra?.zh_summary,
    });
    fields.push({ name: "📝 這次大概改了什麼", value: zhSummary.slice(0, 1024), inline: false });
    if (extra?.diff_stat) fields.push({ name: "變更規模", value: formatDiffStatZh(extra.diff_stat).slice(0, 180), inline: false });
    const commits = Array.isArray(extra?.commits) ? extra.commits : [];
    if (commits.length) {
      const lines = commits.slice(0, 5).map((c) => {
        const sha = c.sha ? `\`${String(c.sha).slice(0, 10)}\` ` : "";
        const who = c.author ? `（${String(c.author).slice(0, 24)}）` : "";
        return `• ${sha}${String(c.message || "").slice(0, 110)}${who}`;
      });
      fields.push({ name: `Commit 清單（${commits.length}）`, value: lines.join("\n").slice(0, 1024), inline: false });
    }
    if (changedFiles.length) {
      const shown = changedFiles.slice(0, 12).map((f) => `\`${String(f).slice(0, 100)}\``);
      if (changedFiles.length > 12) shown.push(`…等 ${changedFiles.length} 檔`);
      fields.push({ name: `異動檔案（${changedFiles.length}）`, value: shown.join("\n").slice(0, 1024), inline: false });
    }
  } else if (action === "pr_event") {
    const prState = extra?.pr_action ? `（${String(extra.pr_action).slice(0, 20)}）` : "";
    title = `🔀 Pull Request ${safeTarget.replace(/^PR\s*/i, "")}${prState}`;
    fields.push({ name: "操作者", value: safeActor, inline: true });
    const baseText = extra?.pr_base ? ` → \`${String(extra.pr_base).slice(0, 40)}\`` : "";
    const branchText = extra?.branch ? `\`${String(extra.branch).slice(0, 50)}\`${baseText}` : `\`${safeTarget}\``;
    fields.push({ name: "分支方向", value: branchText, inline: true });
    if (trackLabel) fields.push({ name: "受影響軌道", value: trackLabel, inline: true });
    const changedFiles = Array.isArray(extra?.changed_files) ? extra.changed_files : [];
    const zhSummary = summarizeChangesZh({
      changedFiles,
      commitMsg: extra?.commit_msg || safeDetail,
      zhSummary: extra?.zh_summary,
    });
    fields.push({ name: "📝 這次大概改了什麼", value: zhSummary.slice(0, 1024), inline: false });
    if (extra?.diff_stat) fields.push({ name: "變更規模", value: formatDiffStatZh(extra.diff_stat).slice(0, 180), inline: false });
    const commits = Array.isArray(extra?.commits) ? extra.commits : [];
    if (commits.length) {
      const lines = commits.slice(0, 5).map((c) => {
        const sha = c.sha ? `\`${String(c.sha).slice(0, 10)}\` ` : "";
        return `• ${sha}${String(c.message || "").slice(0, 110)}`;
      });
      fields.push({ name: `Commit 清單（${commits.length}）`, value: lines.join("\n").slice(0, 1024), inline: false });
    }
    if (changedFiles.length) {
      const shown = changedFiles.slice(0, 12).map((f) => `\`${String(f).slice(0, 100)}\``);
      if (changedFiles.length > 12) shown.push(`…等 ${changedFiles.length} 檔`);
      fields.push({ name: `異動檔案（${changedFiles.length}）`, value: shown.join("\n").slice(0, 1024), inline: false });
    }
  } else if (action === "post_handoff") {
    fields.push({ name: "交接人", value: safeActor, inline: true });
    if (trackLabel) fields.push({ name: "軌道", value: trackLabel, inline: true });
    if (safeTarget && safeTarget !== extra?.track) fields.push({ name: "關聯任務", value: `\`${safeTarget}\``, inline: true });
    const changedFiles = Array.isArray(extra?.changed_files) ? extra.changed_files : [];
    if (changedFiles.length) {
      const shown = changedFiles.slice(0, 12).map((f) => `\`${String(f).slice(0, 100)}\``);
      if (changedFiles.length > 12) shown.push(`…等 ${changedFiles.length} 檔`);
      fields.push({ name: `異動檔案（${changedFiles.length}）`, value: shown.join("\n").slice(0, 1024), inline: false });
    }
    if (extra?.test_result) fields.push({ name: "測試結果", value: String(extra.test_result).slice(0, 300), inline: true });
    if (extra?.next_steps) fields.push({ name: "下一步", value: String(extra.next_steps).slice(0, 400), inline: false });
    if (extra?.blockers) fields.push({ name: "卡點", value: String(extra.blockers).slice(0, 300), inline: false });
  } else if (
    action === "human_confirm" || action === "request_changes" || action === "revert_review" ||
    action === "create_task" || action === "update_task" || action === "claim_task" ||
    action === "mcp_update" || action === "delete_task"
  ) {
    fields.push({ name: "操作者", value: safeActor, inline: true });
    fields.push({ name: "任務", value: `\`${safeTarget}\``, inline: true });
    if (extra?.status_transition) fields.push({ name: "狀態變更", value: String(extra.status_transition).slice(0, 120), inline: true });
    if (extra?.task_title) fields.push({ name: "任務標題", value: String(extra.task_title).slice(0, 200), inline: false });
    const metaParts = [];
    if (trackLabel) metaParts.push(trackLabel);
    if (extra?.priority) metaParts.push(String(extra.priority));
    if (extra?.owner) metaParts.push(`負責：${String(extra.owner)}`);
    if (metaParts.length) fields.push({ name: "軌道 / 優先級 / 負責人", value: metaParts.join(" · ").slice(0, 200), inline: false });
    if (extra?.acceptance) fields.push({ name: "驗收標準", value: String(extra.acceptance).slice(0, 240), inline: false });
    if (extra?.reason) fields.push({ name: "退回原因", value: String(extra.reason).slice(0, 300), inline: false });
    else if (extra?.notes) fields.push({ name: "備註", value: String(extra.notes).slice(0, 300), inline: false });
    const changedFiles = Array.isArray(extra?.changed_files) ? extra.changed_files : [];
    if (changedFiles.length) {
      const shown = changedFiles.slice(0, 8).map((f) => `\`${String(f).slice(0, 100)}\``);
      if (changedFiles.length > 8) shown.push(`…等 ${changedFiles.length} 檔`);
      fields.push({ name: `相關檔案（${changedFiles.length}）`, value: shown.join("\n").slice(0, 1024), inline: false });
    }
    if (extra?.progress_summary) fields.push({ name: "全組進度", value: String(extra.progress_summary).slice(0, 200), inline: false });
  } else if (action === "add_decision" || action === "delete_decision") {
    fields.push({ name: "提案 / 操作者", value: safeActor, inline: true });
    fields.push({ name: "決策編號", value: `\`${safeTarget}\``, inline: true });
    if (extra?.decision_summary) fields.push({ name: "決策摘要", value: String(extra.decision_summary).slice(0, 400), inline: false });
    if (extra?.decision_reason) fields.push({ name: "原因", value: String(extra.decision_reason).slice(0, 400), inline: false });
  } else if (action === "bug_report") {
    const catLabel = BUG_CATEGORY_LABELS[extra?.category] || String(extra?.category || "其他建議");
    title = `🐛 測試錯誤回報 ${safeTarget}（${catLabel}）`;
    if (extra?.category === "crash") meta.color = 0xdc2626;
    fields.push({ name: "回報人", value: safeActor, inline: true });
    fields.push({ name: "問題分類", value: catLabel, inline: true });
    const verPage = `${extra?.app_version || "未知"} · ${extra?.screen_name || "未指定"}`;
    fields.push({ name: "版本 / 頁面", value: verPage.slice(0, 120), inline: true });
    const devText = `${extra?.device_model || "未知"}（Android ${extra?.android_sdk || "?"}）`;
    fields.push({ name: "裝置資訊", value: devText.slice(0, 120), inline: false });
    if (extra?.description) fields.push({ name: "問題描述", value: String(extra.description).slice(0, 900), inline: false });
    if (extra?.log_excerpt) fields.push({ name: "精簡錯誤紀錄", value: `\`\`\`\n${String(extra.log_excerpt).slice(0, 850)}\n\`\`\``, inline: false });
  } else if (action === "bug_resolved") {
    title = `✅ 測試回報已修正 ${safeTarget}`;
    fields.push({ name: "處理人", value: safeActor, inline: true });
    fields.push({ name: "回報單號", value: `\`${safeTarget}\``, inline: true });
    if (extra?.resolved_note) fields.push({ name: "修正備註", value: String(extra.resolved_note).slice(0, 400), inline: false });
  } else if (action === "add_resource" || action === "delete_resource") {
    fields.push({ name: "操作者", value: safeActor, inline: true });
    fields.push({ name: "分類", value: `\`${safeTarget}\``, inline: true });
    if (extra?.resource_target) fields.push({ name: "連結 / 指令", value: `\`${String(extra.resource_target).slice(0, 300)}\``, inline: false });
    if (extra?.resource_desc) fields.push({ name: "說明", value: String(extra.resource_desc).slice(0, 300), inline: false });
  } else {
    fields.push({ name: "操作者", value: safeActor, inline: true });
    fields.push({ name: "目標", value: `\`${safeTarget}\``, inline: true });
    if (extra?.branch) {
      const commitLabel = extra.commit ? ` @ \`${String(extra.commit).slice(0, 12)}\`` : "";
      fields.push({ name: "分支", value: `\`${String(extra.branch).slice(0, 80)}\`${commitLabel}`, inline: true });
    }
  }

  const conflicts = Array.isArray(extra?.conflicts) ? extra.conflicts : [];
  if (conflicts.length) {
    const lines = conflicts.slice(0, 5).map((c) => {
      const filesText = Array.isArray(c.overlapping_files) ? c.overlapping_files.join(", ") : "";
      return `• **${c.task_id}**（${c.owner || "待認領"}）：\`${filesText}\``;
    });
    if (conflicts.length > 5) lines.push(`…等 ${conflicts.length} 個任務`);
    fields.push({ name: "⚠️ 檔案碰撞提醒", value: lines.join("\n").slice(0, 1024), inline: false });
  }

  const links = [];
  if (extra?.compare_url && isSafeHttpUrl(extra.compare_url)) {
    links.push(`[檢視 Diff / PR](${extra.compare_url.trim()})`);
  }
  if (hubUrl) links.push(`[開啟團隊 Hub](${hubUrl})`);
  if (links.length) fields.push({ name: "快捷連結", value: links.join(" ｜ "), inline: false });

  const avatarUrl = hubUrl ? `${hubUrl}/brand/avatar.png?v=c3` : "";
  const footer = {
    text: hubUrl ? `SmartMed Hub v${SERVER_VERSION} · ${hubUrl}` : `SmartMed Hub v${SERVER_VERSION}`,
  };
  if (avatarUrl) footer.icon_url = avatarUrl;
  const embed = {
    title,
    description: safeDetail || "（無詳細內容）",
    color: meta.color,
    fields: fields.slice(0, 25),
    timestamp: new Date().toISOString(),
    footer,
  };
  if (extra?.compare_url && isSafeHttpUrl(extra.compare_url)) {
    embed.url = extra.compare_url.trim();
  }
  const payload = {
    username: "SmartMed Hub",
    embeds: [embed],
  };
  if (avatarUrl) payload.avatar_url = avatarUrl;
  return payload;
}

async function dispatchDiscordNotification(env, ctx, payload) {
  const webhookUrl = typeof env.DISCORD_WEBHOOK_URL === "string" ? env.DISCORD_WEBHOOK_URL.trim() : "";
  if (!isValidDiscordWebhookUrl(webhookUrl)) {
    return { sent: false, configured: false, status: 0 };
  }
  const run = async () => {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 4000);
    try {
      const resp = await fetch(webhookUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      if (!resp.ok) {
        console.error(JSON.stringify({ message: "discord_webhook_non_ok", status: resp.status }));
      }
      return { sent: resp.ok, configured: true, status: resp.status };
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      console.error(JSON.stringify({ message: "discord_webhook_error", error: msg }));
      return { sent: false, configured: true, status: 0, error: msg };
    } finally {
      clearTimeout(timer);
    }
  };
  if (env.__AWAIT_WEBHOOK_FOR_TEST === true) {
    return await run();
  }
  if (ctx && typeof ctx.waitUntil === "function") {
    ctx.waitUntil(run());
    return { sent: true, configured: true, status: 0, queued: true };
  }
  return await run();
}

async function logActivity(env, actor, action, targetId, detail, ctx = null, extra = null) {
  const safeActor = String(actor || "組員").slice(0, 40);
  const safeAction = String(action || "update").slice(0, 40);
  const safeTarget = String(targetId || "-").slice(0, 40);
  const safeDetail = String(detail || "").slice(0, 300);
  await env.DB.prepare(
    "INSERT INTO activity_logs (actor, action, target_id, detail, created_at) VALUES (?, ?, ?, ?, ?)"
  )
    .bind(safeActor, safeAction, safeTarget, safeDetail, taipeiNowFull())
    .run();
  if (extra?.silent_notify !== true && isValidDiscordWebhookUrl(env.DISCORD_WEBHOOK_URL)) {
    const payload = formatDiscordPayload({
      actor: safeActor,
      action: safeAction,
      targetId: safeTarget,
      detail: safeDetail,
      extra,
      origin: extra?.origin || "",
    });
    await dispatchDiscordNotification(env, ctx, payload);
  }
}

async function readBoundedJson(request, maxBytes = 256 * 1024) {
  const len = Number(request.headers.get("content-length") || "0");
  if (Number.isFinite(len) && len > maxBytes) {
    throw new Error("PAYLOAD_TOO_LARGE");
  }
  const text = await request.text();
  if (new TextEncoder().encode(text).byteLength > maxBytes) {
    throw new Error("PAYLOAD_TOO_LARGE");
  }
  if (!text.trim()) return {};
  try {
    return JSON.parse(text);
  } catch {
    throw new Error("INVALID_JSON");
  }
}

function computeFileConflicts(tasks) {
  const fileMap = new Map();
  for (const t of tasks || []) {
    if (t.status === "done") continue;
    for (const rawFile of t.files || []) {
      const f = normalizeFilePath(rawFile);
      if (!f) continue;
      const key = f.toLowerCase();
      if (!fileMap.has(key)) fileMap.set(key, { file: f, refs: [] });
      fileMap.get(key).refs.push({
        task_id: t.id,
        title: t.title,
        owner: t.owner,
        track: t.track,
        status: t.status,
      });
    }
  }
  const conflicts = [];
  for (const { file, refs } of fileMap.values()) {
    if (refs.length >= 2) {
      const activeCount = refs.filter((r) => r.status === "in_progress" || r.status === "pending_review").length;
      conflicts.push({
        file,
        severity: activeCount >= 2 ? "high" : activeCount === 1 ? "medium" : "low",
        tasks: refs,
      });
    }
  }
  const rank = { high: 0, medium: 1, low: 2 };
  conflicts.sort((a, b) => rank[a.severity] - rank[b.severity] || a.file.localeCompare(b.file));
  return conflicts;
}

function checkRequestedFilesConflicts(files, tasks, excludeTaskId = "") {
  const targets = normalizeFilesList(files).map((f) => f.toLowerCase());
  if (!targets.length) return [];
  const hits = [];
  for (const t of tasks || []) {
    if (t.status === "done" || t.id === excludeTaskId) continue;
    const overlapping = (t.files || []).filter((tf) => {
      const low = normalizeFilePath(tf).toLowerCase();
      return low && targets.some((q) => low === q || low.endsWith("/" + q) || q.endsWith("/" + low));
    });
    if (overlapping.length) {
      hits.push({
        task_id: t.id,
        title: t.title,
        owner: t.owner,
        track: t.track,
        status: t.status,
        overlapping_files: overlapping,
      });
    }
  }
  return hits;
}

function computeTrackStats(tracks, tasks) {
  const byTrack = {};
  for (const tr of tracks || []) {
    byTrack[tr.id] = {
      id: tr.id,
      name: tr.name,
      owner: tr.owner,
      total: 0,
      done: 0,
      pending_review: 0,
      in_progress: 0,
      todo: 0,
      blocked: 0,
    };
  }
  for (const t of tasks || []) {
    if (!byTrack[t.track]) {
      byTrack[t.track] = {
        id: t.track,
        name: t.track,
        owner: "",
        total: 0,
        done: 0,
        pending_review: 0,
        in_progress: 0,
        todo: 0,
        blocked: 0,
      };
    }
    const slot = byTrack[t.track];
    slot.total += 1;
    if (t.status === "done" && t.human_verified) slot.done += 1;
    else if (t.status === "pending_review") slot.pending_review += 1;
    else if (t.status === "in_progress") slot.in_progress += 1;
    else if (t.status === "blocked") slot.blocked += 1;
    else slot.todo += 1;
  }
  return Object.values(byTrack);
}

function mergeResources(snapshotResources, dbResources) {
  const base = Array.isArray(snapshotResources) ? snapshotResources.map((r) => ({ ...r, editable: false })) : [];
  const seen = new Set(base.map((r) => `${r.title}::${r.url || r.value || ""}`));
  const merged = [...base];
  for (const r of dbResources) {
    const key = `${r.title}::${r.url || r.value || ""}`;
    if (!seen.has(key)) {
      seen.add(key);
      merged.push(r);
    }
  }
  return merged;
}

function mergeDecisions(snapshotDecisions, dbDecisions) {
  const map = new Map();
  for (const d of Array.isArray(snapshotDecisions) ? snapshotDecisions : []) {
    if (d && d.id) map.set(d.id, { ...d, editable: false });
  }
  for (const d of dbDecisions) {
    if (d && d.id) map.set(d.id, d);
  }
  return [...map.values()].sort((a, b) => String(a.id).localeCompare(String(b.id)));
}

async function computeStateVersion(env) {
  const [metaRow, latestAct, taskSummary, handoffSummary, resourceSummary, decisionSummary] = await Promise.all([
    env.DB.prepare("SELECT updated_at FROM hub_meta WHERE key = 'snapshot'").first(),
    env.DB.prepare("SELECT id, actor, action, target_id, detail, created_at FROM activity_logs ORDER BY id DESC LIMIT 1").first(),
    env.DB.prepare(
      `SELECT COUNT(*) AS total,
              SUM(CASE WHEN status = 'done' AND human_verified = 1 THEN 1 ELSE 0 END) AS done,
              SUM(CASE WHEN status = 'pending_review' THEN 1 ELSE 0 END) AS pending_review,
              SUM(CASE WHEN status = 'in_progress' THEN 1 ELSE 0 END) AS in_progress,
              SUM(CASE WHEN status = 'blocked' THEN 1 ELSE 0 END) AS blocked
       FROM tasks`
    ).first(),
    safeQueryAll(env, "SELECT COUNT(*) AS cnt, MAX(id) AS max_id FROM handoffs"),
    safeQueryAll(env, "SELECT COUNT(*) AS cnt, MAX(id) AS max_id FROM shared_resources"),
    safeQueryAll(env, "SELECT COUNT(*) AS cnt FROM decisions"),
  ]);
  const hRow = handoffSummary[0] || { cnt: 0, max_id: 0 };
  const rRow = resourceSummary[0] || { cnt: 0, max_id: 0 };
  const dRow = decisionSummary[0] || { cnt: 0 };
  const actId = latestAct ? latestAct.id : 0;
  const metaTs = metaRow ? metaRow.updated_at : "";
  const version = [
    "v2",
    actId,
    `${hRow.cnt || 0}/${hRow.max_id || 0}`,
    `${rRow.cnt || 0}/${rRow.max_id || 0}`,
    dRow.cnt || 0,
    `${taskSummary?.total || 0}/${taskSummary?.done || 0}/${taskSummary?.pending_review || 0}/${taskSummary?.in_progress || 0}/${taskSummary?.blocked || 0}`,
    metaTs,
  ].join(":");
  return {
    version,
    server_version: SERVER_VERSION,
    updated_at: (latestAct && latestAct.created_at) || metaTs || taipeiNowFull(),
    tasks_total: Number(taskSummary?.total || 0),
    tasks_done: Number(taskSummary?.done || 0),
    tasks_pending_review: Number(taskSummary?.pending_review || 0),
    handoffs_count: Number(hRow.cnt || 0),
    latest_activity: latestAct || null,
  };
}

async function buildLiveState(env, origin) {
  const [metaRow, taskRes, actRes, handoffRows, resourceRows, decisionRows, bugRows, handoffCounts, resourceCounts] = await Promise.all([
    env.DB.prepare("SELECT value_json, updated_at FROM hub_meta WHERE key = 'snapshot'").first(),
    env.DB.prepare("SELECT * FROM tasks ORDER BY sort_order ASC, id ASC").all(),
    env.DB.prepare("SELECT id, actor, action, target_id, detail, created_at FROM activity_logs ORDER BY id DESC LIMIT 30").all(),
    safeQueryAll(env, "SELECT * FROM handoffs ORDER BY id DESC LIMIT 25"),
    safeQueryAll(env, "SELECT * FROM shared_resources ORDER BY id DESC LIMIT 60"),
    safeQueryAll(env, "SELECT * FROM decisions ORDER BY id ASC"),
    safeQueryAll(env, "SELECT * FROM bug_reports ORDER BY id DESC LIMIT 100"),
    safeQueryAll(env, "SELECT COUNT(*) AS cnt, MAX(id) AS max_id FROM handoffs"),
    safeQueryAll(env, "SELECT COUNT(*) AS cnt, MAX(id) AS max_id FROM shared_resources"),
  ]);

  const snapshot = metaRow ? safeJsonParse(metaRow.value_json, {}) : {};
  const tasks = (taskRes.results || []).map(rowToTask);
  const activity = actRes.results || [];
  const handoffs = handoffRows.map(rowToHandoff);
  const dbResources = resourceRows.map(rowToResource);
  const dbDecisions = decisionRows.map(rowToDecision);
  const bugReports = bugRows.map(rowToBugReport);
  const openBugsCount = bugReports.filter((b) => b.status !== "resolved").length;

  const resources = mergeResources(snapshot.resources, dbResources);
  const decisions = mergeDecisions(snapshot.decisions, dbDecisions);
  const fileConflicts = computeFileConflicts(tasks);
  const trackStats = computeTrackStats(snapshot.tracks || [], tasks);

  const doneCount = tasks.filter((t) => t.status === "done" && t.human_verified).length;
  const pendingReviewCount = tasks.filter((t) => t.status === "pending_review").length;
  const inProgressCount = tasks.filter((t) => t.status === "in_progress").length;
  const blockedCount = tasks.filter((t) => t.status === "blocked").length;
  const totalCount = tasks.length;

  const baseMetrics = snapshot.metrics || {};
  const hMeta = handoffCounts[0] || { cnt: handoffs.length, max_id: handoffs.length ? handoffs[0].id : 0 };
  const rMeta = resourceCounts[0] || { cnt: dbResources.length, max_id: dbResources.length ? dbResources[0].id : 0 };
  const metrics = {
    ...baseMetrics,
    route_count: Array.isArray(snapshot.routes) ? snapshot.routes.length : (baseMetrics.route_count || 0),
    tasks_done: doneCount,
    tasks_pending_review: pendingReviewCount,
    tasks_in_progress: inProgressCount,
    tasks_blocked: blockedCount,
    tasks_total: totalCount,
    tasks_pct: totalCount ? Math.round((doneCount / totalCount) * 100) : 0,
    handoffs_count: Number(hMeta.cnt || handoffs.length),
    conflicts_count: fileConflicts.length,
    open_bugs_count: openBugsCount,
  };

  const baseUrl = origin.endsWith("/") ? origin : `${origin}/`;
  const latestActId = activity.length ? activity[0].id : 0;
  const metaTs = (metaRow && metaRow.updated_at) || snapshot.generated_at || taipeiNowFull();
  const bugVer = `${bugReports.length}/${openBugsCount}/${bugReports.length ? bugReports[0].id : 0}`;
  const version = [
    "v2",
    latestActId,
    `${hMeta.cnt || 0}/${hMeta.max_id || 0}`,
    `${rMeta.cnt || 0}/${rMeta.max_id || 0}`,
    dbDecisions.length,
    bugVer,
    `${totalCount}/${doneCount}/${pendingReviewCount}/${inProgressCount}/${blockedCount}`,
    metaTs,
  ].join(":");

  return {
    ...snapshot,
    schema_version: "2.0",
    server_version: SERVER_VERSION,
    version,
    cloud_writable: true,
    storage_backend: "cloudflare_d1",
    generated_at: metaTs,
    base_url: baseUrl,
    mcp_url: `${origin}/mcp`,
    tasks,
    handoffs,
    resources,
    decisions,
    bug_reports: bugReports,
    file_conflicts: fileConflicts,
    track_stats: trackStats,
    activity_logs: activity,
    metrics,
  };
}

function renderLlmsTxt(state) {
  const p = state.project || {};
  const m = state.metrics || {};
  const g = state.git || {};
  const base = (state.base_url || "").replace(/\/$/, "");
  const lines = [
    `# ${p.name || "智藥管家 SmartMed 2.0"}`,
    "",
    `> ${p.tagline || "高齡者跨院用藥安全與雙端即時照護平台"}。目前階段：${p.stage || ""}。`,
    "",
    `資料來源：Cloudflare D1 即時資料庫 v${SERVER_VERSION}（快照時間：${state.generated_at}｜分支 \`${g.branch || "—"}\` @ \`${g.commit || "—"}\`）`,
    "",
    "## 即時關鍵數據",
    "",
    `- FastAPI 端點：${m.route_count || 0} 支`,
    `- 雙 SQLite 資料表：${m.table_count || 0} 張（drugs.db ${m.drugs_table_count || 0} + smartmed_app.db ${m.app_table_count || 0}）`,
    `- TFDA 藥證：${Number(m.drug_licenses || 0).toLocaleString()} 筆；外觀紀錄：${Number(m.drug_appearances || 0).toLocaleString()} 筆`,
    `- 雙層 DDI 規則：${Number(m.ddi_total || 0).toLocaleString()} 條（Tier 1 精選 ${m.ddi_curated || 0} + Tier 2 DDInter 2.0 ${Number(m.ddi_external || 0).toLocaleString()}）`,
    `- YOLO11s 偵測模型：mAP50 = ${m.yolo_map50 ?? "—"}%`,
    `- 自動化測試：${m.test_count || 0} 項`,
    `- 已人工確認任務：${m.tasks_done || 0} / ${m.tasks_total || 0}（${m.tasks_pct || 0}%）· ${m.tasks_pending_review || 0} 項待人工確認 · ${m.handoffs_count || 0} 筆 AI 交接紀錄`,
    "",
    "## AI 即時同步入口（全端與分軌道精簡版）",
    "",
    `- [完整 AI 上下文 Bundle](${base}/llms-full.txt): 動態即時產生，含最新任務、交接紀錄、檔案衝突雷達、API 與雙庫結構`,
    `- [軌道精簡版｜AI 與辨識核心](${base}/llms-track/ai-vision.txt): 僅含 ai-vision 任務、交接與共識（低 token）`,
    `- [軌道精簡版｜後端 API 與資料庫](${base}/llms-track/backend-data.txt): 僅含 backend-data 任務、交接與共識`,
    `- [軌道精簡版｜家屬 Web 與臨床規則](${base}/llms-track/web-clinical.txt): 僅含 web-clinical 任務、交接與共識`,
    `- [軌道精簡版｜Android 長輩端 App](${base}/llms-track/android-app.txt): 僅含 android-app 任務、交接與共識`,
    `- [即時狀態 JSON](${base}/project-state.json): 機器可讀完整即時狀態`,
    `- [分角色開工 Prompt](${base}/sync-prompt.md): 給各組員 AI 的標準啟動與交接模板`,
    `- [遠端 MCP Server](${base}/mcp): Streamable HTTP JSON-RPC 2.0（11 支工具 + 6 個資源 + 3 個內建 Prompt）`,
    `- [團隊互動協作平台](${base}/): 網頁即時看板、人工驗收、AI 交接時間軸與架構圖`,
    "",
    "## 本機必守規則",
    "",
  ];
  for (const r of state.ai_rules || []) lines.push(`- ${r}`);
  lines.push("");
  return lines.join("\n");
}

function renderLlmsFullTxt(state) {
  const p = state.project || {};
  const m = state.metrics || {};
  const g = state.git || {};
  const lines = [
    `# ${p.name || "智藥管家 SmartMed 2.0"} — 即時 AI 上下文同步包（llms-full.txt）`,
    "",
    `資料來源：Cloudflare D1 即時資料庫 v${SERVER_VERSION}（${state.base_url}）`,
    `遠端 MCP Server：${state.mcp_url}`,
    `快照時間：${state.generated_at}`,
    `Git：${g.branch || "—"} @ ${g.commit || "—"} (${g.commit_msg || ""})`,
    `Repo：${p.repo_url || ""}`,
    `目前階段：${p.stage || ""}`,
    "",
    "## 1. 即時核心數據",
    `- API 端點數：${m.route_count || 0}`,
    `- 資料表數：${m.table_count || 0}（drugs.db ${m.drugs_table_count || 0} 張 + smartmed_app.db ${m.app_table_count || 0} 張）`,
    `- TFDA 藥證：${Number(m.drug_licenses || 0).toLocaleString()}；外觀紀錄：${Number(m.drug_appearances || 0).toLocaleString()}`,
    `- DDI 規則：${Number(m.ddi_total || 0).toLocaleString()}（Tier 1 精選 ${m.ddi_curated || 0}；Tier 2 DDInter 2.0 ${Number(m.ddi_external || 0).toLocaleString()}）`,
    `- YOLO11s ONNX mAP50：${m.yolo_map50 ?? "—"}%`,
    `- 單元測試數：${m.test_count || 0}`,
    `- 已人工確認任務：${m.tasks_done || 0}/${m.tasks_total || 0} (${m.tasks_pct || 0}%) · ${m.tasks_pending_review || 0} 項待人工確認`,
    "",
    "## 2. 團隊必守 AI 規則與禁區",
  ];
  for (const r of state.ai_rules || []) lines.push(`- ${r}`);

  lines.push("", "## 3. 已鎖定架構決策（ADR，勿擅自推翻）");
  for (const d of state.decisions || []) {
    lines.push(`- **${d.id}｜${d.title}**：${d.summary}${d.reason ? `（原因：${d.reason}）` : ""}`);
  }

  if ((state.handoffs || []).length) {
    lines.push("", "## 4. 最近 AI 與組員交接紀錄（最新 10 筆）");
    for (const h of state.handoffs.slice(0, 10)) {
      const files = (h.changed_files || []).join(", ");
      lines.push(`- [${h.created_at}] ${h.author}（軌道：${h.track}${h.task_id ? `｜任務：${h.task_id}` : ""}）：${h.summary}`);
      if (files) lines.push(`  - 修改檔案：${files}`);
      if (h.test_result) lines.push(`  - 測試結果：${h.test_result}`);
      if (h.next_steps) lines.push(`  - 下一步：${h.next_steps}`);
      if (h.blockers) lines.push(`  - 卡點：${h.blockers}`);
    }
  }

  if ((state.file_conflicts || []).length) {
    lines.push("", "## 5. 檔案重疊碰撞警告（編輯前先協調）");
    for (const c of state.file_conflicts) {
      const refStr = c.tasks.map((t) => `${t.task_id}(${t.owner}/${STATUS_LABELS[t.status] || t.status})`).join("、");
      lines.push(`- [${c.severity.toUpperCase()}] \`${c.file}\` → ${refStr}`);
    }
  }

  lines.push("", "## 6. 分工軌道與即時任務清單");
  const trackMap = Object.fromEntries((state.tracks || []).map((t) => [t.id, t.name]));
  const buckets = [
    ["pending_review", "待人工確認"],
    ["in_progress", "進行中"],
    ["blocked", "受阻"],
    ["todo", "待開始"],
    ["done", "已人工確認完成"],
  ];
  for (const [key, label] of buckets) {
    const subset = (state.tasks || []).filter((t) => t.status === key);
    if (!subset.length) continue;
    lines.push("", `### ${label}（${subset.length}）`);
    for (const t of subset) {
      const files = (t.files || []).join(", ");
      const verifiedNote = t.human_verified ? `｜已由 ${t.verified_by} 於 ${t.verified_at} 確認` : "";
      lines.push(`- [${t.id}] (${t.priority} / ${trackMap[t.track] || t.track} / 負責：${t.owner}) ${t.title}${verifiedNote}`);
      if (files) lines.push(`  - 相關檔案：${files}`);
      if (t.acceptance) lines.push(`  - 驗收：${t.acceptance}`);
      if (t.notes) lines.push(`  - 備註：${t.notes}`);
    }
  }

  if ((state.activity_logs || []).length) {
    lines.push("", "## 7. 最近團隊動態（D1 即時紀錄）");
    for (const a of state.activity_logs.slice(0, 10)) {
      lines.push(`- [${a.created_at}] ${a.actor} (${a.action} ${a.target_id}): ${a.detail}`);
    }
  }

  lines.push("", "## 8. 系統模組地圖");
  for (const mod of state.modules || []) {
    lines.push(`- [${mod.status}] ${mod.cat} / ${mod.title}：${mod.summary}｜路徑：${(mod.paths || []).join(", ")}`);
  }

  lines.push("", `## 9. ${m.route_count || 0} 支 FastAPI 端點契約`);
  const groups = {};
  for (const r of state.routes || []) {
    (groups[r.group] ||= []).push(r);
  }
  for (const [gname, items] of Object.entries(groups)) {
    lines.push("", `### ${gname}（${items.length}）`);
    for (const r of items) lines.push(`- \`${r.method} ${r.path}\``);
  }

  lines.push("", "## 10. 雙 SQLite 資料庫摘要");
  for (const key of ["drugs", "app"]) {
    const db = (state.databases || {})[key];
    if (!db) continue;
    lines.push("", `### ${db.path}（${db.label}，${db.size_mb} MB，${db.table_count} 張表）`);
    for (const t of db.tables || []) {
      lines.push(`- \`${t.name}\` (${Number(t.rows).toLocaleString()} rows)：${(t.columns || []).map((c) => c.name).join(", ")}`);
    }
  }

  lines.push("", "## 11. 共享資源與常用指令");
  for (const res of state.resources || []) {
    const target = res.url || res.value || "";
    lines.push(`- [${res.category}] ${res.title}：\`${target}\` — ${res.desc}`);
  }
  lines.push("");
  return lines.join("\n");
}

function renderTrackContextTxt(state, trackId) {
  const tr = (state.tracks || []).find((x) => x.id === trackId);
  const trackName = tr ? tr.name : trackId;
  const p = state.project || {};
  const g = state.git || {};
  const base = (state.base_url || "").replace(/\/$/, "");
  const trackTasks = (state.tasks || []).filter((t) => t.track === trackId);
  const openTasks = trackTasks.filter((t) => t.status !== "done");
  const doneTasks = trackTasks.filter((t) => t.status === "done");
  const trackHandoffs = (state.handoffs || []).filter((h) => h.track === trackId || h.track === "all").slice(0, 8);
  const trackConflicts = (state.file_conflicts || []).filter((c) => c.tasks.some((t) => t.track === trackId));

  const lines = [
    `# ${p.name || "智藥管家 SmartMed 2.0"} — 【${trackName}】專屬 AI 精簡同步包`,
    "",
    `即時來源：${base}/llms-track/${trackId}.txt ｜ 完整版：${base}/llms-full.txt ｜ MCP：${state.mcp_url}`,
    `快照時間：${state.generated_at} ｜ Git：${g.branch || "—"} @ ${g.commit || "—"}`,
    tr ? `負責範圍：${tr.scope}` : "",
    "",
    `## 1. 本軌道未完成任務（${openTasks.length} 項｜已確認完成 ${doneTasks.length} 項）`,
  ].filter((x) => x !== null);

  if (openTasks.length) {
    for (const t of openTasks) {
      lines.push(`- [${t.id}] (${t.priority} / ${STATUS_LABELS[t.status] || t.status} / 負責：${t.owner}) ${t.title}`);
      if ((t.files || []).length) lines.push(`  - 檔案：${t.files.join(", ")}`);
      if (t.acceptance) lines.push(`  - 驗收：${t.acceptance}`);
      if (t.notes) lines.push(`  - 備註：${t.notes}`);
    }
  } else {
    lines.push("- 目前本軌道無未完成任務。");
  }

  if (trackHandoffs.length) {
    lines.push("", "## 2. 相關 AI 交接紀錄");
    for (const h of trackHandoffs) {
      lines.push(`- [${h.created_at}] ${h.author}${h.task_id ? ` (${h.task_id})` : ""}：${h.summary}`);
      if (h.test_result) lines.push(`  - 測試：${h.test_result}`);
      if (h.next_steps) lines.push(`  - 下一步：${h.next_steps}`);
      if (h.blockers) lines.push(`  - 卡點：${h.blockers}`);
    }
  }

  if (trackConflicts.length) {
    lines.push("", "## 3. 本軌道檔案碰撞警告");
    for (const c of trackConflicts) {
      lines.push(`- \`${c.file}\`：${c.tasks.map((t) => `${t.task_id}(${t.owner})`).join("、")}`);
    }
  }

  lines.push("", "## 4. 已鎖定決策（ADR）");
  for (const d of state.decisions || []) {
    lines.push(`- **${d.id} ${d.title}**：${d.summary}`);
  }

  lines.push("", "## 5. 必守規則與禁區");
  for (const r of state.ai_rules || []) {
    lines.push(`- ${r}`);
  }
  lines.push("");
  return lines.join("\n");
}

function renderSyncPromptMd(state) {
  const base = (state.base_url || "").replace(/\/$/, "");
  const trackList = [{ id: "all", name: "全端總覽" }, ...(state.tracks || [])];
  const rules = (state.ai_rules || []).map((r) => `- ${r}`).join("\n");
  const blocks = [
    `# ${state.project?.name || "智藥管家 SmartMed 2.0"} — 即時 AI 同步 Prompt`,
    "",
    `> 雲端即時網址：${base}/ ｜ MCP 端點：${base}/mcp ｜ 快照：${state.generated_at}`,
    "",
  ];
  for (const tr of trackList) {
    const tasks = (state.tasks || []).filter(
      (t) => t.status !== "done" && (tr.id === "all" || t.track === tr.id)
    );
    const tlines = tasks.length
      ? tasks.map((t) => `- [${t.id}] (${t.priority} / ${STATUS_LABELS[t.status] || t.status}) ${t.title}｜檔案：${(t.files || []).join(", ")}`).join("\n")
      : "- 目前無未完成任務。";
    const ctxUrl = tr.id === "all" ? `${base}/llms-full.txt` : `${base}/llms-track/${tr.id}.txt`;
    blocks.push(
      `### ${tr.name}開工 Prompt`,
      "",
      "```text",
      `你正在協作「${state.project?.name || "智藥管家 SmartMed 2.0"}」，負責軌道：【${tr.name}】。`,
      `請先讀取即時狀態：${ctxUrl} （或透過 MCP 呼叫 get_role_context）。`,
      "",
      `目前待辦任務：`,
      tlines,
      "",
      `必須遵守的團隊規則：`,
      rules,
      "",
      `動工前請先檢查 check_file_conflicts；完工後請呼叫 post_handoff 留下交接紀錄，並將任務設為 pending_review 等待人工確認（嚴禁設 done）。`,
      "```",
      ""
    );
  }
  return blocks.join("\n");
}

const MCP_TOOLS = [
  {
    name: "get_project_overview",
    description: "取得智藥管家 SmartMed 2.0 最新即時總覽（階段、Git、實測數據、各軌道負載、檔案衝突摘要、近期交接與動態）。",
    inputSchema: { type: "object", properties: {} },
  },
  {
    name: "list_tasks",
    description: "依分工軌道、狀態、負責人、優先級或關鍵字查詢即時任務清單。",
    inputSchema: {
      type: "object",
      properties: {
        track: { type: "string", enum: ["all", "ai-vision", "backend-data", "web-clinical", "android-app"] },
        status: { type: "string", enum: ["all", "todo", "in_progress", "pending_review", "blocked", "done"] },
        priority: { type: "string", enum: ["all", "P0", "P1", "P2"] },
        owner: { type: "string" },
        keyword: { type: "string" },
      },
    },
  },
  {
    name: "get_role_context",
    description: "取得指定組員軌道的完整開工上下文（待辦任務、近期 AI 交接、檔案碰撞警告、ADR 決策、開發禁區與共享資源）。",
    inputSchema: {
      type: "object",
      properties: {
        track: { type: "string", enum: ["all", "ai-vision", "backend-data", "web-clinical", "android-app"] },
      },
    },
  },
  {
    name: "get_api_routes",
    description: "搜尋後端 FastAPI 端點清單。",
    inputSchema: {
      type: "object",
      properties: {
        keyword: { type: "string" },
        method: { type: "string", enum: ["GET", "POST", "PUT", "DELETE"] },
      },
    },
  },
  {
    name: "get_db_schema",
    description: "查詢雙 SQLite（drugs.db / smartmed_app.db）資料表筆數與欄位結構，省去讀取整份長文件。",
    inputSchema: {
      type: "object",
      properties: {
        database: { type: "string", enum: ["all", "drugs", "app"] },
        table: { type: "string" },
        keyword: { type: "string" },
      },
    },
  },
  {
    name: "check_file_conflicts",
    description: "編輯檔案前先檢查是否有其他未完成任務正在修改相同檔案，避免組員間 Git 合併衝突。",
    inputSchema: {
      type: "object",
      properties: {
        files: { type: "array", items: { type: "string" } },
        exclude_task_id: { type: "string" },
      },
      required: ["files"],
    },
  },
  {
    name: "list_handoffs",
    description: "查詢組員與各 AI 留下的最新結構化交接紀錄（修改檔案、測試結果、下一步、卡點）。",
    inputSchema: {
      type: "object",
      properties: {
        track: { type: "string", enum: ["all", "ai-vision", "backend-data", "web-clinical", "android-app"] },
        task_id: { type: "string" },
        limit: { type: "integer", minimum: 1, maximum: 25 },
      },
    },
  },
  {
    name: "claim_task",
    description: "認領任務並設為進行中（需團隊口令），同時自動回傳潛在檔案碰撞提醒。",
    inputSchema: {
      type: "object",
      properties: {
        task_id: { type: "string" },
        owner: { type: "string" },
        notes: { type: "string" },
      },
      required: ["task_id", "owner"],
    },
  },
  {
    name: "submit_task_update",
    description: "更新任務狀態、備註或負責人（需團隊口令）。注意：AI 嚴禁自行設為 done，完工只能設為 pending_review 等待人工確認。",
    inputSchema: {
      type: "object",
      properties: {
        task_id: { type: "string" },
        status: { type: "string", enum: ["todo", "in_progress", "pending_review", "blocked"] },
        notes: { type: "string" },
        owner: { type: "string" },
        actor: { type: "string" },
      },
      required: ["task_id", "status"],
    },
  },
  {
    name: "post_handoff",
    description: "提交本次開發交接紀錄至團隊共享記憶（需團隊口令），讓其他組員與他們的 AI 立即接手。",
    inputSchema: {
      type: "object",
      properties: {
        author: { type: "string" },
        track: { type: "string", enum: ["all", "ai-vision", "backend-data", "web-clinical", "android-app"] },
        task_id: { type: "string" },
        summary: { type: "string" },
        changed_files: { type: "array", items: { type: "string" } },
        test_result: { type: "string" },
        next_steps: { type: "string" },
        blockers: { type: "string" },
      },
      required: ["author", "summary"],
    },
  },
  {
    name: "add_resource",
    description: "新增共享資源（連結、常用指令或檔案路徑）到雲端共享資源庫（需團隊口令）。",
    inputSchema: {
      type: "object",
      properties: {
        category: { type: "string" },
        title: { type: "string" },
        type: { type: "string", enum: ["link", "command", "path"] },
        url: { type: "string" },
        value: { type: "string" },
        desc: { type: "string" },
        added_by: { type: "string" },
      },
      required: ["category", "title", "type"],
    },
  },
];

const MCP_PROMPTS = [
  {
    name: "start_work",
    description: "產生指定軌道的標準開工 Prompt，內含即時待辦任務、近期交接與開發禁區。",
    arguments: [{ name: "track", description: "分工軌道（all / ai-vision / backend-data / web-clinical / android-app）", required: false }],
  },
  {
    name: "handoff_summary",
    description: "產生收尾交接指示，引導 AI 整理修改檔案、測試結果並以 pending_review 回報。",
    arguments: [{ name: "task_id", description: "任務編號，例如 T-006", required: false }],
  },
  {
    name: "human_review_checklist",
    description: "依據指定任務的驗收標準與檔案清單，產出給真人組員核對的驗收檢查表。",
    arguments: [{ name: "task_id", description: "待人工確認的任務編號，例如 T-001", required: true }],
  },
];

async function handleMcp(request, env, origin, ctx = null) {
  let msg;
  try {
    msg = await readBoundedJson(request);
  } catch (err) {
    const code = err instanceof Error && err.message === "PAYLOAD_TOO_LARGE" ? -32600 : -32700;
    return jsonRes({ jsonrpc: "2.0", id: null, error: { code, message: "Parse error" } }, 400);
  }

  if (!msg || typeof msg !== "object" || Array.isArray(msg) || typeof msg.method !== "string") {
    return jsonRes({ jsonrpc: "2.0", id: null, error: { code: -32600, message: "Invalid Request" } }, 400);
  }

  const hasId = Object.prototype.hasOwnProperty.call(msg, "id") && msg.id !== undefined;
  const id = hasId ? msg.id : null;
  const method = msg.method;
  const params = msg.params && typeof msg.params === "object" && !Array.isArray(msg.params) ? msg.params : {};

  if (!hasId || method.startsWith("notifications/")) {
    return new Response(null, { status: 202, headers: CORS_HEADERS });
  }
  if (method === "ping") {
    return jsonRes({ jsonrpc: "2.0", id, result: {} });
  }
  if (method === "initialize") {
    return jsonRes({
      jsonrpc: "2.0",
      id,
      result: {
        protocolVersion: "2025-03-26",
        capabilities: { tools: {}, resources: {}, prompts: {} },
        serverInfo: { name: "smartmed-team-hub", version: SERVER_VERSION },
      },
    });
  }
  if (method === "tools/list") {
    return jsonRes({ jsonrpc: "2.0", id, result: { tools: MCP_TOOLS } });
  }
  if (method === "prompts/list") {
    return jsonRes({ jsonrpc: "2.0", id, result: { prompts: MCP_PROMPTS } });
  }
  if (method === "prompts/get") {
    const name = params.name || "";
    const args = params.arguments && typeof params.arguments === "object" && !Array.isArray(params.arguments) ? params.arguments : {};
    const state = await buildLiveState(env, origin);

    if (name === "start_work") {
      const track = ALLOWED_TRACKS.has(args.track) ? args.track : "all";
      const text = track === "all" ? renderLlmsFullTxt(state) : renderTrackContextTxt(state, track);
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: {
          description: `智藥管家開工上下文（${track}）`,
          messages: [{ role: "user", content: { type: "text", text } }],
        },
      });
    }
    if (name === "handoff_summary") {
      const taskId = String(args.task_id || "T-XXX").trim();
      const text = [
        `請幫我完成任務 ${taskId} 的收尾交接：`,
        "1. 確認已執行離線測試：$env:SMARTMED_ENABLE_DINOV2='0'; $env:SMARTMED_ENABLE_VLM='0'; python -m unittest discover -s tests -q",
        "2. 呼叫 MCP post_handoff 寫入修改檔案、測試結果、下一步與卡點。",
        "3. 呼叫 MCP submit_task_update 將任務設為 pending_review（嚴禁設 done，須待人工驗收）。",
      ].join("\n");
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: {
          description: "任務交接與回報指引",
          messages: [{ role: "user", content: { type: "text", text } }],
        },
      });
    }
    if (name === "human_review_checklist") {
      const taskId = String(args.task_id || "").trim();
      const task = (state.tasks || []).find((t) => t.id === taskId);
      if (!task) {
        return jsonRes({ jsonrpc: "2.0", id, error: { code: -32602, message: `找不到任務：${taskId}` } });
      }
      const text = [
        `# 人工驗收檢查表：${task.id} ${task.title}`,
        `- 負責：${task.owner}｜軌道：${task.track}｜目前狀態：${STATUS_LABELS[task.status] || task.status}`,
        `- 驗收標準：${task.acceptance || "（未填寫）"}`,
        `- 相關檔案：${(task.files || []).join(", ") || "（未指定）"}`,
        `- 最新備註：${task.notes || "（無）"}`,
        "",
        "請逐項核對上述驗收標準與實際執行結果，全部確認通過後再於網頁點擊「人工確認完成」。",
      ].join("\n");
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: {
          description: `${task.id} 人工驗收清單`,
          messages: [{ role: "user", content: { type: "text", text } }],
        },
      });
    }
    return jsonRes({ jsonrpc: "2.0", id, error: { code: -32602, message: `Unknown prompt: ${name}` } });
  }

  if (method === "resources/list") {
    return jsonRes({
      jsonrpc: "2.0",
      id,
      result: {
        resources: [
          {
            uri: "smartmed://llms-full",
            name: "SmartMed 即時完整上下文",
            description: "含架構、API、資料庫、即時任務、近期交接、檔案碰撞警告、ADR 與開發禁區",
            mimeType: "text/markdown",
          },
          {
            uri: "smartmed://project-state",
            name: "SmartMed 即時狀態 JSON",
            description: "結構化即時專案狀態",
            mimeType: "application/json",
          },
          {
            uri: "smartmed://track/ai-vision",
            name: "AI 與辨識核心精簡上下文",
            description: "專注 ai-vision 軌道待辦、交接與共識",
            mimeType: "text/markdown",
          },
          {
            uri: "smartmed://track/backend-data",
            name: "後端 API 與資料庫精簡上下文",
            description: "專注 backend-data 軌道待辦、交接與共識",
            mimeType: "text/markdown",
          },
          {
            uri: "smartmed://track/web-clinical",
            name: "家屬 Web 與臨床規則精簡上下文",
            description: "專注 web-clinical 軌道待辦、交接與共識",
            mimeType: "text/markdown",
          },
          {
            uri: "smartmed://track/android-app",
            name: "Android 長輩端 App 精簡上下文",
            description: "專注 android-app 軌道待辦、交接與共識",
            mimeType: "text/markdown",
          },
        ],
      },
    });
  }

  if (method === "resources/read") {
    const uri = params.uri || "";
    const state = await buildLiveState(env, origin);
    if (uri === "smartmed://llms-full") {
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: { contents: [{ uri, mimeType: "text/markdown", text: renderLlmsFullTxt(state) }] },
      });
    }
    if (uri === "smartmed://project-state") {
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: { contents: [{ uri, mimeType: "application/json", text: JSON.stringify(state, null, 2) }] },
      });
    }
    const trackMatch = uri.match(/^smartmed:\/\/track\/([a-z0-9-]+)$/);
    if (trackMatch && ALLOWED_TRACKS.has(trackMatch[1])) {
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: { contents: [{ uri, mimeType: "text/markdown", text: renderTrackContextTxt(state, trackMatch[1]) }] },
      });
    }
    return jsonRes({ jsonrpc: "2.0", id, error: { code: -32002, message: `Unknown resource: ${uri}` } });
  }

  if (method === "tools/call") {
    const toolName = params.name;
    const args = params.arguments && typeof params.arguments === "object" && !Array.isArray(params.arguments) ? params.arguments : {};
    const state = await buildLiveState(env, origin);

    if (toolName === "get_project_overview") {
      const payload = {
        project: state.project,
        git: state.git,
        generated_at: state.generated_at,
        server_version: SERVER_VERSION,
        metrics: state.metrics,
        track_stats: state.track_stats,
        file_conflicts: state.file_conflicts,
        recent_handoffs: (state.handoffs || []).slice(0, 5),
        recent_activity: (state.activity_logs || []).slice(0, 10),
        mcp_url: state.mcp_url,
      };
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: { content: [{ type: "text", text: JSON.stringify(payload, null, 2) }] },
      });
    }

    if (toolName === "list_tasks") {
      const track = args.track || "all";
      const status = args.status || "all";
      const priority = args.priority || "all";
      const ownerKw = String(args.owner || "").trim().toLowerCase();
      const kw = String(args.keyword || "").trim().toLowerCase();
      const filtered = (state.tasks || []).filter((t) => {
        if (track !== "all" && t.track !== track) return false;
        if (status !== "all" && t.status !== status) return false;
        if (priority !== "all" && t.priority !== priority) return false;
        if (ownerKw && !String(t.owner || "").toLowerCase().includes(ownerKw)) return false;
        if (kw) {
          const hay = [t.id, t.title, t.notes, t.acceptance, ...(t.files || [])].join(" ").toLowerCase();
          if (!hay.includes(kw)) return false;
        }
        return true;
      });
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: { content: [{ type: "text", text: JSON.stringify(filtered, null, 2) }] },
      });
    }

    if (toolName === "get_role_context") {
      const track = args.track || "all";
      const tr = (state.tracks || []).find((x) => x.id === track);
      const payload = {
        role: tr ? tr.name : "全端總覽",
        project: state.project,
        metrics: state.metrics,
        open_tasks: (state.tasks || []).filter(
          (t) => t.status !== "done" && (track === "all" || t.track === track)
        ),
        recent_handoffs: (state.handoffs || []).filter(
          (h) => track === "all" || h.track === track || h.track === "all"
        ).slice(0, 8),
        file_conflicts: (state.file_conflicts || []).filter(
          (c) => track === "all" || c.tasks.some((t) => t.track === track)
        ),
        decisions: state.decisions || [],
        ai_rules: state.ai_rules || [],
        resources: state.resources || [],
      };
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: { content: [{ type: "text", text: JSON.stringify(payload, null, 2) }] },
      });
    }

    if (toolName === "get_api_routes") {
      const kw = String(args.keyword || "").trim().toLowerCase();
      const methodFilter = String(args.method || "").toUpperCase();
      const filtered = (state.routes || []).filter((r) => {
        if (methodFilter && r.method !== methodFilter) return false;
        if (!kw) return true;
        return `${r.method} ${r.path} ${r.group}`.toLowerCase().includes(kw);
      });
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: { content: [{ type: "text", text: JSON.stringify(filtered, null, 2) }] },
      });
    }

    if (toolName === "get_db_schema") {
      const dbFilter = args.database || "all";
      const tableFilter = String(args.table || "").trim().toLowerCase();
      const kw = String(args.keyword || "").trim().toLowerCase();
      const out = [];
      for (const key of ["drugs", "app"]) {
        if (dbFilter !== "all" && dbFilter !== key) continue;
        const db = (state.databases || {})[key];
        if (!db) continue;
        const matchedTables = (db.tables || []).filter((t) => {
          if (tableFilter && t.name.toLowerCase() !== tableFilter) return false;
          if (!kw) return true;
          const cols = (t.columns || []).map((c) => c.name).join(" ");
          return `${t.name} ${cols}`.toLowerCase().includes(kw);
        });
        out.push({
          database: key,
          path: db.path,
          label: db.label,
          size_mb: db.size_mb,
          tables: matchedTables,
        });
      }
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: { content: [{ type: "text", text: JSON.stringify(out, null, 2) }] },
      });
    }

    if (toolName === "check_file_conflicts") {
      const files = normalizeFilesList(args.files);
      const hits = checkRequestedFilesConflicts(files, state.tasks, String(args.exclude_task_id || ""));
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: {
          content: [{
            type: "text",
            text: JSON.stringify({
              checked_files: files,
              has_conflicts: hits.length > 0,
              conflicts: hits,
            }, null, 2),
          }],
        },
      });
    }

    if (toolName === "list_handoffs") {
      const track = args.track || "all";
      const taskId = String(args.task_id || "").trim();
      const limit = Math.max(1, Math.min(25, Number(args.limit) || 10));
      const filtered = (state.handoffs || []).filter((h) => {
        if (track !== "all" && h.track !== track && h.track !== "all") return false;
        if (taskId && h.task_id !== taskId) return false;
        return true;
      }).slice(0, limit);
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: { content: [{ type: "text", text: JSON.stringify(filtered, null, 2) }] },
      });
    }

    if (toolName === "claim_task") {
      if (!(await verifyPin(request, env))) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: { isError: true, content: [{ type: "text", text: "權限不足：請帶入 Authorization: Bearer <TEAM_PIN> 或 X-Team-Pin。" }] },
        });
      }
      const taskId = String(args.task_id || "").trim();
      const owner = String(args.owner || "").trim().slice(0, 40);
      if (!taskId || !owner) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: { isError: true, content: [{ type: "text", text: "必須提供 task_id 與 owner。" }] },
        });
      }
      const existing = await env.DB.prepare("SELECT * FROM tasks WHERE id = ?").bind(taskId).first();
      if (!existing) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: { isError: true, content: [{ type: "text", text: `找不到任務：${taskId}` }] },
        });
      }
      if (existing.status === "done" && Boolean(existing.human_verified)) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: {
            isError: true,
            content: [{ type: "text", text: `任務 ${taskId} 已由 ${existing.verified_by || "組員"} 人工確認完成，AI 不可重新認領或撤銷確認；如需重開請由真人組員於網頁點擊「撤銷確認」。` }],
          },
        });
      }
      const nextNotes = typeof args.notes === "string" && args.notes.trim() ? args.notes.trim().slice(0, 400) : existing.notes;
      await env.DB.prepare(
        "UPDATE tasks SET owner = ?, status = 'in_progress', human_verified = 0, verified_by = '', verified_at = '', notes = ?, updated_at = ? WHERE id = ?"
      )
        .bind(owner, nextNotes, taipeiNowFull(), taskId)
        .run();
      const progressSummary = await getTaskProgressSummary(env);
      await logActivity(env, owner, "claim_task", taskId, `認領任務並切換為進行中`, ctx, {
        origin,
        task_title: existing.title,
        track: existing.track,
        priority: existing.priority,
        owner,
        status_transition: `${STATUS_LABELS[existing.status] || existing.status} → 進行中`,
        acceptance: existing.acceptance,
        changed_files: safeJsonParse(existing.files_json, []),
        progress_summary: progressSummary,
      });
      const conflicts = checkRequestedFilesConflicts(safeJsonParse(existing.files_json, []), state.tasks, taskId);
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: {
          content: [{
            type: "text",
            text: JSON.stringify({ ok: true, task_id: taskId, owner, status: "in_progress", file_conflicts: conflicts }, null, 2),
          }],
        },
      });
    }

    if (toolName === "submit_task_update") {
      const ok = await verifyPin(request, env);
      if (!ok) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: {
            isError: true,
            content: [{ type: "text", text: "權限不足：請在 MCP headers 帶入 Authorization: Bearer <TEAM_PIN> 或 X-Team-Pin。" }],
          },
        });
      }
      if (args.status === "done") {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: {
            isError: true,
            content: [{ type: "text", text: "AI 不可自行將任務設為已完成（done）；請改填 pending_review 等待組員於網頁人工驗收確認。" }],
          },
        });
      }
      if (!ALLOWED_STATUSES.has(args.status)) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: {
            isError: true,
            content: [{ type: "text", text: `不允許的狀態值：${String(args.status)}` }],
          },
        });
      }
      const taskId = String(args.task_id || "").trim();
      const existing = await env.DB.prepare("SELECT * FROM tasks WHERE id = ?").bind(taskId).first();
      if (!existing) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: {
            isError: true,
            content: [{ type: "text", text: `找不到任務：${taskId}` }],
          },
        });
      }
      if (existing.status === "done" && Boolean(existing.human_verified)) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: {
            isError: true,
            content: [{ type: "text", text: `任務 ${taskId} 已由 ${existing.verified_by || "組員"} 人工確認完成，AI 不可覆寫或撤銷已確認任務；如需修改請由真人組員於網頁點擊「撤銷確認」。` }],
          },
        });
      }
      const nextNotes = typeof args.notes === "string" ? args.notes.trim().slice(0, 400) : existing.notes;
      const nextOwner = typeof args.owner === "string" && args.owner.trim() ? args.owner.trim().slice(0, 40) : existing.owner;
      const actor = String(args.actor || nextOwner || "AI MCP").slice(0, 40);
      await env.DB.prepare(
        "UPDATE tasks SET status = ?, owner = ?, human_verified = 0, verified_by = '', verified_at = '', notes = ?, updated_at = ? WHERE id = ?"
      )
        .bind(args.status, nextOwner, nextNotes, taipeiNowFull(), taskId)
        .run();
      const progressSummary = await getTaskProgressSummary(env);
      await logActivity(env, actor, "mcp_update", taskId, `狀態 → ${STATUS_LABELS[args.status] || args.status}${nextNotes ? `｜${nextNotes}` : ""}`, ctx, {
        origin,
        task_title: existing.title,
        track: existing.track,
        priority: existing.priority,
        owner: nextOwner,
        status_transition: `${STATUS_LABELS[existing.status] || existing.status} → ${STATUS_LABELS[args.status] || args.status}`,
        acceptance: existing.acceptance,
        notes: nextNotes,
        changed_files: safeJsonParse(existing.files_json, []),
        progress_summary: progressSummary,
      });
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: {
          content: [{ type: "text", text: JSON.stringify({ ok: true, task_id: taskId, status: args.status, owner: nextOwner, notes: nextNotes }, null, 2) }],
        },
      });
    }

    if (toolName === "post_handoff") {
      if (!(await verifyPin(request, env))) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: { isError: true, content: [{ type: "text", text: "權限不足：請帶入 Authorization: Bearer <TEAM_PIN> 或 X-Team-Pin。" }] },
        });
      }
      const author = String(args.author || "").trim().slice(0, 40);
      const summary = String(args.summary || "").trim().slice(0, 500);
      if (!author || !summary) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: { isError: true, content: [{ type: "text", text: "必須提供 author 與 summary。" }] },
        });
      }
      await ensureBoostTables(env);
      const track = ALLOWED_TRACKS.has(args.track) ? args.track : "all";
      const taskId = String(args.task_id || "").trim().slice(0, 40);
      const changedFiles = normalizeFilesList(args.changed_files);
      const testResult = String(args.test_result || "").trim().slice(0, 200);
      const nextSteps = String(args.next_steps || "").trim().slice(0, 400);
      const blockers = String(args.blockers || "").trim().slice(0, 300);
      const now = taipeiNowFull();

      const ins = await env.DB.prepare(
        `INSERT INTO handoffs (author, track, task_id, summary, changed_files_json, test_result, next_steps, blockers, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`
      )
        .bind(author, track, taskId, summary, JSON.stringify(changedFiles), testResult, nextSteps, blockers, now)
        .run();
      await logActivity(env, author, "post_handoff", taskId || track, summary.slice(0, 500), ctx, {
        origin,
        track,
        changed_files: changedFiles,
        test_result: testResult,
        next_steps: nextSteps,
        blockers,
      });
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: {
          content: [{
            type: "text",
            text: JSON.stringify({ ok: true, handoff_id: ins.meta?.last_row_id || null, created_at: now }, null, 2),
          }],
        },
      });
    }

    if (toolName === "add_resource") {
      if (!(await verifyPin(request, env))) {
        return jsonRes({
          jsonrpc: "2.0",
          id,
          result: { isError: true, content: [{ type: "text", text: "權限不足：請帶入 Authorization: Bearer <TEAM_PIN> 或 X-Team-Pin。" }] },
        });
      }
      const category = String(args.category || "團隊補充").trim().slice(0, 40);
      const title = String(args.title || "").trim().slice(0, 120);
      const type = ALLOWED_RESOURCE_TYPES.has(args.type) ? args.type : "link";
      const urlVal = String(args.url || "").trim().slice(0, 500);
      const valText = String(args.value || "").trim().slice(0, 500);
      const desc = String(args.desc || "").trim().slice(0, 300);
      const addedBy = String(args.added_by || "AI MCP").trim().slice(0, 40);
      if (!title) {
        return jsonRes({ jsonrpc: "2.0", id, result: { isError: true, content: [{ type: "text", text: "資源標題不可為空。" }] } });
      }
      if (type === "link" && !isSafeHttpUrl(urlVal)) {
        return jsonRes({ jsonrpc: "2.0", id, result: { isError: true, content: [{ type: "text", text: "連結類型必須為有效的 http:// 或 https:// 網址。" }] } });
      }
      if (type !== "link" && !valText) {
        return jsonRes({ jsonrpc: "2.0", id, result: { isError: true, content: [{ type: "text", text: "指令或路徑類型必須提供 value 內容。" }] } });
      }
      await ensureBoostTables(env);
      const now = taipeiNowFull();
      const ins = await env.DB.prepare(
        `INSERT INTO shared_resources (category, title, type, url, value, desc, added_by, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
      )
        .bind(category, title, type, type === "link" ? urlVal : "", type === "link" ? "" : valText, desc, addedBy, now)
        .run();
      await logActivity(env, addedBy, "add_resource", category, `新增資源：${title}`, ctx, {
        origin,
        resource_target: type === "link" ? urlVal : valText,
        resource_desc: desc,
      });
      return jsonRes({
        jsonrpc: "2.0",
        id,
        result: {
          content: [{ type: "text", text: JSON.stringify({ ok: true, resource_id: ins.meta?.last_row_id || null }, null, 2) }],
        },
      });
    }

    return jsonRes({ jsonrpc: "2.0", id, error: { code: -32601, message: `Unknown tool: ${toolName}` } });
  }

  return jsonRes({ jsonrpc: "2.0", id, error: { code: -32601, message: `Unknown method: ${method}` } });
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const { pathname } = url;

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    try {
      if (pathname === "/mcp" && request.method === "GET") {
        return jsonRes({
          name: "smartmed-team-hub",
          version: SERVER_VERSION,
          protocolVersion: "2025-03-26",
          transport: "streamable-http",
          tools_count: MCP_TOOLS.length,
          prompts_count: MCP_PROMPTS.length,
          usage: "POST JSON-RPC 2.0 requests to this endpoint. Mutations require Authorization: Bearer <TEAM_PIN> or X-Team-Pin.",
        });
      }

      if (pathname === "/mcp" && request.method === "POST") {
        return await handleMcp(request, env, url.origin, ctx);
      }

      if (pathname === "/brand/avatar.png" && (request.method === "GET" || request.method === "HEAD")) {
        const bytes = getDiscordAvatarBytes();
        return new Response(request.method === "HEAD" ? null : bytes, {
          status: 200,
          headers: {
            "Access-Control-Allow-Origin": "*",
            "Content-Type": "image/png",
            "Cache-Control": "public, max-age=86400",
          },
        });
      }

      if ((pathname === "/" || pathname === "/index.html") && request.method === "GET") {
        const htmlRow = await env.DB.prepare("SELECT value_json FROM hub_meta WHERE key = 'html_page'").first();
        if (!htmlRow || !htmlRow.value_json) {
          return textRes("<h1>SmartMed Hub 尚未推送頁面</h1><p>請先執行 python tools/sync_hub.py --push。</p>", "text/html; charset=utf-8", 503);
        }
        return textRes(htmlRow.value_json, "text/html; charset=utf-8");
      }

      if (pathname === "/api/health" && request.method === "GET") {
        const ver = await computeStateVersion(env);
        return jsonRes({
          ok: true,
          service: "smartmed-team-hub",
          server_version: SERVER_VERSION,
          storage: "cloudflare_d1",
          discord_configured: isValidDiscordWebhookUrl(env.DISCORD_WEBHOOK_URL),
          ...ver,
        });
      }

      if (pathname === "/api/version" && request.method === "GET") {
        const ver = await computeStateVersion(env);
        return jsonRes(ver);
      }

      if ((pathname === "/api/state" || pathname === "/project-state.json") && request.method === "GET") {
        const state = await buildLiveState(env, url.origin);
        return jsonRes(state);
      }

      if (pathname === "/api/activity" && request.method === "GET") {
        const actRes = await env.DB.prepare(
          "SELECT id, actor, action, target_id, detail, created_at FROM activity_logs ORDER BY id DESC LIMIT 30"
        ).all();
        return jsonRes({ items: actRes.results || [] });
      }

      if (pathname === "/api/conflicts" && request.method === "GET") {
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ items: state.file_conflicts || [] });
      }

      if (pathname === "/api/handoffs" && request.method === "GET") {
        const rows = await safeQueryAll(env, "SELECT * FROM handoffs ORDER BY id DESC LIMIT 25");
        return jsonRes({ items: rows.map(rowToHandoff) });
      }

      if (pathname === "/api/bug-reports" && request.method === "GET") {
        const statusFilter = String(url.searchParams.get("status") || "").trim().toLowerCase();
        const rows = statusFilter === "open" || statusFilter === "resolved"
          ? await safeQueryAll(env, "SELECT * FROM bug_reports WHERE status = ? ORDER BY id DESC LIMIT 100", statusFilter)
          : await safeQueryAll(env, "SELECT * FROM bug_reports ORDER BY id DESC LIMIT 100");
        const reports = rows.map(rowToBugReport);
        const openCount = reports.filter((b) => b.status !== "resolved").length;
        return jsonRes({ total: reports.length, open_count: openCount, reports });
      }

      if (pathname === "/api/bug-reports" && request.method === "POST") {
        if (!(await verifyBugIngest(request, env))) {
          return jsonRes({ error: "需要有效的回報驗證金鑰或團隊口令" }, 401);
        }
        const body = await readBoundedJson(request);
        const description = String(body.description || "").trim().slice(0, 2000);
        const logExcerpt = String(body.log_excerpt || "").trim().slice(0, 4000);
        if (!description && !logExcerpt) {
          return jsonRes({ error: "請填寫問題說明或附上錯誤紀錄" }, 400);
        }
        const reporterName = String(body.reporter_name || "").trim().slice(0, 60);
        const rawCat = String(body.category || "other").trim().toLowerCase();
        const category = Object.prototype.hasOwnProperty.call(BUG_CATEGORY_LABELS, rawCat) ? rawCat : "other";
        const screenName = String(body.screen_name || "").trim().slice(0, 80);
        const appVersion = String(body.app_version || "").trim().slice(0, 40);
        const deviceModel = String(body.device_model || "").trim().slice(0, 80);
        const androidSdk = String(body.android_sdk || "").trim().slice(0, 32);
        const serverUrl = String(body.server_url || "").trim().slice(0, 200);
        const deviceId = String(body.device_id || "").trim().slice(0, 128);
        const sourceReportId = Number(body.source_report_id || 0) || 0;
        const createdAt = String(body.created_at || taipeiNowFull()).trim().slice(0, 40) || taipeiNowFull();

        await ensureBoostTables(env);
        const ins = await env.DB.prepare(
          `INSERT INTO bug_reports
           (source_report_id, device_id, reporter_name, category, screen_name, description,
            app_version, device_model, android_sdk, server_url, log_excerpt, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)`
        )
          .bind(sourceReportId, deviceId, reporterName, category, screenName, description, appVersion, deviceModel, androidSdk, serverUrl, logExcerpt, createdAt)
          .run();
        const newId = Number(ins.meta?.last_row_id || 0);
        const reportRow = await env.DB.prepare("SELECT * FROM bug_reports WHERE id = ?").bind(newId).first();
        const report = reportRow ? rowToBugReport(reportRow) : { id: newId, status: "open", category, description };
        const catLabel = BUG_CATEGORY_LABELS[category] || category;
        await logActivity(
          env,
          reporterName || "組員",
          "bug_report",
          `#${newId}`,
          `[${catLabel}] ${description || logExcerpt.slice(0, 120)}`,
          ctx,
          {
            origin: url.origin,
            category,
            screen_name: screenName,
            app_version: appVersion,
            device_model: deviceModel,
            android_sdk: androidSdk,
            description,
            log_excerpt: logExcerpt,
          }
        );
        return jsonRes({ ok: true, report }, 201);
      }

      const bugMatch = pathname.match(/^\/api\/bug-reports\/(\d+)$/);
      if (bugMatch && request.method === "PATCH") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        await ensureBoostTables(env);
        const bugId = Number(bugMatch[1]);
        const existing = await env.DB.prepare("SELECT * FROM bug_reports WHERE id = ?").bind(bugId).first();
        if (!existing) {
          return jsonRes({ error: "找不到這筆測試回報" }, 404);
        }
        const body = await readBoundedJson(request);
        const nextStatus = body.status === "open" ? "open" : "resolved";
        const resolvedBy = String(body.resolved_by || body.actor || "團隊成員").trim().slice(0, 40) || "團隊成員";
        const resolvedNote = String(body.resolved_note || "").trim().slice(0, 400);
        const resolvedAt = nextStatus === "resolved" ? taipeiNowFull() : "";

        await env.DB.prepare(
          "UPDATE bug_reports SET status = ?, resolved_by = ?, resolved_note = ?, resolved_at = ? WHERE id = ?"
        )
          .bind(nextStatus, nextStatus === "resolved" ? resolvedBy : "", nextStatus === "resolved" ? resolvedNote : "", resolvedAt, bugId)
          .run();
        const updatedRow = await env.DB.prepare("SELECT * FROM bug_reports WHERE id = ?").bind(bugId).first();
        const report = updatedRow ? rowToBugReport(updatedRow) : null;
        await logActivity(
          env,
          resolvedBy,
          nextStatus === "resolved" ? "bug_resolved" : "update_task",
          `#${bugId}`,
          nextStatus === "resolved"
            ? `已標記測試回報 #${bugId} 為已修正${resolvedNote ? `：${resolvedNote}` : ""}`
            : `已重新開啟測試回報 #${bugId}`,
          ctx,
          { origin: url.origin, resolved_note: resolvedNote }
        );
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, report, state });
      }

      if (pathname === "/llms.txt" && request.method === "GET") {
        const state = await buildLiveState(env, url.origin);
        return textRes(renderLlmsTxt(state));
      }

      if (pathname === "/llms-full.txt" && request.method === "GET") {
        const state = await buildLiveState(env, url.origin);
        return textRes(renderLlmsFullTxt(state));
      }

      const trackTxtMatch = pathname.match(/^\/llms-track\/([a-z0-9-]+)\.txt$/);
      if (trackTxtMatch && request.method === "GET") {
        const trackId = trackTxtMatch[1];
        if (!ALLOWED_TRACKS.has(trackId)) {
          return textRes(`未知的軌道：${trackId}（可用：ai-vision, backend-data, web-clinical, android-app）`, "text/plain; charset=utf-8", 404);
        }
        const state = await buildLiveState(env, url.origin);
        return textRes(renderTrackContextTxt(state, trackId));
      }

      if (pathname === "/sync-prompt.md" && request.method === "GET") {
        const state = await buildLiveState(env, url.origin);
        return textRes(renderSyncPromptMd(state), "text/markdown; charset=utf-8");
      }

      if (pathname === "/api/auth/session" && request.method === "GET") {
        const unlocked = await verifySessionCookie(request, env);
        return jsonRes({ ok: true, unlocked });
      }

      if (pathname === "/api/auth/check" && request.method === "POST") {
        const ok = await verifyHeaderPinOnly(request, env);
        if (!ok) return jsonRes({ ok: false, error: "團隊口令錯誤" }, 401);
        const token = await createSessionToken(env.TEAM_PIN);
        const isHttps = url.protocol === "https:";
        return jsonRes(
          { ok: true, unlocked: true },
          200,
          { "Set-Cookie": buildSessionCookieHeader(token, isHttps) }
        );
      }

      if (pathname === "/api/auth/logout" && request.method === "POST") {
        const isHttps = url.protocol === "https:";
        return jsonRes(
          { ok: true, unlocked: false },
          200,
          { "Set-Cookie": buildClearSessionCookieHeader(isHttps) }
        );
      }

      // --- Protected Mutations (Require TEAM_PIN) ---

      if (pathname === "/api/tasks" && request.method === "POST") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const body = await readBoundedJson(request);
        const title = String(body.title || "").trim();
        if (!title) return jsonRes({ error: "任務標題不可為空" }, 400);

        const allIdsRes = await env.DB.prepare("SELECT id, sort_order FROM tasks").all();
        let maxNum = 0;
        let maxSort = 0;
        for (const r of allIdsRes.results || []) {
          const n = parseInt(String(r.id || "").replace(/\D+/g, ""), 10) || 0;
          if (n > maxNum) maxNum = n;
          if ((r.sort_order || 0) > maxSort) maxSort = r.sort_order;
        }
        const newId = `T-${String(maxNum + 1).padStart(3, "0")}`;
        const rawTrack = typeof body.track === "string" && body.track.trim() ? body.track.trim() : "backend-data";
        if (!ALLOWED_TRACKS.has(rawTrack)) {
          return jsonRes({ error: `無效的分工軌道：${rawTrack}（可用：ai-vision / backend-data / web-clinical / android-app）` }, 400);
        }
        const rawStatus = String(body.status || "todo");
        const safeStatus = rawStatus === "done" ? "pending_review" : (ALLOWED_STATUSES.has(rawStatus) ? rawStatus : "todo");
        const pri = ALLOWED_PRIORITIES.has(body.priority) ? body.priority : "P1";
        const files = normalizeFilesList(body.files);
        const now = taipeiNowFull();

        await env.DB.prepare(
          `INSERT INTO tasks (id, title, track, owner, status, human_verified, verified_by, verified_at, priority, files_json, acceptance, notes, sort_order, updated_at)
           VALUES (?, ?, ?, ?, ?, 0, '', '', ?, ?, ?, ?, ?, ?)`
        )
          .bind(
            newId,
            title.slice(0, 120),
            rawTrack,
            String(body.owner || "待認領").trim().slice(0, 40) || "待認領",
            safeStatus,
            pri,
            JSON.stringify(files),
            String(body.acceptance || "").trim().slice(0, 300),
            String(body.notes || "").trim().slice(0, 400),
            maxSort + 10,
            now
          )
          .run();

        const progressSummary = await getTaskProgressSummary(env);
        await logActivity(env, body.actor || "組員", "create_task", newId, `新增任務：${title.slice(0, 80)}`, ctx, {
          origin: url.origin,
          task_title: title.slice(0, 120),
          track: rawTrack,
          priority: pri,
          owner: String(body.owner || "待認領").trim().slice(0, 40) || "待認領",
          status_transition: `新增 → ${STATUS_LABELS[safeStatus] || safeStatus}`,
          acceptance: String(body.acceptance || "").trim().slice(0, 300),
          notes: String(body.notes || "").trim().slice(0, 400),
          changed_files: files,
          progress_summary: progressSummary,
        });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, id: newId, state }, 201);
      }

      const verifyMatch = pathname.match(/^\/api\/tasks\/([A-Za-z0-9_-]+)\/verify$/);
      if (verifyMatch && request.method === "POST") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const taskId = verifyMatch[1];
        const body = await readBoundedJson(request);
        const existing = await env.DB.prepare("SELECT * FROM tasks WHERE id = ?").bind(taskId).first();
        if (!existing) return jsonRes({ error: `找不到任務：${taskId}` }, 404);

        const now = taipeiNowFull();
        if (body.action === "confirm") {
          const reviewer = String(body.reviewer || "").trim().slice(0, 40);
          if (!reviewer) return jsonRes({ error: "請填寫人工確認人姓名" }, 400);
          const verifiedAt = taipeiNow();
          await env.DB.prepare(
            "UPDATE tasks SET status = 'done', human_verified = 1, verified_by = ?, verified_at = ?, updated_at = ? WHERE id = ?"
          )
            .bind(reviewer, verifiedAt, now, taskId)
            .run();
          const progressSummary = await getTaskProgressSummary(env);
          await logActivity(env, reviewer, "human_confirm", taskId, `人工確認完成（${verifiedAt}）`, ctx, {
            origin: url.origin,
            task_title: existing.title,
            track: existing.track,
            priority: existing.priority,
            owner: existing.owner,
            status_transition: `${STATUS_LABELS[existing.status] || existing.status} → 已人工確認完成`,
            acceptance: existing.acceptance,
            changed_files: safeJsonParse(existing.files_json, []),
            progress_summary: progressSummary,
          });
        } else if (body.action === "request_changes") {
          const reviewer = String(body.reviewer || body.actor || "").trim().slice(0, 40);
          const reason = String(body.reason || "").trim().slice(0, 240);
          if (!reviewer) return jsonRes({ error: "請填寫退回確認人姓名" }, 400);
          if (!reason) return jsonRes({ error: "請填寫退回修改原因" }, 400);
          const prefix = `[退回修改 - ${reviewer}] ${reason}`;
          const nextNotes = existing.notes ? `${prefix}｜${existing.notes}`.slice(0, 400) : prefix;
          await env.DB.prepare(
            "UPDATE tasks SET status = 'in_progress', human_verified = 0, verified_by = '', verified_at = '', notes = ?, updated_at = ? WHERE id = ?"
          )
            .bind(nextNotes, now, taskId)
            .run();
          const progressSummary = await getTaskProgressSummary(env);
          await logActivity(env, reviewer, "request_changes", taskId, `退回修改：${reason}`, ctx, {
            origin: url.origin,
            task_title: existing.title,
            track: existing.track,
            priority: existing.priority,
            owner: existing.owner,
            status_transition: `${STATUS_LABELS[existing.status] || existing.status} → 進行中（退回修改）`,
            acceptance: existing.acceptance,
            reason,
            changed_files: safeJsonParse(existing.files_json, []),
            progress_summary: progressSummary,
          });
        } else if (body.action === "revert") {
          const actor = String(body.actor || body.reviewer || "組員").trim().slice(0, 40);
          await env.DB.prepare(
            "UPDATE tasks SET status = 'pending_review', human_verified = 0, verified_by = '', verified_at = '', updated_at = ? WHERE id = ?"
          )
            .bind(now, taskId)
            .run();
          const progressSummary = await getTaskProgressSummary(env);
          await logActivity(env, actor, "revert_review", taskId, "退回待人工確認", ctx, {
            origin: url.origin,
            task_title: existing.title,
            track: existing.track,
            priority: existing.priority,
            owner: existing.owner,
            status_transition: `${STATUS_LABELS[existing.status] || existing.status} → 待人工確認`,
            progress_summary: progressSummary,
          });
        } else {
          return jsonRes({ error: "無效的 action（僅支援 confirm / request_changes / revert）" }, 400);
        }

        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, task_id: taskId, state });
      }

      const taskItemMatch = pathname.match(/^\/api\/tasks\/([A-Za-z0-9_-]+)$/);
      if (taskItemMatch && request.method === "PATCH") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const taskId = taskItemMatch[1];
        const body = await readBoundedJson(request);
        const existing = await env.DB.prepare("SELECT * FROM tasks WHERE id = ?").bind(taskId).first();
        if (!existing) return jsonRes({ error: `找不到任務：${taskId}` }, 404);

        let nextStatus = existing.status;
        let nextVerified = existing.human_verified;
        let nextVerifiedBy = existing.verified_by;
        let nextVerifiedAt = existing.verified_at;
        let forcedDowngrade = false;

        if (typeof body.status === "string") {
          if (body.status === "done") {
            nextStatus = "pending_review";
            nextVerified = 0;
            nextVerifiedBy = "";
            nextVerifiedAt = "";
            forcedDowngrade = true;
          } else if (ALLOWED_STATUSES.has(body.status)) {
            nextStatus = body.status;
            nextVerified = 0;
            nextVerifiedBy = "";
            nextVerifiedAt = "";
          } else {
            return jsonRes({ error: `不允許的狀態值：${body.status}` }, 400);
          }
        }

        if (body.track !== undefined && !ALLOWED_TRACKS.has(body.track)) {
          return jsonRes({ error: `無效的分工軌道：${String(body.track)}` }, 400);
        }
        if (body.priority !== undefined && !ALLOWED_PRIORITIES.has(body.priority)) {
          return jsonRes({ error: `無效的優先級：${String(body.priority)}` }, 400);
        }

        const nextTitle = typeof body.title === "string" && body.title.trim() ? body.title.trim().slice(0, 120) : existing.title;
        const nextTrack = typeof body.track === "string" ? body.track : existing.track;
        const nextNotes = typeof body.notes === "string" ? body.notes.trim().slice(0, 400) : existing.notes;
        const nextOwner = typeof body.owner === "string" ? (body.owner.trim().slice(0, 40) || "待認領") : existing.owner;
        const nextPriority = typeof body.priority === "string" ? body.priority : existing.priority;
        const nextAcceptance = typeof body.acceptance === "string" ? body.acceptance.trim().slice(0, 300) : existing.acceptance;
        const nextFilesJson = body.files !== undefined ? JSON.stringify(normalizeFilesList(body.files)) : existing.files_json;
        const now = taipeiNowFull();

        await env.DB.prepare(
          `UPDATE tasks SET title = ?, track = ?, status = ?, human_verified = ?, verified_by = ?, verified_at = ?,
           notes = ?, owner = ?, priority = ?, acceptance = ?, files_json = ?, updated_at = ? WHERE id = ?`
        )
          .bind(
            nextTitle,
            nextTrack,
            nextStatus,
            nextVerified,
            nextVerifiedBy,
            nextVerifiedAt,
            nextNotes,
            nextOwner,
            nextPriority,
            nextAcceptance,
            nextFilesJson,
            now,
            taskId
          )
          .run();

        const detailParts = [];
        if (nextTitle !== existing.title) detailParts.push(`標題 → ${nextTitle.slice(0, 40)}`);
        if (nextTrack !== existing.track) detailParts.push(`軌道 → ${nextTrack}`);
        if (nextPriority !== existing.priority) detailParts.push(`優先級 → ${nextPriority}`);
        if (typeof body.status === "string" && nextStatus !== existing.status) {
          detailParts.push(`狀態 → ${STATUS_LABELS[nextStatus] || nextStatus}`);
        }
        if (forcedDowngrade) detailParts.push("(已強制轉待人工確認)");
        if (typeof body.owner === "string" && nextOwner !== existing.owner) {
          detailParts.push(`負責 → ${nextOwner}`);
        }
        if (typeof body.notes === "string" && nextNotes !== existing.notes) {
          detailParts.push(`備註：${nextNotes}`);
        }
        const progressSummary = await getTaskProgressSummary(env);
        await logActivity(env, body.actor || "組員", "update_task", taskId, detailParts.join("｜") || "更新任務內容", ctx, {
          origin: url.origin,
          task_title: nextTitle,
          track: nextTrack,
          priority: nextPriority,
          owner: nextOwner,
          status_transition: nextStatus !== existing.status ? `${STATUS_LABELS[existing.status] || existing.status} → ${STATUS_LABELS[nextStatus] || nextStatus}` : "",
          acceptance: nextAcceptance,
          notes: nextNotes,
          changed_files: safeJsonParse(nextFilesJson, []),
          progress_summary: progressSummary,
        });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, task_id: taskId, forced_downgrade: forcedDowngrade, state });
      }

      if (taskItemMatch && request.method === "DELETE") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const taskId = taskItemMatch[1];
        const existing = await env.DB.prepare("SELECT * FROM tasks WHERE id = ?").bind(taskId).first();
        if (!existing) return jsonRes({ error: `找不到任務：${taskId}` }, 404);
        const actor = String(url.searchParams.get("actor") || "組員").slice(0, 40);
        await env.DB.prepare("DELETE FROM tasks WHERE id = ?").bind(taskId).run();
        const progressSummary = await getTaskProgressSummary(env);
        await logActivity(env, actor, "delete_task", taskId, `刪除任務：${existing.title}`, ctx, {
          origin: url.origin,
          task_title: existing.title,
          track: existing.track,
          priority: existing.priority,
          owner: existing.owner,
          progress_summary: progressSummary,
        });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, deleted_id: taskId, state });
      }

      if (pathname === "/api/handoffs" && request.method === "POST") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const body = await readBoundedJson(request);
        const author = String(body.author || body.actor || "").trim().slice(0, 40);
        const summary = String(body.summary || "").trim().slice(0, 500);
        if (!author) return jsonRes({ error: "請填寫交接人姓名" }, 400);
        if (!summary) return jsonRes({ error: "請填寫本次交接摘要" }, 400);

        await ensureBoostTables(env);
        const track = ALLOWED_TRACKS.has(body.track) ? body.track : "all";
        const taskId = String(body.task_id || "").trim().slice(0, 40);
        const changedFiles = normalizeFilesList(body.changed_files);
        const testResult = String(body.test_result || "").trim().slice(0, 200);
        const nextSteps = String(body.next_steps || "").trim().slice(0, 400);
        const blockers = String(body.blockers || "").trim().slice(0, 300);
        const now = taipeiNowFull();

        const ins = await env.DB.prepare(
          `INSERT INTO handoffs (author, track, task_id, summary, changed_files_json, test_result, next_steps, blockers, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`
        )
          .bind(author, track, taskId, summary, JSON.stringify(changedFiles), testResult, nextSteps, blockers, now)
          .run();
        await logActivity(env, author, "post_handoff", taskId || track, summary.slice(0, 500), ctx, {
          origin: url.origin,
          track,
          changed_files: changedFiles,
          test_result: testResult,
          next_steps: nextSteps,
          blockers,
        });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, id: ins.meta?.last_row_id || null, state }, 201);
      }

      const handoffDelMatch = pathname.match(/^\/api\/handoffs\/(\d+)$/);
      if (handoffDelMatch && request.method === "DELETE") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        await ensureBoostTables(env);
        const hid = Number(handoffDelMatch[1]);
        const existing = await env.DB.prepare("SELECT author, summary, task_id FROM handoffs WHERE id = ?").bind(hid).first();
        if (!existing) return jsonRes({ error: "找不到該筆交接紀錄" }, 404);
        await env.DB.prepare("DELETE FROM handoffs WHERE id = ?").bind(hid).run();
        const actor = String(url.searchParams.get("actor") || "組員").slice(0, 40);
        await logActivity(env, actor, "delete_handoff", existing.task_id || `#${hid}`, `移除交接紀錄：${String(existing.summary || "").slice(0, 60)}`, ctx, { origin: url.origin });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, deleted_id: hid, state });
      }

      if (pathname === "/api/resources" && request.method === "POST") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const body = await readBoundedJson(request);
        const category = String(body.category || "團隊補充").trim().slice(0, 40);
        const title = String(body.title || "").trim().slice(0, 120);
        const type = ALLOWED_RESOURCE_TYPES.has(body.type) ? body.type : "link";
        const urlVal = String(body.url || "").trim().slice(0, 500);
        const valText = String(body.value || "").trim().slice(0, 500);
        const desc = String(body.desc || "").trim().slice(0, 300);
        const addedBy = String(body.added_by || body.actor || "組員").trim().slice(0, 40);

        if (!title) return jsonRes({ error: "資源標題不可為空" }, 400);
        if (type === "link" && !isSafeHttpUrl(urlVal)) {
          return jsonRes({ error: "連結類型必須為有效的 http:// 或 https:// 網址" }, 400);
        }
        if (type !== "link" && !valText) {
          return jsonRes({ error: "指令或路徑類型必須填寫內容" }, 400);
        }

        await ensureBoostTables(env);
        const now = taipeiNowFull();
        const ins = await env.DB.prepare(
          `INSERT INTO shared_resources (category, title, type, url, value, desc, added_by, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)`
        )
          .bind(category, title, type, type === "link" ? urlVal : "", type === "link" ? "" : valText, desc, addedBy, now)
          .run();
        await logActivity(env, addedBy, "add_resource", category, `新增資源：${title}`, ctx, {
          origin: url.origin,
          resource_target: type === "link" ? urlVal : valText,
          resource_desc: desc,
        });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, id: ins.meta?.last_row_id || null, state }, 201);
      }

      const resDelMatch = pathname.match(/^\/api\/resources\/(\d+)$/);
      if (resDelMatch && request.method === "DELETE") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        await ensureBoostTables(env);
        const rid = Number(resDelMatch[1]);
        const existing = await env.DB.prepare("SELECT title, category FROM shared_resources WHERE id = ?").bind(rid).first();
        if (!existing) return jsonRes({ error: "找不到該筆雲端資源" }, 404);
        await env.DB.prepare("DELETE FROM shared_resources WHERE id = ?").bind(rid).run();
        const actor = String(url.searchParams.get("actor") || "組員").slice(0, 40);
        await logActivity(env, actor, "delete_resource", existing.category || `#${rid}`, `移除雲端資源：${existing.title || ""}`, ctx, { origin: url.origin });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, deleted_id: rid, state });
      }

      if (pathname === "/api/decisions" && request.method === "POST") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const body = await readBoundedJson(request);
        const title = String(body.title || "").trim().slice(0, 120);
        const summary = String(body.summary || "").trim().slice(0, 400);
        const reason = String(body.reason || "").trim().slice(0, 400);
        const proposedBy = String(body.proposed_by || body.actor || "團隊共識").trim().slice(0, 40);
        if (!title || !summary) {
          return jsonRes({ error: "決策標題與摘要不可為空" }, 400);
        }
        await ensureBoostTables(env);
        const curState = await buildLiveState(env, url.origin);
        let adrId = String(body.id || "").trim().toUpperCase();
        if (!/^ADR-\d{2,3}$/.test(adrId)) {
          let maxNum = 0;
          for (const d of curState.decisions || []) {
            const n = parseInt(String(d.id || "").replace(/\D+/g, ""), 10) || 0;
            if (n > maxNum) maxNum = n;
          }
          adrId = `ADR-${String(maxNum + 1).padStart(2, "0")}`;
        }
        const now = taipeiNowFull();
        await env.DB.prepare(
          `INSERT INTO decisions (id, title, status, summary, reason, proposed_by, created_at)
           VALUES (?, ?, 'locked', ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET title = excluded.title, summary = excluded.summary, reason = excluded.reason, proposed_by = excluded.proposed_by`
        )
          .bind(adrId, title, summary, reason, proposedBy, now)
          .run();
        await logActivity(env, proposedBy, "add_decision", adrId, `新增決策：${title}`, ctx, {
          origin: url.origin,
          decision_summary: summary,
          decision_reason: reason,
        });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, id: adrId, state }, 201);
      }

      const decDelMatch = pathname.match(/^\/api\/decisions\/([A-Za-z0-9_-]+)$/);
      if (decDelMatch && request.method === "DELETE") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        await ensureBoostTables(env);
        const did = decDelMatch[1].toUpperCase();
        const existing = await env.DB.prepare("SELECT title FROM decisions WHERE id = ?").bind(did).first();
        if (!existing) return jsonRes({ error: "找不到該筆雲端決策（內建鎖定決策請透過 Git 調整）" }, 404);
        await env.DB.prepare("DELETE FROM decisions WHERE id = ?").bind(did).run();
        const actor = String(url.searchParams.get("actor") || "組員").slice(0, 40);
        await logActivity(env, actor, "delete_decision", did, `移除雲端決策：${existing.title || did}`, ctx, { origin: url.origin });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, deleted_id: did, state });
      }

      if (pathname === "/api/git-event" && request.method === "POST") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const body = await readBoundedJson(request);
        const eventType = body.event_type === "pull_request" ? "pull_request" : "push";
        const action = eventType === "pull_request" ? "pr_event" : "git_push";
        const actor = String(body.actor || "GitHub Actions").trim().slice(0, 40) || "GitHub Actions";
        const branch = String(body.branch || "unknown").trim().slice(0, 80) || "unknown";
        const commit = String(body.commit || "").trim().slice(0, 12);
        const commitMsg = String(body.commit_msg || "").trim().slice(0, 200);
        const compareUrl = isSafeHttpUrl(body.compare_url) ? String(body.compare_url).trim().slice(0, 500) : "";
        const prNumber = String(body.pr_number || "").trim().slice(0, 12);
        const prAction = String(body.pr_action || "").trim().slice(0, 30);
        const prTitle = String(body.pr_title || "").trim().slice(0, 200);
        const prBase = String(body.pr_base || "main").trim().slice(0, 60);
        const diffStat = String(body.diff_stat || "").trim().slice(0, 160);
        const zhSummary = String(body.zh_summary || "").trim().slice(0, 600);
        const commits = normalizeCommitsList(body.commits);
        const changedFiles = normalizeFilesList(body.changed_files);
        const track = inferTrackFromFiles(changedFiles);

        const curState = await buildLiveState(env, url.origin);
        const actorLow = actor.toLowerCase();
        const conflicts = checkRequestedFilesConflicts(changedFiles, curState.tasks).filter((c) => {
          if (c.status !== "in_progress") return false;
          const ownerLow = String(c.owner || "").trim().toLowerCase();
          if (!ownerLow || ownerLow === "待認領") return true;
          return ownerLow !== actorLow;
        });

        const targetId = eventType === "pull_request" && prNumber ? `PR #${prNumber}` : branch;
        const summary = eventType === "pull_request"
          ? `[PR #${prNumber || "?"} ${prAction || "update"}] ${prTitle || commitMsg || "更新"}`
          : `[${branch}${commit ? `@${commit}` : ""}] ${commitMsg || "推送程式碼"}`;
        const detail = `${summary}${changedFiles.length ? `（${changedFiles.length} 檔）` : ""}${conflicts.length ? ` · ⚠️ 與 ${conflicts.map((c) => c.task_id).join("/")} 撞檔` : ""}`.slice(0, 300);

        let handoffCreated = false;
        if (body.create_handoff !== false && changedFiles.length > 0) {
          await ensureBoostTables(env);
          const recentRows = await safeQueryAll(env, "SELECT summary FROM handoffs ORDER BY id DESC LIMIT 10");
          const commitTag = commit ? `@${commit}` : "";
          const isDuplicate = commitTag
            ? recentRows.some((r) => String(r.summary || "").includes(commitTag))
            : recentRows.some((r) => String(r.summary || "") === summary);
          if (!isDuplicate) {
            const nextSteps = conflicts.length
              ? `請注意與 ${conflicts.map((c) => `${c.task_id}(${c.owner})`).join("、")} 修改重疊檔案，編輯前先協調。`
              : "";
            await env.DB.prepare(
              `INSERT INTO handoffs (author, track, task_id, summary, changed_files_json, test_result, next_steps, blockers, created_at)
               VALUES (?, ?, ?, ?, ?, '', ?, '', ?)`
            )
              .bind(actor, track, eventType === "pull_request" && prNumber ? `PR#${prNumber}` : "", summary.slice(0, 500), JSON.stringify(changedFiles), nextSteps.slice(0, 400), taipeiNowFull())
              .run();
            handoffCreated = true;
          }
        }

        await logActivity(env, actor, action, targetId, detail, ctx, {
          origin: url.origin,
          track,
          branch,
          commit,
          compare_url: compareUrl,
          changed_files: changedFiles,
          conflicts,
          diff_stat: diffStat,
          commits,
          pr_action: prAction,
          pr_base: prBase,
          commit_msg: commitMsg || prTitle,
          zh_summary: zhSummary,
        });

        const state = await buildLiveState(env, url.origin);
        return jsonRes({
          ok: true,
          action,
          branch,
          conflicts,
          handoff_created: handoffCreated,
          state,
        }, 201);
      }

      if (pathname === "/api/integrations/discord/test" && request.method === "POST") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const configured = isValidDiscordWebhookUrl(env.DISCORD_WEBHOOK_URL);
        if (!configured) {
          return jsonRes({ ok: false, configured: false, error: "尚未設定 DISCORD_WEBHOOK_URL Secret" }, 400);
        }
        const body = await readBoundedJson(request).catch(() => ({}));
        const actor = String(body.actor || "團隊成員").trim().slice(0, 40) || "團隊成員";
        const payload = formatDiscordPayload({
          actor,
          action: "discord_test",
          targetId: "HUB",
          detail: "SmartMed Hub 即時通知連線正常！之後驗收、推送程式、PR 動態與撞檔提醒都會自動推到這裡。",
          extra: { origin: url.origin },
          origin: url.origin,
        });
        const res = await dispatchDiscordNotification({ ...env, __AWAIT_WEBHOOK_FOR_TEST: true }, null, payload);
        return jsonRes({ ok: Boolean(res.sent), configured: true, status: res.status || 0 }, res.sent ? 200 : 502);
      }

      if (pathname === "/api/sync-snapshot" && request.method === "POST") {
        if (!(await verifyPin(request, env))) {
          return jsonRes({ error: "需要有效的團隊口令" }, 401);
        }
        const body = await readBoundedJson(request, 1024 * 1024);
        const now = taipeiNowFull();
        const htmlPage = typeof body.html_page === "string" ? body.html_page : "";
        const snapshotTasks = Array.isArray(body.tasks) ? body.tasks : [];
        const snapshotCopy = { ...body };
        delete snapshotCopy.tasks;
        delete snapshotCopy.activity_logs;
        delete snapshotCopy.handoffs;
        delete snapshotCopy.html_page;

        await env.DB.prepare(
          `INSERT INTO hub_meta (key, value_json, updated_at) VALUES ('snapshot', ?, ?)
           ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at`
        )
          .bind(JSON.stringify(snapshotCopy), now)
          .run();

        let htmlUpdated = false;
        if (htmlPage.includes("<!doctype html>") || htmlPage.includes("<!DOCTYPE html>")) {
          await env.DB.prepare(
            `INSERT INTO hub_meta (key, value_json, updated_at) VALUES ('html_page', ?, ?)
             ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at`
          )
            .bind(htmlPage, now)
            .run();
          htmlUpdated = true;
        }

        let insertedCount = 0;
        for (let i = 0; i < snapshotTasks.length; i++) {
          const t = snapshotTasks[i];
          if (!t || !t.id || !t.title) continue;
          const safeStatus = t.status === "done" ? "pending_review" : (ALLOWED_STATUSES.has(t.status) ? t.status : "todo");
          const res = await env.DB.prepare(
            `INSERT OR IGNORE INTO tasks (id, title, track, owner, status, human_verified, verified_by, verified_at, priority, files_json, acceptance, notes, sort_order, updated_at)
             VALUES (?, ?, ?, ?, ?, 0, '', '', ?, ?, ?, ?, ?, ?)`
          )
            .bind(
              String(t.id),
              String(t.title),
              String(t.track || "backend-data"),
              String(t.owner || "待認領"),
              safeStatus,
              ALLOWED_PRIORITIES.has(t.priority) ? t.priority : "P1",
              JSON.stringify(normalizeFilesList(t.files)),
              String(t.acceptance || ""),
              String(t.notes || ""),
              (i + 1) * 10,
              now
            )
            .run();
          if (res.meta && res.meta.changes > 0) insertedCount++;
        }

        await logActivity(env, "sync_hub.py", "sync_snapshot", "HUB", `更新程式碼快照（新增 ${insertedCount} 筆任務，頁面更新=${htmlUpdated}，保留雲端既有任務狀態）`, ctx, { origin: url.origin, silent_notify: body.silent_notify === true });
        const state = await buildLiveState(env, url.origin);
        return jsonRes({ ok: true, inserted_tasks: insertedCount, html_updated: htmlUpdated, state });
      }

      return jsonRes({ error: "Not found", path: pathname }, 404);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (msg === "PAYLOAD_TOO_LARGE") {
        return jsonRes({ error: "請求內容過大" }, 413);
      }
      if (msg === "INVALID_JSON") {
        return jsonRes({ error: "JSON 格式錯誤" }, 400);
      }
      console.error(JSON.stringify({ message: "unhandled_error", path: pathname, error: msg }));
      return jsonRes({ error: "伺服器暫時發生錯誤" }, 500);
    }
  },
};
