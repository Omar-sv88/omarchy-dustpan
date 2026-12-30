"""Adversarial tests on a fake HOME. No root, no real processes, no real tools."""

import errno
import fcntl
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dustpan import fsafe, plan as plans, targets  # noqa: E402
from dustpan.busy import Procs  # noqa: E402
from dustpan.context import Context  # noqa: E402


def ident(path):
    info = os.lstat(path)
    return [info.st_dev, info.st_ino]


class Fake(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dustpan-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        self.outside = self.tmp / "outside"
        self.system = self.tmp / "root"
        for path in (self.home, self.outside, self.system):
            path.mkdir()
        self.mounts = self.tmp / "mountinfo"
        self.mounts.write_text("1 0 0:1 / / rw - btrfs x rw\n")
        self.tools = set()
        self.commands = []
        self.procs = Procs()

    def ctx(self):
        def runner(argv):
            self.commands.append(argv)
            return 127, ""
        env = {"HOME": str(self.home), "USER": "nobody", "XDG_RUNTIME_DIR": str(self.tmp / "run")}
        return Context(env=env, runner=runner, procs=self.procs, mountinfo=str(self.mounts), root=str(self.system),
                       which=lambda name: f"/usr/bin/{name}" if name in self.tools else None)

    def put(self, rel, data="x" * 5000, base=None):
        path = (base or self.home) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)
        return path

    def config(self, **values):
        self.put(".config/dustpan/config.json", json.dumps(values))

    def scan(self, *only):
        return plans.scan(self.ctx(), only=only)

    def clean(self, found, only=(), items=()):
        chosen = plans.choose(found, only, items)
        return plans.apply(self.ctx(), found["id"], chosen)

    def paths(self, found, target):
        return [i["path"] for t in found["targets"] if t["id"] == target for i in t["items"]]


class Deletion(Fake):
    def test_removes_a_cache_and_nothing_else(self):
        cache = self.put(".cache/pip/http/a")
        keep = self.put("notes.txt")
        self.clean(self.scan("pip"), ["pip"])
        self.assertFalse(cache.exists())
        self.assertTrue(keep.exists())

    def test_scan_removes_nothing(self):
        cache = self.put(".cache/pip/a")
        self.scan()
        self.assertTrue(cache.exists())

    def test_symlinked_target_is_not_followed(self):
        precious = self.put("precious", base=self.outside)
        (self.home / ".cache").mkdir()
        (self.home / ".cache/pip").symlink_to(self.outside)
        self.assertEqual(self.paths(self.scan("pip"), "pip"), [])
        self.assertTrue(precious.exists())

    def test_symlink_inside_a_cache_is_unlinked_not_followed(self):
        precious = self.put("precious", base=self.outside)
        self.put(".cache/pip/a")
        (self.home / ".cache/pip/link").symlink_to(self.outside)
        self.clean(self.scan("pip"), ["pip"])
        self.assertTrue(precious.exists())
        self.assertFalse((self.home / ".cache/pip").exists())

    def test_folder_swapped_for_a_symlink_after_the_scan(self):
        precious = self.put("pip/precious", base=self.outside)
        self.put(".cache/pip/a")
        found = self.scan("pip")
        shutil.rmtree(self.home / ".cache")
        (self.home / ".cache").symlink_to(self.outside)
        self.clean(found, ["pip"])
        self.assertTrue(precious.exists())

    def test_parent_swapped_between_check_and_removal(self):
        precious = self.put("pip/precious", base=self.outside)
        self.put(".cache/pip/a")
        guard = fsafe.Guard(self.ctx())
        shutil.rmtree(self.home / ".cache")
        (self.home / ".cache").symlink_to(self.outside)
        result = fsafe.remove(guard, str(self.home / ".cache/pip"), ident(str(self.home / ".cache/pip")))
        self.assertTrue(precious.exists())
        self.assertTrue(result.skipped)

    def test_outside_home_is_refused(self):
        precious = self.put("precious", base=self.outside)
        result = fsafe.remove(fsafe.Guard(self.ctx()), str(precious), ident(str(precious)))
        self.assertTrue(precious.exists())
        self.assertTrue(result.skipped)

    def test_dot_dot_is_refused(self):
        precious = self.put("precious", base=self.outside)
        fsafe.remove(fsafe.Guard(self.ctx()), f"{self.home}/../outside/precious", ident(f"{self.home}/../outside/precious"))
        self.assertTrue(precious.exists())

    def test_home_and_xdg_roots_are_never_removed(self):
        self.put(".cache/a")
        guard = fsafe.Guard(self.ctx())
        for path in (self.home, self.home / ".cache"):
            fsafe.remove(guard, str(path), ident(str(path)))
            self.assertTrue((self.home / ".cache/a").exists())

    def test_mount_point_inside_a_cache_stays(self):
        mounted = self.put(".cache/pip/disk/precious")
        other = self.put(".cache/pip/junk")
        self.mounts.write_text(f"2 1 0:2 / {self.home}/.cache/pip/disk rw - ext4 y rw\n")
        self.clean(self.scan("pip"), ["pip"])
        self.assertTrue(mounted.exists())
        self.assertFalse(other.exists())

    def test_excluded_path_and_its_parents_stay(self):
        kept = self.put(".cache/pip/keep/me")
        other = self.put(".cache/pip/junk")
        self.config(exclude=["~/.cache/pip/keep"])
        self.clean(self.scan("pip"), ["pip"])
        self.assertTrue(kept.exists())
        self.assertFalse(other.exists())

    def test_secret_tree_inside_a_match_stays(self):
        secret = self.put(".ssh/id")
        result = fsafe.remove(fsafe.Guard(self.ctx()), str(self.home / ".ssh"), ident(str(self.home / ".ssh")))
        self.assertTrue(secret.exists())
        self.assertTrue(result.skipped)

    def test_cloud_folder_from_client_settings(self):
        synced = self.put("MyDrive2/project/package.json")
        self.put(".config/Nextcloud/nextcloud.cfg", f"[Accounts]\n0\\Folders\\1\\localPath={self.home}/MyDrive2/\n")
        self.assertTrue(fsafe.Guard(self.ctx()).protected(str(synced)))

    def test_read_only_tree_is_removed(self):
        deep = self.put(".cache/pip/mod/file")
        os.chmod(deep.parent, 0o500)
        self.clean(self.scan("pip"), ["pip"])
        self.assertFalse(deep.exists())

    def test_hostile_names(self):
        precious = self.put("precious")
        for name in ("a;rm -rf ~", "$(rm precious)", "new\nline", "-rf"):
            self.put(f".cache/pip/{name}/f")
        self.clean(self.scan("pip"), ["pip"])
        self.assertTrue(precious.exists())
        self.assertFalse((self.home / ".cache/pip").exists())


class Busy(Fake):
    def test_running_app_is_left_alone(self):
        cache = self.put(".cache/pip/a")
        self.procs = Procs(names=["pip"])
        found = self.scan("pip")
        self.assertEqual(self.paths(found, "pip"), [])
        self.assertTrue(cache.exists())

    def test_app_opened_after_the_scan(self):
        cache = self.put(".cache/pip/a")
        found = self.scan("pip")
        self.procs = Procs(names=["pip"])
        record = self.clean(found, ["pip"])
        self.assertTrue(cache.exists())
        self.assertTrue(record["targets"][0]["skipped"])

    def test_open_file_protects_an_unclassified_folder(self):
        held = self.put(".cache/mystery/db")
        self.procs = Procs(paths=[str(held)])
        self.assertEqual(self.paths(self.scan("unclassified"), "unclassified"), [])

    def test_recycled_folder_is_not_removed(self):
        self.put(".cache/pip/a")
        found = self.scan("pip")
        os.rename(self.home / ".cache/pip", self.home / ".cache/old")
        new = self.put(".cache/pip/fresh")
        self.clean(found, ["pip"])
        self.assertTrue(new.exists())


class Projects(Fake):
    def build(self):
        self.put("Projects/app/package.json", "{}")
        artifact = self.put("Projects/app/node_modules/m/i.js")
        self.age(self.home / "Projects")
        return artifact

    def age(self, root):
        old = time.time() - 90 * 86400
        for base, dirs, files in os.walk(root):
            for name in dirs + files:
                os.utime(f"{base}/{name}", (old, old))
            os.utime(base, (old, old))

    def test_stale_build_is_found_but_not_preselected(self):
        self.build()
        found = self.scan("project-artifacts")
        self.assertEqual(len(self.paths(found, "project-artifacts")), 1)
        self.assertFalse(found["targets"][0]["selected"])

    def test_project_touched_after_the_scan(self):
        artifact = self.build()
        found = self.scan("project-artifacts")
        self.put("Projects/app/src.js")
        self.clean(found, ["project-artifacts"])
        self.assertTrue(artifact.exists())

    def test_folder_without_marker_is_not_a_build(self):
        self.put("Projects/photos/vendor/holiday.jpg")
        self.age(self.home / "Projects")
        self.assertEqual(self.paths(self.scan("project-artifacts"), "project-artifacts"), [])


class Plans(Fake):
    def test_a_plan_is_used_once(self):
        self.put(".cache/pip/a")
        found = self.scan("pip")
        self.clean(found, ["pip"])
        with self.assertRaises(plans.Error):
            self.clean(found, ["pip"])

    def test_a_plan_expires(self):
        cache = self.put(".cache/pip/a")
        found = self.scan("pip")
        with mock.patch("time.time", return_value=time.time() + plans.PLAN_TTL + 60):
            with self.assertRaises(plans.Error):
                self.clean(found, ["pip"])
        self.assertTrue(cache.exists())

    def test_a_tampered_plan_cannot_name_new_paths(self):
        self.put(".cache/pip/a")
        precious = self.put("thesis.txt")
        found = self.scan("pip")
        info = precious.stat()
        found["targets"][0]["items"] = [{"key": str(precious), "path": str(precious), "label": "x",
                                         "bytes": 1, "ident": [info.st_dev, info.st_ino]}]
        path = plans.plan_path(self.ctx(), found["id"])
        Path(path).write_text(json.dumps(found))
        self.clean(found, ["pip"])
        self.assertTrue(precious.exists())

    def test_plan_id_cannot_be_a_path(self):
        with self.assertRaises(plans.Error):
            plans.load(self.ctx(), "../../x")

    def test_one_cleanup_at_a_time(self):
        cache = self.put(".cache/pip/a")
        found = self.scan("pip")
        (self.tmp / "run").mkdir(exist_ok=True)
        with open(self.tmp / "run/dustpan.lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            with self.assertRaises(plans.Error):
                self.clean(found, ["pip"])
        self.assertTrue(cache.exists())

    def test_waits_for_pacman(self):
        cache = self.put(".cache/pip/a")
        found = self.scan("pip")
        self.put("var/lib/pacman/db.lck", base=self.system)
        with self.assertRaises(plans.Error):
            self.clean(found, ["pip"])
        self.assertTrue(cache.exists())

    def test_item_targets_need_items(self):
        self.put(".cache/mystery/a")
        with self.assertRaises(plans.Error):
            plans.choose(self.scan("unclassified"), ["unclassified"])

    def test_personal_things_are_never_preselected(self):
        self.put(".cache/pip/a")
        self.put("Downloads/old.iso")
        self.put(".local/share/Trash/files/x")
        self.tools = set()
        self.config(stale_days=0, large_mb=0)
        for entry in self.scan()["targets"]:
            if entry["tier"] in ("personal", "final", "unknown", "opt"):
                self.assertFalse(entry["selected"], entry["id"])

    def test_broken_config_stops_everything(self):
        self.put(".config/dustpan/config.json", "{broken")
        with self.assertRaises(ValueError):
            self.ctx()

    def test_plan_id_cannot_escape_the_plans_folder(self):
        self.put(".cache/pip/a")
        found = self.scan("pip")
        planted = self.put("planted.json", json.dumps(found))
        relative = os.path.relpath(planted, self.home / ".local/state/dustpan/plans").removesuffix(".json")
        with self.assertRaises(plans.Error):
            plans.load(self.ctx(), relative)


class Guards(Fake):
    def refused(self, path, reason):
        with self.assertRaisesRegex(fsafe.Refused, reason):
            fsafe.Guard(self.ctx()).check(str(path))

    def test_each_guard_says_no_on_its_own(self):
        self.refused(self.outside / "x", "outside your home")
        self.refused(self.home / ".cache", "never removed")
        self.refused(self.home / ".config", "never removed")

    def test_a_symlink_is_never_a_match(self):
        self.put("real/file")
        (self.home / "link").symlink_to(self.home / "real")
        guard = fsafe.Guard(self.ctx())
        self.assertFalse(targets.usable(guard, str(self.home / "link")))
        self.assertTrue(targets.usable(guard, str(self.home / "real")))

    def test_unreadable_folder_is_removed(self):
        closed = self.put(".cache/pip/closed/file").parent
        os.chmod(closed, 0)
        result = fsafe.remove(fsafe.Guard(self.ctx()), str(self.home / ".cache/pip"), ident(str(self.home / ".cache/pip")))
        self.assertEqual(result.failed, [])
        self.assertFalse((self.home / ".cache/pip").exists())


class Trash(Fake):
    def installer(self, name="old file.iso"):
        self.config(stale_days=0)
        path = self.put(f"Downloads/{name}")
        old = time.time() - 86400
        os.utime(path, (old, old))
        return path

    def trash_it(self, path):
        with mock.patch("time.time", return_value=time.time() + 60):
            return self.clean(self.scan("installers"), items=[f"installers={path}"])

    def test_goes_to_trash_and_comes_back(self):
        path = self.installer()
        record = self.trash_it(path)
        self.assertFalse(path.exists())
        info = (self.home / ".local/share/Trash/info/old file.iso.trashinfo").read_text()
        self.assertIn("old%20file.iso", info)
        self.assertEqual(plans.undo(self.ctx(), record["id"])["failed"], [])
        self.assertTrue(path.exists())

    def test_undo_never_overwrites(self):
        path = self.installer()
        record = self.trash_it(path)
        path.write_text("new")
        self.assertTrue(plans.undo(self.ctx(), record["id"])["failed"])
        self.assertEqual(path.read_text(), "new")

    def test_name_collision_keeps_both(self):
        for _ in range(2):
            self.trash_it(self.installer())
        self.assertEqual(len(os.listdir(self.home / ".local/share/Trash/files")), 2)

    def test_stray_file_in_trash_is_not_overwritten(self):
        stray = self.put(".local/share/Trash/files/old file.iso", "stray")
        self.trash_it(self.installer())
        self.assertEqual(stray.read_text(), "stray")

    def test_folder_holding_a_secret_is_not_moved(self):
        secret = self.put("stuff/deep/.ssh/id")
        with self.assertRaises(fsafe.Refused):
            fsafe.trash(fsafe.Guard(self.ctx()), str(self.home / "stuff"), ident(str(self.home / "stuff")))
        self.assertTrue(secret.exists())

    def test_parent_of_an_exclusion_is_not_moved(self):
        kept = self.put("stuff/keep/me")
        self.config(exclude=["~/stuff/keep"])
        with self.assertRaises(fsafe.Refused):
            fsafe.trash(fsafe.Guard(self.ctx()), str(self.home / "stuff"), ident(str(self.home / "stuff")))
        self.assertTrue(kept.exists())

    def test_other_filesystem_is_refused_not_copied(self):
        path = self.put("a.iso")
        with mock.patch.object(fsafe, "rename_noreplace", side_effect=OSError(errno.EXDEV, "x")):
            with self.assertRaises(fsafe.Refused):
                fsafe.trash(fsafe.Guard(self.ctx()), str(path), ident(str(path)))
        self.assertTrue(path.exists())
        self.assertEqual(os.listdir(self.home / ".local/share/Trash/info"), [])


class Commands(Fake):
    def test_sudo_only_runs_system_binaries(self):
        self.tools = {"paccache"}
        self.put("var/log/journal/m/system@a.journal", base=self.system)
        os.utime(self.system / "var/log/journal/m/system@a.journal", (0, 0))
        self.put("var/lib/systemd/coredump/core.x", base=self.system)
        found = self.scan("journal", "coredumps")
        self.commands.clear()
        self.clean(found, ["journal", "coredumps"])
        sudo = [c for c in self.commands if c[0] == "/usr/bin/sudo"]
        self.assertTrue(sudo)
        for argv in sudo:
            self.assertTrue(argv[1] == "-k" or argv[1].startswith("/usr/bin/"), argv)

    def test_coredumps_are_not_preselected(self):
        self.put("var/lib/systemd/coredump/core.x", base=self.system)
        self.assertFalse(self.scan("coredumps")["targets"][0]["selected"])


if __name__ == "__main__":
    unittest.main()
