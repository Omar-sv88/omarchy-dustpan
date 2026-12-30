"""The disk explorer: sizes only, never across links or volumes."""

import os
import unittest

from test_safety import Fake  # sets up sys.path

from dustpan import explore, plan as plans

MIB = 1024 * 1024


class Explore(Fake):
    def look(self, path=None, **options):
        found = explore.explore(self.ctx(), str(path) if path else None, **options)
        return found, {e["name"]: e for e in found["entries"]}

    def data(self, rel, size=2 * MIB, base=None):
        path = (base or self.home) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(os.urandom(size))
        return path

    def mount(self, point):
        with open(self.mounts, "a") as handle:
            handle.write(f"2 1 0:2 / {point} rw - ext4 x rw\n")

    def test_folders_add_up_and_the_biggest_comes_first(self):
        self.data("big/a/b")
        self.data("small/a", 1000)
        found, entries = self.look()
        self.assertGreaterEqual(entries["big"]["bytes"], 2 * MIB)
        self.assertEqual(found["entries"][0]["name"], "big")

    def test_links_are_not_followed(self):
        self.data("outside", base=self.system)
        os.symlink(self.system, self.home / "link")
        _, entries = self.look()
        self.assertEqual(entries["link"]["kind"], "link")
        self.assertLess(entries["link"]["bytes"], MIB)

    def test_links_inside_a_folder_are_not_followed_either(self):
        outside = self.data("outside/a", base=self.system)
        (self.home / "d").mkdir()
        os.symlink(outside.parent, self.home / "d/folder")
        os.symlink(outside, self.home / "d/file")
        _, entries = self.look()
        self.assertLess(entries["d"]["bytes"], MIB)

    def test_a_mount_inside_is_not_measured(self):
        self.data("usb/film")
        self.mount(str(self.home / "usb"))
        found, entries = self.look()
        self.assertEqual((entries["usb"]["kind"], entries["usb"]["bytes"]), ("volume", -1))
        self.assertLess(found["bytes"], MIB)

    def test_a_mount_further_down_is_left_out_of_its_parent(self):
        self.data("media/usb/film")
        self.mount(str(self.home / "media/usb"))
        _, entries = self.look()
        self.assertLess(entries["media"]["bytes"], MIB)

    def test_a_hard_link_counts_once(self):
        first = self.data("d/one")
        os.link(first, self.home / "d/two")
        _, entries = self.look()
        self.assertLess(entries["d"]["bytes"], 3 * MIB)

    def test_a_shared_file_is_counted_in_the_same_folder_every_time(self):
        first = self.data("top/b-project/file")
        for name in ("a-store", "c-other"):
            (self.home / "top" / name).mkdir()
            os.link(first, self.home / "top" / name / "file")
        sizes = lambda found: {n: e["bytes"] >= MIB for n, e in found[1].items()}
        expected = {"a-store": True, "b-project": False, "c-other": False}
        self.assertEqual(sizes(self.look(self.home / "top", refresh=True)), expected)
        self.look(refresh=True)
        self.assertEqual(sizes(self.look(self.home / "top")), expected)

    def test_a_walk_of_another_volume_is_not_reused(self):
        self.data("d/a")
        self.look()
        device = os.lstat(self.home).st_dev
        self.assertIsNotNone(explore.cached(self.ctx(), str(self.home / "d"), device))
        self.assertIsNone(explore.cached(self.ctx(), str(self.home / "d"), device + 1))

    def test_a_folder_that_cannot_be_read_marks_the_total(self):
        self.data("d/locked/a")
        os.chmod(self.home / "d/locked", 0)
        self.addCleanup(os.chmod, self.home / "d/locked", 0o700)
        _, entries = self.look()
        self.assertTrue(entries["d"]["partial"])

    def test_going_deeper_reuses_the_walk_and_refresh_does_not(self):
        inner = self.data("d/e/f")
        self.look()
        inner.unlink()
        self.assertGreaterEqual(self.look(self.home / "d")[1]["e"]["bytes"], 2 * MIB)
        self.assertLess(self.look(self.home / "d", refresh=True)[1]["e"]["bytes"], MIB)

    def test_a_file_or_missing_path_is_an_error(self):
        for path in (self.data("file"), self.home / "nothing"):
            with self.assertRaises(plans.Error):
                self.look(path)


if __name__ == "__main__":
    unittest.main()
