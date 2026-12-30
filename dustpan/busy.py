"""Which of the user's processes are running and what they hold open."""

import glob
import os
import re


class Procs:
    def __init__(self, names=(), cmdlines=(), paths=(), fixed=True):
        self.names = set(names)
        self.cmdlines = list(cmdlines)
        self.paths = set(paths)
        self.fixed = fixed

    @classmethod
    def snapshot(cls, ctx):
        names, cmdlines, paths = set(), [], set()
        uid = os.getuid()
        # Our own process and whoever launched us mention targets on the command line.
        skip = {os.getpid(), os.getppid()}
        for entry in os.listdir("/proc"):
            if not entry.isdigit() or int(entry) in skip:
                continue
            base = f"/proc/{entry}"
            try:
                if os.stat(base).st_uid != uid:
                    continue
                with open(f"{base}/comm", errors="replace") as handle:
                    names.add(handle.read().strip())
                with open(f"{base}/cmdline", "rb") as handle:
                    args = [a.decode("utf-8", "surrogateescape") for a in handle.read().split(b"\0") if a]
            except OSError:
                continue
            cmdlines.append(" ".join(args))
            links = [f"{base}/cwd", f"{base}/exe"]
            try:
                links += [f"{base}/fd/{fd}" for fd in os.listdir(f"{base}/fd")]
            except OSError:
                pass
            for link in links:
                try:
                    paths.add(os.readlink(link).removesuffix(" (deleted)"))
                except OSError:
                    pass
            for arg in args:
                value = arg.split("=", 1)[-1] if arg.startswith("--") else arg
                if value.startswith(ctx.home + "/"):
                    paths.add(value)
            try:
                with open(f"{base}/environ", "rb") as handle:
                    for var in handle.read().split(b"\0"):
                        if var.startswith(b"VIRTUAL_ENV=/"):
                            paths.add(var[12:].decode("utf-8", "surrogateescape"))
            except OSError:
                pass
        return cls(names, cmdlines, paths, fixed=False)

    def running(self, names=(), patterns=(), locks=()):
        """Any process name (kernel truncates to 15), command line regex or live profile lock."""
        if any(name[:15] in self.names for name in names):
            return True
        for pattern in patterns:
            regex = re.compile(pattern, re.IGNORECASE)
            if any(regex.search(line) for line in self.cmdlines):
                return True
        return any(lock_pid(lock) is not None for pattern in locks for lock in glob.glob(pattern))

    def uses(self, path):
        """True when a process has this path, or something inside it, open."""
        prefix = path.rstrip("/") + "/"
        return any(used == path or used.startswith(prefix) for used in self.paths)


def lock_pid(lock):
    """PID recorded in a Chromium SingletonLock or Firefox lock symlink, if alive."""
    try:
        target = os.readlink(lock)
    except OSError:
        return None
    match = re.search(r"[-+](\d+)$", target)
    if not match:
        return None
    pid = int(match.group(1))
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    return pid
