// 智藥管家 SmartMed 2.0 — 雲端協作平台與遠端 MCP Server 參考設定
// 實際部署與 D1 資料庫建立透過 Cloudflare API / cf CLI 完成
export default {
  name: "smartmed-hub",
  compatibilityDate: "2026-12-25",
  compatibilityFlags: ["nodejs_compat"],
  entrypoint: "./src/index.js",
  observability: {
    enabled: true,
    logs: { enabled: true, headSamplingRate: 1 },
    traces: { enabled: true, headSamplingRate: 0.1 },
  },
  bindings: {
    DB: {
      type: "d1",
      databaseName: "smartmed-hub-db",
      databaseId: "e54b8f45-7f47-45ca-a538-c4af13f473e4",
    },
    // TEAM_PIN and DISCORD_WEBHOOK_URL are configured strictly as Worker Secrets, never in source control.
  },
};
