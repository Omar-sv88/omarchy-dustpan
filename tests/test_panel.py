"""What the panel's history, settings and saved selection rely on."""

import os
import unittest
from unittest import mock

from test_safety import Fake, ident  # sets up sys.path

from dustpan import fsafe, plan as plans
from dustpan.targets import Target


class Panel(Fake):
    def trash_one(self, rel="Downloads/old.iso", text="first"):
        path = self.put(rel, text)
        guard = fsafe.Guard(self.ctx())
        return path, [fsafe.trash(guard, str(path), ident(str(path))), str(path)]

    def test_undo_does_not_bring_back_a_different_file_with_a_reused_name(self):
        first, entry = self.trash_one()
        trash = self.home / ".local/share/Trash"
        (trash / "files" / entry[0]).unlink()
        (trash / "info" / f"{entry[0]}.trashinfo").unlink()
        other, _ = self.trash_one("Documents/old.iso", "second")
        with self.assertRaises(fsafe.Refused):
            fsafe.restore(fsafe.Guard(self.ctx()), *entry)
        self.assertFalse(first.exists())

    def test_history_says_what_can_still_be_restored(self):
        _, entry = self.trash_one()
        plans.record_history(self.ctx(), "a" * 16, 0, [], [entry])
        self.assertEqual(plans.recent(self.ctx())[0]["restorable"], 1)
        plans.undo(self.ctx(), "a" * 16)
        self.assertEqual(plans.recent(self.ctx())[0]["restorable"], 0)

    def test_remember_keeps_what_the_scan_did_not_show(self):
        targets = [Target(i, "s", "regen", i, None) for i in ("shown", "hidden", "dropped")]
        plan = {"targets": [{"id": "shown", "perItem": False}, {"id": "dropped", "perItem": False}]}
        ctx = self.ctx()
        with mock.patch.object(plans, "all_targets", return_value=targets), \
                mock.patch.object(plans, "load", return_value=plan):
            plans.remember(ctx, "x", ["shown"])
        self.assertEqual(self.ctx().config["selection"], ["hidden", "shown"])

    def scan_file(self):
        ctx = self.ctx()
        os.makedirs(ctx.state_dir, exist_ok=True)
        item = lambda path, size: {"path": path, "bytes": size, "key": path or "cmd"}
        entry = lambda i, items: {"id": i, "items": items, "busy": [], "selected": True,
                                  "bytes": sum(x["bytes"] for x in items)}
        plans.write_json(f"{ctx.state_dir}/last-scan.json", {"targets": [
            entry("caches", [item(f"{self.home}/.cache/a", 5), item(f"{self.home}/.cache/b", 7)]),
            entry("images", [item(None, 11)])]})

    def test_the_stored_scan_leaves_out_what_was_excluded_since(self):
        self.scan_file()
        ctx = self.ctx()
        ctx.config["exclude"] = [f"{self.home}/.cache/a", "images"]
        ctx.save_config()
        found = plans.last_scan(self.ctx())
        self.assertEqual([(e["id"], e["bytes"]) for e in found["targets"]], [("caches", 7)])
        self.assertEqual(found["selectedBytes"], 7)

    def test_the_stored_scan_is_dropped_after_cleaning(self):
        self.scan_file()
        plans.record_history(self.ctx(), "a" * 16, 0, [], [])
        self.assertIsNone(plans.last_scan(self.ctx()))

    def test_settings_are_bounded(self):
        for key, value in (("pacman_keep", "0"), ("stale_days", "-1"), ("large_mb", "9" * 9),
                           ("project_dirs", "../etc"), ("project_dirs", ".ssh"), ("exclude", "x")):
            with self.assertRaises(ValueError, msg=(key, value)):
                self.ctx().set(key, value)
        self.ctx().set("pacman_keep", "3")
        self.assertEqual(self.ctx().config["pacman_keep"], 3)

    def test_project_candidates_skip_hidden_links_and_personal_folders(self):
        for rel in ("Work/a", ".secret/a", "Documents/a"):
            self.put(rel)
        os.symlink("/", self.home / "link")
        self.assertEqual(self.ctx().project_candidates(), ["Work"])


if __name__ == "__main__":
    unittest.main()
