"""RAM per app, closing apps and processes that are stuck.

An app is a systemd app-*.scope of the user: the launcher and everything it
started. Session services are never offered.
"""

import os
import re
import signal

from .plan import Error
from .uninstall import entries

SCOPE = re.compile(r"/user@\d+\.service/app\.slice/(?:[^/]+\.slice/)?(app-[^/]+)\.scope$")
STUCK = {"D": "waiting on disk or a device", "Z": "dead, not collected by its parent", "T": "paused"}


def proc(ctx, *parts):
    return ctx.system_path("/".join(("/proc", *map(str, parts))))


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def processes(ctx):
    """pid -> name, state, parent, memory and app scope, for the user's processes."""
    found = {}
    uid = os.getuid()
    for entry in os.listdir(proc(ctx)):
        if not entry.isdigit():
            continue
        try:
            if os.stat(proc(ctx, entry)).st_uid != uid:
                continue
        except OSError:
            continue
        # "pid (name) state ppid ..."; the name may hold spaces or parentheses.
        stat = read(proc(ctx, entry, "stat"))
        fields = stat.rpartition(")")[2].split()
        if len(fields) < 2:
            continue
        pss = re.search(r"^Pss:\s+(\d+) kB", read(proc(ctx, entry, "smaps_rollup")), re.MULTILINE)
        scope = SCOPE.search(read(proc(ctx, entry, "cgroup")).strip())
        found[int(entry)] = {
            "name": read(proc(ctx, entry, "comm")).strip(), "state": fields[0], "ppid": int(fields[1]),
            "bytes": int(pss.group(1)) * 1024 if pss else 0, "scope": scope.group(1) if scope else None,
        }
    return found


def ancestors(found, pid):
    seen = set()
    while pid in found and pid not in seen:
        seen.add(pid)
        pid = found[pid]["ppid"]
    return seen


def windows(ctx):
    """[(pid, class, address)] from Hyprland; empty anywhere else."""
    import json
    status, out = ctx.run(["hyprctl", "clients", "-j"], timeout=10)
    try:
        return [(c["pid"], c["class"], c["address"]) for c in json.loads(out)] if status == 0 else []
    except (ValueError, KeyError, TypeError):
        return []


def scope_name(scope):
    """app-Hyprland-foot-7ea40816 -> foot"""
    text = re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m.group(1), 16)), scope)
    text = re.sub(r"^app-(Hyprland-)?", "", text)
    return re.sub(r"-[0-9a-f]+$", "", text)


def apps(ctx, found=None):
    found = found or processes(ctx)
    groups = {}
    for pid, info in found.items():
        # Omarchy's own helpers are part of the desktop.
        if info["scope"] and "omarchy" not in info["scope"]:
            groups.setdefault(info["scope"], []).append(pid)
    # Never the app this command is running in.
    mine = {found[p]["scope"] for p in ancestors(found, os.getpid())}

    # A launcher's own id outranks another launcher claiming it as window class.
    everything = entries(ctx)
    ids = {i.lower(): e["Name"] for i, e in everything.items() if e["Name"]}
    classed = {e["StartupWMClass"].lower(): e["Name"] for e in everything.values()
               if e["StartupWMClass"] and e["Name"]}
    shown = windows(ctx)

    result = []
    for scope, pids in groups.items():
        if scope in mine:
            continue
        classes = [c for p, c, _ in shown if p in pids]
        short = scope_name(scope)
        holds = sorted({classed.get(c.lower(), ids.get(c.lower(), "")) for c in classes} - {""})
        keys = [short.lower(), short.rpartition(".")[2].lower()]
        label = next((ids[k] for k in keys if k in ids), None)
        if label is None:  # one window name speaks for the app only if they all share it
            label = holds[0] if len(holds) == 1 and len(set(classes)) == 1 else \
                next((classed[k] for k in keys if k in classed), short.rpartition(".")[2])
        inside = sorted({found[p]["name"] for p in pids} - {short, ""},
                        key=lambda n: -sum(found[p]["bytes"] for p in pids if found[p]["name"] == n))
        result.append({"id": scope, "name": label, "bytes": sum(found[p]["bytes"] for p in pids),
                       "processes": len(pids), "inside": inside[:4], "windows": len(classes), "holds": [n for n in holds if n != label]})
    return sorted(result, key=lambda a: -a["bytes"])


def total(ctx):
    info = dict(re.findall(r"^(\w+):\s+(\d+) kB", read(proc(ctx, "meminfo")), re.MULTILINE))
    return {"totalBytes": int(info.get("MemTotal", 0)) * 1024,
            "availableBytes": int(info.get("MemAvailable", 0)) * 1024}


def stuck(ctx):
    found = processes(ctx)
    return [{"pid": pid, "name": i["name"], "state": i["state"], "why": STUCK[i["state"]],
             "parent": found.get(i["ppid"], {}).get("name", "")}
            for pid, i in sorted(found.items()) if i["state"] in STUCK]


def send(ctx, pid, scope, sig):
    """Signal a process through a pidfd, so a reused PID is never hit."""
    try:
        fd = os.pidfd_open(pid)
    except OSError:
        return False
    try:
        match = SCOPE.search(read(proc(ctx, pid, "cgroup")).strip())
        if not match or match.group(1) != scope:
            return False
        signal.pidfd_send_signal(fd, sig)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def quit_app(ctx, scope, force=False):
    """Ask an app to close, or kill it. Only scopes that apps() lists."""
    found = processes(ctx)
    app = next((a for a in apps(ctx, found) if a["id"] == scope), None)
    if app is None:
        raise Error("that app is no longer running, or cannot be closed from here")
    pids = [p for p, i in found.items() if i["scope"] == scope]
    addresses = [a for p, _, a in windows(ctx) if p in pids and re.fullmatch(r"0x[0-9a-f]+", a)]
    if addresses and not force:
        # Closing windows lets the app ask to save, as Omarchy does at logout.
        for address in addresses:
            ctx.run(["hyprctl", "dispatch", f'hl.dsp.window.close({{ window = "address:{address}" }})'])
        return {"app": app["name"], "how": "windows"}
    sent = [p for p in pids if send(ctx, p, scope, signal.SIGKILL if force else signal.SIGTERM)]
    if not sent:
        raise Error("it could not be closed")
    return {"app": app["name"], "how": "kill" if force else "term"}
