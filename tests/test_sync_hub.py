import pathlib
import tempfile
import unittest

from tools import sync_hub


class TestSyncHub(unittest.TestCase):
    def test_normalize_tasks_enforces_human_gate(self):
        raw = [
            {"id": "T-1", "title": "Fake Done", "status": "done", "human_verified": False, "verified_by": "AI"},
            {"id": "T-2", "title": "Real Done", "status": "done", "human_verified": True, "verified_by": "Frank", "verified_at": "2026-12-25 10:00"},
            {"id": "T-3", "title": "Still Open", "status": "in_progress", "human_verified": True, "verified_by": "Stale"},
        ]
        out = sync_hub.normalize_tasks(raw)
        self.assertEqual(out[0]["status"], "pending_review")
        self.assertFalse(out[0]["human_verified"])
        self.assertEqual(out[0]["verified_by"], "")

        self.assertEqual(out[1]["status"], "done")
        self.assertTrue(out[1]["human_verified"])
        self.assertEqual(out[1]["verified_by"], "Frank")

        self.assertEqual(out[2]["status"], "in_progress")
        self.assertFalse(out[2]["human_verified"])
        self.assertEqual(out[2]["verified_by"], "")

    def test_compute_file_conflicts_ignores_done_tasks(self):
        tasks = [
            {"id": "T-1", "title": "A", "owner": "B", "track": "backend-data", "status": "in_progress", "files": ["server/clinical/kb.py"]},
            {"id": "T-2", "title": "B", "owner": "C", "track": "backend-data", "status": "pending_review", "files": ["server/clinical/kb.py"]},
            {"id": "T-3", "title": "C", "owner": "D", "track": "ai-vision", "status": "done", "files": ["server/vision/pill_verify.py"]},
            {"id": "T-4", "title": "D", "owner": "E", "track": "ai-vision", "status": "todo", "files": ["server/vision/pill_verify.py"]},
        ]
        conflicts = sync_hub.compute_file_conflicts(tasks)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["file"], "server/clinical/kb.py")
        self.assertEqual(conflicts[0]["severity"], "high")

    def test_merge_pulled_cloud_state_preserves_verified_and_dedups(self):
        local_progress = {
            "project": {"name": "SmartMed"},
            "tasks": [{"id": "T-001", "title": "Old", "track": "backend-data", "status": "pending_review", "human_verified": False}],
            "resources": [{"category": "雲端", "title": "GitHub", "type": "link", "url": "https://github.com/a", "desc": "repo"}],
            "decisions": [{"id": "ADR-01", "title": "D1", "status": "locked", "summary": "S1", "reason": "R1"}],
        }
        cloud_state = {
            "tasks": [
                {"id": "T-001", "title": "Old", "track": "backend-data", "status": "done", "human_verified": True, "verified_by": "Frank", "verified_at": "2026-12-25 12:00", "files": []},
                {"id": "T-002", "title": "Cloud New", "track": "ai-vision", "status": "done", "human_verified": False, "files": []},
            ],
            "resources": [
                {"category": "雲端", "title": "GitHub", "type": "link", "url": "https://github.com/a", "desc": "dup"},
                {"category": "模型", "title": "Drive", "type": "link", "url": "https://drive.google.com/x", "desc": "new", "editable": True},
            ],
            "decisions": [
                {"id": "ADR-01", "title": "D1", "status": "locked", "summary": "S1", "reason": "R1"},
                {"id": "ADR-02", "title": "D2", "status": "locked", "summary": "S2", "reason": "R2"},
            ],
            "handoffs": [{"author": "組員 B", "summary": "完成 OCR 測試"}],
        }
        merged, handoffs = sync_hub.merge_pulled_cloud_state(local_progress, cloud_state)
        self.assertEqual(len(merged["tasks"]), 2)
        self.assertTrue(merged["tasks"][0]["human_verified"])
        self.assertEqual(merged["tasks"][0]["verified_by"], "Frank")
        # T-002 had human_verified=False so must be downgraded to pending_review
        self.assertEqual(merged["tasks"][1]["status"], "pending_review")
        self.assertEqual(len(merged["resources"]), 2)
        self.assertEqual(len(merged["decisions"]), 2)
        self.assertEqual(len(handoffs), 1)

    def test_inject_state_into_html_escapes_script_close(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "index.html"
            p.write_text(
                f"<script>\n{sync_hub.EMBED_START}\nconst EMBEDDED_STATE = {{}};\n{sync_hub.EMBED_END}\n</script>",
                encoding="utf-8",
            )
            ok = sync_hub.inject_state_into_html({"note": "</script><img src=x>"}, html_path=p)
            self.assertTrue(ok)
            content = p.read_text(encoding="utf-8")
            self.assertNotIn("</script><img", content)
            self.assertIn("<\\/script>", content)

    def test_render_llms_track_txt_contains_only_track_tasks(self):
        state = {
            "project": {"name": "智藥管家", "stage": "Stage 1", "repo_url": "https://example.test", "pages_url": "https://hub.example.test/"},
            "git": {"branch": "frank", "commit": "abc", "commit_msg": "msg"},
            "generated_at": "2026-12-25 12:00 +08:00",
            "tracks": [
                {"id": "ai-vision", "name": "AI 與辨識核心", "scope": "OCR"},
                {"id": "android-app", "name": "Android 長輩端 App", "scope": "App"},
            ],
            "tasks": [
                {"id": "T-1", "title": "視覺任務", "track": "ai-vision", "owner": "Frank", "status": "todo", "priority": "P0", "files": ["a.py"]},
                {"id": "T-2", "title": "安卓任務", "track": "android-app", "owner": "Android 組員", "status": "in_progress", "priority": "P1", "files": ["b.java"]},
            ],
            "handoffs": [],
            "file_conflicts": [],
            "decisions": [{"id": "ADR-01", "title": "決策一", "summary": "內容"}],
            "ai_rules": ["規則一"],
        }
        txt = sync_hub.render_llms_track_txt(state, "android-app", "https://hub.example.test/")
        self.assertIn("T-2", txt)
        self.assertIn("安卓任務", txt)
        self.assertNotIn("視覺任務", txt)

    def test_merge_pulled_cloud_state_preserves_local_only_tasks_by_default(self):
        local_progress = {
            "tasks": [
                {"id": "T-001", "title": "Shared", "track": "backend-data", "status": "in_progress", "human_verified": False},
                {"id": "T-099", "title": "Local Unpushed", "track": "ai-vision", "status": "todo", "human_verified": False},
            ],
            "resources": [],
            "decisions": [{"id": "ADR-01", "title": "Old", "status": "locked", "summary": "S1", "reason": "R1"}],
        }
        cloud_state = {
            "tasks": [
                {"id": "T-001", "title": "Shared", "track": "backend-data", "status": "done", "human_verified": True, "verified_by": "Frank", "verified_at": "2026-12-25 13:00", "files": []},
            ],
            "resources": [],
            "decisions": [
                {"id": "ADR-01", "title": "Updated", "status": "locked", "summary": "S1-new", "reason": "R1", "editable": True},
            ],
            "handoffs": [],
        }
        merged, _ = sync_hub.merge_pulled_cloud_state(local_progress, cloud_state)
        ids = [t["id"] for t in merged["tasks"]]
        self.assertEqual(ids, ["T-001", "T-099"])
        self.assertEqual(merged["decisions"][0]["title"], "Updated")

        overwritten, _ = sync_hub.merge_pulled_cloud_state(local_progress, cloud_state, overwrite_local_tasks=True)
        self.assertEqual([t["id"] for t in overwritten["tasks"]], ["T-001"])

    def test_compute_file_conflicts_normalizes_windows_and_dot_slash_paths(self):
        tasks = [
            {"id": "T-1", "title": "A", "owner": "B", "track": "backend-data", "status": "in_progress", "files": ["server/clinical/kb.py"]},
            {"id": "T-2", "title": "B", "owner": "C", "track": "backend-data", "status": "todo", "files": ["./server\\clinical\\kb.py"]},
        ]
        conflicts = sync_hub.compute_file_conflicts(tasks)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["file"], "server/clinical/kb.py")

    def test_classify_route_maps_pills_endpoints(self):
        self.assertEqual(sync_hub._classify_route("/api/v2/pills/aruco-mat.png"), "診所記憶與藥丸核對")
        self.assertEqual(sync_hub._classify_route("/api/v2/pills/multi-packet-enroll"), "診所記憶與藥丸核對")

    def test_build_git_event_payload_normalizes_and_dedups_files(self):
        payload = sync_hub.build_git_event_payload(
            event_type="push",
            actor="teammate-b",
            branch="feat/test",
            commit="abcdef123456789",
            commit_msg="update pill verifier",
            compare_url="https://github.com/example/repo/compare/a..b",
            changed_files="./server\\vision\\pill_verify.py\nserver/vision/pill_verify.py,server/main.py",
            diff_stat="2 files changed, 30 insertions(+), 5 deletions(-)",
            commits="abc1234|Frank|fix lookup\ndef5678|Teammate B|add unit tests",
            pr_base="main",
        )
        self.assertEqual(payload["event_type"], "push")
        self.assertEqual(payload["commit"], "abcdef123456")
        self.assertEqual(payload["changed_files"], ["server/vision/pill_verify.py", "server/main.py"])
        self.assertEqual(payload["diff_stat"], "2 files changed, 30 insertions(+), 5 deletions(-)")
        self.assertEqual(len(payload["commits"]), 2)
        self.assertEqual(payload["commits"][0]["sha"], "abc1234")
        self.assertEqual(payload["commits"][1]["author"], "Teammate B")
        self.assertEqual(payload["pr_base"], "main")
        self.assertTrue(payload["create_handoff"])


if __name__ == "__main__":
    unittest.main()
