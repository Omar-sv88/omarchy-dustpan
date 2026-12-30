"""The uninstaller against a fake pacman and a fake HOME."""

import os
import unittest

from test_safety import Fake  # sets up sys.path

from dustpan import fsafe, plan as plans, uninstall
from dustpan.busy import Procs


class Uninstall(Fake):
    def setUp(self):
        super().setUp()
        self.installed = {"foo", "foo-libs", "bar", "hyprland", "python"}
        self.removal = {"foo": ["foo", "foo-libs"], "bar": ["bar"]}
        self.decline = False
        self.desktop("foo", "Foo", "foo %U", package="foo", wmclass="FooWM")
        self.desktop("bar", "Bar", "bar", package="bar")

    def desktop(self, app_id, name, command, package=None, wmclass="", icon="", extra=""):
        base = self.system if package else self.home
        rel = f"usr/share/applications/{app_id}.desktop" if package else f".local/share/applications/{app_id}.desktop"
        path = self.put(rel, f"[Desktop Entry]\nType=Application\nName={name}\nExec={command}\n"
                             f"StartupWMClass={wmclass}\nIcon={icon}\n{extra}", base=base)
        if package:
            self.owned = getattr(self, "owned", {})
            self.owned[str(path)] = package
        return path

    def ctx(self):
        ctx = super().ctx()

        def pacman(argv):
            self.commands.append(argv)
            if argv[:2] == ["/usr/bin/sudo", "/usr/bin/pacman"]:
                if not self.decline:
                    self.installed -= set(self.removal[argv[-1]])
                return (1 if self.decline else 0), ""
            if argv[0] != "/usr/bin/pacman":
                return 127, ""
            if argv[1] == "-Qq":
                return 0, "\n".join(self.installed)
            if argv[1] == "-Qo":
                return 0, "".join(f"{p} is owned by {self.owned[p]} 1-1\n" for p in argv[3:] if p in self.owned)
            if argv[1] == "-Rs":
                names = self.removal.get(argv[-1])
                return (0, "\n".join(names)) if names else (1, "")
            if argv[1] == "-Qi":
                return 0, "Required By     : something\n"
            return 127, ""

        ctx._runner = pacman
        return ctx

    def plan(self, app="foo"):
        return uninstall.make_plan(self.ctx(), app)

    def run_plan(self, found, choose="all"):
        chosen = [i["path"] for i in found["leftovers"]] if choose == "all" else choose
        uninstall.select(self.ctx(), found["id"], chosen)
        return uninstall.apply(self.ctx(), found["id"])

    def found_paths(self, found):
        return {os.path.relpath(i["path"], self.home) for i in found["leftovers"]}

    def test_only_cache_and_state_are_offered(self):
        for rel in (".cache/foo/a", ".local/state/FooWM/a", ".config/foo/Cache/a", ".config/foo/Cookies",
                    ".config/foo/settings.json", ".local/share/foo/save.db", ".local/share/foo/logs/a"):
            self.put(rel)
        self.assertEqual(self.found_paths(self.plan()),
                         {".cache/foo", ".local/state/FooWM", ".config/foo/Cache", ".local/share/foo/logs"})

    def test_similar_names_are_not_matched(self):
        for rel in (".cache/foobar/a", ".cache/my-foo/a", ".cache/fo/a"):
            self.put(rel)
        self.assertEqual(self.found_paths(self.plan()), set())

    def test_a_folder_another_app_uses_is_not_offered(self):
        self.desktop("other", "Other", "other", package="bar", wmclass="foo")
        self.put(".cache/foo/a")
        self.assertEqual(self.found_paths(self.plan()), set())

    def test_uninstall_then_chosen_leftovers_to_trash_and_back(self):
        cache = self.put(".cache/foo/a")
        state = self.put(".local/state/foo/a")
        record = self.run_plan(self.plan(), choose=[str(self.home / ".cache/foo")])
        self.assertNotIn("foo", self.installed)
        self.assertFalse(cache.exists())
        self.assertTrue(state.exists())
        self.assertEqual(plans.undo(self.ctx(), record["id"])["failed"], [])
        self.assertTrue(cache.exists())

    def test_nothing_is_chosen_for_you(self):
        cache = self.put(".cache/foo/a")
        found = self.plan()
        self.assertEqual(found["chosen"], [])
        uninstall.apply(self.ctx(), found["id"])
        self.assertTrue(cache.exists())

    def test_declined_in_pacman_touches_nothing(self):
        cache = self.put(".cache/foo/a")
        self.decline = True
        record = self.run_plan(self.plan())
        self.assertTrue(cache.exists())
        self.assertTrue(record["targets"][0]["failed"])

    def test_pacman_is_never_told_not_to_ask(self):
        self.run_plan(self.plan())
        sudo = [c for c in self.commands if c[:2] == ["/usr/bin/sudo", "/usr/bin/pacman"]]
        self.assertEqual(sudo, [["/usr/bin/sudo", "/usr/bin/pacman", "-Rns", "--", "foo"]])

    def test_core_packages_are_not_listed(self):
        self.desktop("hyprland", "Hyprland", "Hyprland", package="hyprland")
        self.assertNotIn("hyprland", [a["id"] for a in uninstall.apps(self.ctx())])

    def test_refuses_if_core_would_go_with_it(self):
        self.removal["foo"] = ["foo", "python"]
        found = self.plan()
        self.assertIn("python", found["problem"])
        with self.assertRaises(plans.Error):
            uninstall.apply(self.ctx(), found["id"])
        self.assertIn("foo", self.installed)

    def test_refuses_if_the_removal_grew_since_the_plan(self):
        found = self.plan()
        self.removal["foo"] = ["foo", "foo-libs", "bar"]
        with self.assertRaises(plans.Error):
            uninstall.apply(self.ctx(), found["id"])
        self.assertIn("foo", self.installed)

    def test_refuses_while_running(self):
        found = self.plan()
        self.procs = Procs(names=["foo"])
        with self.assertRaises(plans.Error):
            uninstall.apply(self.ctx(), found["id"])
        self.assertIn("foo", self.installed)

    def test_tampered_leftover_is_ignored(self):
        precious = self.put("thesis/a")
        self.put(".cache/foo/a")
        found = self.plan()
        info = os.lstat(self.home / "thesis")
        found["leftovers"].append({"path": str(self.home / "thesis"), "ident": [info.st_dev, info.st_ino]})
        found["chosen"] = [str(self.home / "thesis")]
        uninstall.write_json(uninstall.plan_path(self.ctx(), found["id"]), found)
        uninstall.apply(self.ctx(), found["id"])
        self.assertTrue(precious.exists())

    def test_select_rejects_unknown_paths(self):
        with self.assertRaises(plans.Error):
            uninstall.select(self.ctx(), self.plan()["id"], [str(self.home)])

    def test_web_app_launcher_and_icon_can_be_restored(self):
        launcher = self.desktop("Mail", "Mail", 'omarchy-launch-webapp "https://example.com"', icon="mail")
        icon = self.put(".local/share/icons/hicolor/256x256/apps/mail.png")
        found = self.plan("Mail")
        self.assertEqual(found["app"]["kind"], "webapp")
        record = uninstall.apply(self.ctx(), found["id"])
        self.assertFalse(launcher.exists() or icon.exists())
        plans.undo(self.ctx(), record["id"])
        self.assertTrue(launcher.exists() and icon.exists())

    def test_a_shared_icon_stays(self):
        self.desktop("A", "A", 'omarchy-launch-webapp "https://a.example"', icon="same")
        self.desktop("B", "B", 'omarchy-launch-webapp "https://b.example"', icon="same")
        icon = self.put(".local/share/icons/hicolor/256x256/apps/same.png")
        uninstall.apply(self.ctx(), self.plan("A")["id"])
        self.assertTrue(icon.exists())

    def test_waits_for_pacman(self):
        found = self.plan()
        self.put("var/lib/pacman/db.lck", base=self.system)
        with self.assertRaises(plans.Error):
            uninstall.apply(self.ctx(), found["id"])
        self.assertIn("foo", self.installed)

    def test_a_replaced_launcher_is_not_moved(self):
        self.desktop("Mail", "Mail", 'omarchy-launch-webapp "https://example.com"')
        found = self.plan("Mail")
        path = self.home / ".local/share/applications/Mail.desktop"
        text = path.read_text()
        os.rename(path, f"{path}.approved")
        path.write_text(text)
        with self.assertRaises(uninstall.Error):
            uninstall.apply(self.ctx(), found["id"])
        self.assertTrue(path.exists())

if __name__ == "__main__":
    unittest.main()
