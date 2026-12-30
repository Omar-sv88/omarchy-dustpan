"""Everything the engine reads from the outside world, in one place so tests can fake it."""

import json
import os
import shutil
import subprocess
from pathlib import Path


class Context:
    def __init__(self, home=None, env=None, runner=None, which=None,
                 procs=None, mountinfo="/proc/self/mountinfo", root="/"):
        self.env = dict(os.environ if env is None else env)
        self.home = str(home or self.env.get("HOME") or Path.home()).rstrip("/")
        self.root = root.rstrip("/")
        self.cache = self._xdg("XDG_CACHE_HOME", ".cache")
        self.data = self._xdg("XDG_DATA_HOME", ".local/share")
        self.config_home = self._xdg("XDG_CONFIG_HOME", ".config")
        self.state = self._xdg("XDG_STATE_HOME", ".local/state")
        self.config_dir = f"{self.config_home}/dustpan"
        self.state_dir = f"{self.state}/dustpan"
        self.runtime = self.env.get("XDG_RUNTIME_DIR") or f"{self.state_dir}/run"
        self.mountinfo = mountinfo
        self._runner = runner
        self._which = which
        self._procs = procs
        self.config = self._load_config()

    def _xdg(self, name, default):
        value = self.env.get(name, "")
        # An XDG directory outside HOME is never a cleanup root.
        if value.startswith(self.home + "/"):
            return value.rstrip("/")
        return f"{self.home}/{default}"

    def system_path(self, path):
        """A system directory such as /var/log, relocatable in tests."""
        return self.root + path

    def _load_config(self):
        defaults = {"exclude": [], "pacman_keep": 2, "journal_weeks": 4, "stale_days": 30,
                    "large_mb": 1024, "selection": None,
                    "project_dirs": ["Projects", "projects", "Code", "code", "src", "dev", "Work", "work"]}
        try:
            with open(f"{self.config_dir}/config.json", encoding="utf-8") as handle:
                user = json.load(handle)
        except FileNotFoundError:
            return defaults
        # A config we cannot read may hold exclusions: stop instead of ignoring them.
        if not isinstance(user, dict):
            raise ValueError("config.json must be a JSON object")
        for key, value in user.items():
            if key not in defaults:
                continue
            if key in ("pacman_keep", "journal_weeks", "stale_days", "large_mb"):
                if type(value) is not int or value < 0:
                    raise ValueError(f"config.json: {key} must be a whole number")
            elif value is not None and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
                raise ValueError(f"config.json: {key} must be a list of strings")
            defaults[key] = value
        return defaults

    def save_config(self):
        os.makedirs(self.config_dir, exist_ok=True)
        write_json(f"{self.config_dir}/config.json", self.config)

    def which(self, name):
        if self._which is not None:
            return self._which(name)
        return shutil.which(name, path=self.env.get("PATH"))

    def run(self, argv, timeout=60, interactive=False):
        """Run a command without a shell. Returns (status, stdout)."""
        if self._runner is not None:
            return self._runner(argv)
        env = dict(self.env, LC_ALL="C")
        try:
            if interactive:
                return subprocess.run(argv, env=env, cwd="/").returncode, ""
            done = subprocess.run(argv, env=env, cwd="/", capture_output=True, text=True,
                                  errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return 127, ""
        return done.returncode, done.stdout

    def procs(self, refresh=False):
        from .busy import Procs
        if self._procs is None or (refresh and not self._procs.fixed):
            self._procs = Procs.snapshot(self)
        return self._procs


def write_json(path, value):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as handle:
        json.dump(value, handle)
    os.replace(tmp, path)
