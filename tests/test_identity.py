"""What was approved is what gets removed: something else under the same name stays."""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dustpan import fsafe, system, targets  # noqa: E402
from test_safety import Fake  # noqa: E402


def ident(path):
    info = os.lstat(path)
    return [info.st_dev, info.st_ino]


class Replaced(Fake):
    """Swapped after the rescan, before the removal."""

    def swap(self, path):
        """Put something else where path is, keeping the approved one next to it."""
        folder = path.is_dir()
        os.rename(path, f"{path}.approved")
        return self.put(f"{path.relative_to(self.home)}/mine" if folder else str(path.relative_to(self.home)), "mine")

    def guard(self):
        return fsafe.Guard(self.ctx())

    def assert_kept(self, newcomer):
        self.assertEqual(newcomer.read_text(), "mine")
        self.assertEqual([p.name for p in self.home.rglob(".dustpan-*")], [])

    def test_a_replaced_file_or_folder_is_not_deleted(self):
        for rel in (".cache/one", ".cache/dir/a"):
            path = self.put(rel)
            path = path.parent if rel.endswith("/a") else path
            approved = ident(path)
            newcomer = self.swap(path)
            result = fsafe.remove(self.guard(), str(path), approved)
            self.assertEqual(result.removed, 0)
            self.assertTrue(result.skipped)
            self.assert_kept(newcomer)

    def test_a_replaced_folder_is_not_emptied(self):
        path = self.put(".cache/dir/a").parent
        approved = ident(path)
        newcomer = self.swap(path)
        result = fsafe.remove(self.guard(), str(path), approved, contents_only=True)
        self.assertTrue(result.skipped)
        self.assert_kept(newcomer)

    def test_a_replaced_entry_is_not_trashed(self):
        path = self.put("Downloads/old.iso")
        approved = ident(path)
        newcomer = self.swap(path)
        with self.assertRaises(fsafe.Refused):
            fsafe.trash(self.guard(), str(path), approved)
        self.assert_kept(newcomer)

    def test_no_identity_removes_nothing(self):
        path = self.put(".cache/one")
        self.assertEqual(fsafe.remove(self.guard(), str(path), None).removed, 0)
        with self.assertRaises(fsafe.Refused):
            fsafe.trash(self.guard(), str(path), None)
        self.assertTrue(path.exists())

    def late_swap(self, path, action):
        """Swap between the last look and the rename that takes the entry."""
        real, swapped = fsafe.rename_noreplace, []

        def rename(*args, **kwargs):
            if not swapped:
                swapped.append(self.swap(path))
            return real(*args, **kwargs)

        with mock.patch.object(fsafe, "rename_noreplace", rename):
            action()
        return swapped[0]

    def test_a_swap_at_the_last_moment_is_put_back(self):
        path = self.put(".cache/one")
        approved = ident(path)
        newcomer = self.late_swap(path, lambda: fsafe.remove(self.guard(), str(path), approved))
        self.assert_kept(newcomer)

    def test_a_swap_at_the_last_moment_leaves_the_trash_empty(self):
        path = self.put("Downloads/old.iso")
        approved = ident(path)

        def action():
            with self.assertRaises(fsafe.Refused):
                fsafe.trash(self.guard(), str(path), approved)

        newcomer = self.late_swap(path, action)
        self.assert_kept(newcomer)
        self.assertEqual(os.listdir(self.home / ".local/share/Trash/info"), [])

    def test_a_replaced_entry_is_not_even_moved(self):
        path = self.put("Downloads/old.iso")
        approved = ident(path)
        self.swap(path)
        with mock.patch.object(fsafe, "rename_noreplace") as rename:
            with self.assertRaises(fsafe.Refused):
                fsafe.trash(self.guard(), str(path), approved)
        rename.assert_not_called()

    def test_a_folder_swapped_as_it_is_opened_is_not_emptied(self):
        path = self.put(".cache/dir/a").parent
        approved, real, swapped = ident(path), fsafe._open_child, []

        def open_child(parent_fd, name):
            if not swapped:
                swapped.append(self.swap(path))
            return real(parent_fd, name)

        with mock.patch.object(fsafe, "_open_child", open_child):
            fsafe.remove(self.guard(), str(path), approved)
        self.assert_kept(swapped[0])

    def test_putting_back_never_replaces_a_newer_file(self):
        path = self.put(".cache/one")
        approved, real, calls = ident(path), fsafe.rename_noreplace, []

        def rename(*args):
            calls.append(args)
            if len(calls) == 1:
                self.swap(path)
            else:
                path.write_text("newest")
            return real(*args)

        with mock.patch.object(fsafe, "rename_noreplace", rename):
            result = fsafe.remove(self.guard(), str(path), approved)
        self.assertEqual(path.read_text(), "newest")
        self.assertEqual([p.read_text() for p in path.parent.glob(".dustpan-*")], ["mine"])
        self.assertIn("now named .dustpan-", result.failed[0])

    def test_cleaning_passes_the_scanned_identity(self):
        for clean in (targets.delete_items, targets.trash_items, targets.empty_items):
            path = self.put(f".cache/{clean.__name__}/a").parent
            item = targets.Item(str(path), "x", 1)
            newcomer = self.swap(path)
            clean(None, self.ctx(), self.guard(), [item])
            self.assert_kept(newcomer)

    def test_tool_folders_deleted_by_hand_must_be_the_scanned_ones(self):
        folder = self.put(".cache/uv/a").parent
        target = system.tool_target("uv", "uv cache", "uv", lambda c: [f"{c.cache}/uv"], ["uv"])
        ctx = self.ctx()
        items = target.scan(ctx, self.guard())
        newcomer = self.swap(folder)
        target.clean_fn(target, ctx, self.guard(), items)
        self.assert_kept(newcomer)


del Fake

if __name__ == "__main__":
    unittest.main()
