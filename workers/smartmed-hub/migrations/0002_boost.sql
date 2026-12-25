CREATE TABLE IF NOT EXISTS handoffs (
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
);

CREATE INDEX IF NOT EXISTS idx_handoffs_created_at ON handoffs(id DESC);
CREATE INDEX IF NOT EXISTS idx_handoffs_track ON handoffs(track);
CREATE INDEX IF NOT EXISTS idx_handoffs_task_id ON handoffs(task_id);

CREATE TABLE IF NOT EXISTS shared_resources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  category TEXT NOT NULL,
  title TEXT NOT NULL,
  type TEXT NOT NULL DEFAULT 'link',
  url TEXT NOT NULL DEFAULT '',
  value TEXT NOT NULL DEFAULT '',
  desc TEXT NOT NULL DEFAULT '',
  added_by TEXT NOT NULL DEFAULT '組員',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decisions (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'locked',
  summary TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '',
  proposed_by TEXT NOT NULL DEFAULT '團隊共識',
  created_at TEXT NOT NULL
);
