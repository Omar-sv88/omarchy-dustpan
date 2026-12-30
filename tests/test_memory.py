"""Memory, maintenance and the weekly scan, against a fake /proc."""

import json
import os
import signal
import unittest
from unittest import mock

from test_safety import Fake  # sets up sys.path

from dustpan import maintain, memory, plan as plans, schedule

APP = "/user.slice/user-1000.slice/user@1000.service/app.slice/app-graphical.slice/"


class Memory(Fake):
    def setUp(self):
        super().setUp()
        self.clients = []
        self.status = 0
        self.put("proc/meminfo", "MemTotal: 1000 kB\nMemAvailable: 400 kB\n", base=self.system)

    def process(self, pid, name, cgroup, ppid=1, state="S", pss=100):
        for file, text in (("comm", name), ("stat", f"{pid} ({name}) {state} {ppid} 0"),
                           ("cgroup", "0::" + cgroup), ("smaps_rollup", f"Pss:   {pss} kB\n")):
            self.put(f"proc/{pid}/{file}", text + "\n", base=self.system)

    def ctx(self):
        ctx = super().ctx()

        def run(argv):
            self.commands.append(argv)
            if argv[:2] == ["hyprctl", "clients"]:
                return 0, json.dumps(self.clients)
            return self.status, ""

        ctx._runner = run
        ctx._which = lambda name: name
        return ctx

    def foot(self):
        self.process(10, "foot", APP + "app-Hyprland-foot-ab12.scope", pss=10)
        self.process(11, "vim", APP + "app-Hyprland-foot-ab12.scope", ppid=10, pss=30)

    def test_apps_are_grouped_by_scope_with_pss(self):
        self.foot()
        app, = memory.apps(self.ctx())
        self.assertEqual((app["name"], app["bytes"], app["processes"]), ("foot", 40 * 1024, 2))

    def test_one_window_does_not_name_a_shared_browser(self):
        for name, wmclass in (("Home", "chrome-home"), ("Mail", "chrome-mail"), ("Box (on Develop)", "chromium")):
            app_id = "chromium-box" if wmclass == "chromium" else name
            self.put(f".local/share/applications/{app_id}.desktop",
                     f"[Desktop Entry]\nName={name}\nStartupWMClass={wmclass}\n")
        self.put("usr/share/applications/chromium.desktop", "[Desktop Entry]\nName=Chromium\n", base=self.system)
        self.process(40, "chromium", APP + "app-org.chromium.Chromium-40.scope")
        self.clients = [{"pid": 40, "class": c, "address": "0x1"} for c in ("chrome-home", "chrome-mail")]
        app, = memory.apps(self.ctx())
        self.assertEqual((app["name"], app["holds"]), ("Chromium", ["Home", "Mail"]))

    def test_services_and_omarchy_helpers_are_not_apps(self):
        self.process(20, "Hyprland", "/user.slice/user@1000.service/session.slice/wayland-wm.service")
        self.process(21, "pipewire", "/user.slice/user@1000.service/app.slice/pipewire.service")
        self.process(22, "socat", APP + "app-Hyprland-omarchy\\x2dwatch-ab.scope")
        self.assertEqual(memory.apps(self.ctx()), [])

    def test_the_app_we_run_in_is_not_offered(self):
        self.foot()
        self.process(os.getpid(), "python3", APP + "app-Hyprland-foot-ab12.scope", ppid=11)
        self.assertEqual(memory.apps(self.ctx()), [])

    def test_quit_refuses_what_is_not_listed(self):
        self.process(21, "pipewire", "/user.slice/user@1000.service/app.slice/pipewire.service")
        with mock.patch.object(memory, "send") as send:
            with self.assertRaises(plans.Error):
                memory.quit_app(self.ctx(), "pipewire", force=True)
        send.assert_not_called()

    def test_quit_refuses_the_app_we_run_in_and_omarchy_helpers(self):
        self.foot()
        self.process(os.getpid(), "python3", APP + "app-Hyprland-foot-ab12.scope", ppid=11)
        self.process(22, "socat", APP + "app-Hyprland-omarchy-watch.scope")
        for scope in ("app-Hyprland-foot-ab12", "app-Hyprland-omarchy-watch"):
            with mock.patch.object(memory, "send", return_value=True) as send:
                with self.assertRaises(plans.Error):
                    memory.quit_app(self.ctx(), scope, force=True)
            send.assert_not_called()

    def test_quit_closes_windows_and_signals_nothing(self):
        self.foot()
        self.clients = [{"pid": 10, "class": "foot", "address": "0xab"}]
        with mock.patch.object(memory, "send") as send:
            memory.quit_app(self.ctx(), "app-Hyprland-foot-ab12")
        send.assert_not_called()
        self.assertIn(["hyprctl", "dispatch", 'hl.dsp.window.close({ window = "address:0xab" })'], self.commands)

    def test_a_strange_window_address_is_not_passed_on(self):
        self.foot()
        self.clients = [{"pid": 10, "class": "foot", "address": '0x1" }) os.exit('}]
        with mock.patch.object(memory, "send", return_value=True):
            memory.quit_app(self.ctx(), "app-Hyprland-foot-ab12")
        self.assertFalse([c for c in self.commands if c[1] == "dispatch"])

    def test_force_kills_every_process_of_the_app(self):
        self.foot()
        with mock.patch.object(memory, "send", return_value=True) as send:
            memory.quit_app(self.ctx(), "app-Hyprland-foot-ab12", force=True)
        self.assertEqual(sorted(c.args[1] for c in send.call_args_list), [10, 11])
        self.assertEqual({c.args[3] for c in send.call_args_list}, {signal.SIGKILL})

    def test_a_process_that_left_the_app_is_not_signalled(self):
        self.process(os.getpid(), "python3", APP + "app-other-1.scope")
        with mock.patch("signal.pidfd_send_signal") as sent:
            self.assertFalse(memory.send(self.ctx(), os.getpid(), "app-Hyprland-foot-ab12", signal.SIGKILL))
        sent.assert_not_called()

    def test_stuck_processes(self):
        self.process(30, "a) Z 1", APP + "app-x-1.scope")
        self.process(31, "dead", APP + "app-x-1.scope", state="Z", ppid=30)
        self.assertEqual([(p["pid"], p["parent"]) for p in memory.stuck(self.ctx())], [(31, "a) Z 1")])

    def test_sudo_jobs_use_sudo_and_drop_it(self):
        maintain.run(self.ctx(), "trim")
        self.assertEqual(self.commands, [["/usr/bin/sudo", "/usr/bin/fstrim", "--all", "--verbose"],
                                         ["/usr/bin/sudo", "-k"]])

    def test_user_jobs_do_not_use_sudo(self):
        maintain.run(self.ctx(), "fonts")
        self.assertEqual(self.commands, [["fc-cache", "-f"]])

    def test_schedule_on_and_off(self):
        schedule.enable(self.ctx(), "/opt/dust pan/bin/dustpan")
        service = self.home / ".config/systemd/user/dustpan-scan.service"
        self.assertIn('ExecStart="/opt/dust pan/bin/dustpan" notify', service.read_text())
        self.assertTrue(schedule.enabled(self.ctx()))
        schedule.disable(self.ctx())
        self.assertFalse(service.exists())

    def test_schedule_keeps_files_it_did_not_write(self):
        hook = self.put(".config/omarchy/hooks/post-update.d/dustpan", "mine\n")
        with self.assertRaises(plans.Error):
            schedule.enable(self.ctx(), "/opt/bin/dustpan")
        schedule.disable(self.ctx())
        self.assertEqual(hook.read_text(), "mine\n")

    def test_schedule_is_undone_if_systemd_refuses(self):
        self.status = 1
        with self.assertRaises(plans.Error):
            schedule.enable(self.ctx(), "/opt/bin/dustpan")
        self.assertFalse(schedule.enabled(self.ctx()))

    def test_notify_only_when_worth_it_and_never_cleans(self):
        found = {"freeBytes": 100, "updateFloorBytes": 10, "selectedBytes": 5}
        with mock.patch.object(plans, "scan", return_value=found), mock.patch.object(plans, "apply") as apply:
            self.assertFalse(schedule.notify(self.ctx()))
            found["selectedBytes"] = 2 * 1024 ** 3
            self.assertTrue(schedule.notify(self.ctx()))
        apply.assert_not_called()
        self.assertEqual(self.commands[-1][0], "omarchy-notification-send")


if __name__ == "__main__":
    unittest.main()
