"""Uninstall an app and offer what it leaves behind.

Only cache and state are ever offered: never configuration or data, where
profiles, logins and saves live. Leftovers are found before uninstalling, are
never preselected, and move to the Trash only once the app is really gone.
"""

import configparser
import glob
import json
import os
import re
import secrets
import shlex
import time

from . import fsafe, rules
from .context import write_json
from .plan import PLAN_ID, PLAN_TTL, Error, Lock, record_history
from .system import SUDO
from .targets import Item, usable

PACMAN = "/usr/bin/pacman"
PACKAGE = re.compile(r"^[a-zA-Z0-9@_+][a-zA-Z0-9@._+-]*$")

# Removing any of these breaks the desktop, or Dustpan itself.
CORE = {
    "base", "base-devel", "bash", "coreutils", "filesystem", "glibc", "systemd", "sudo", "polkit", "pacman",
    "pacman-contrib", "python", "git", "jq", "gum", "hyprland", "quickshell", "quickshell-git", "uwsm",
    "xdg-terminal-exec", "xdg-desktop-portal-hyprland", "pipewire", "wireplumber", "networkmanager", "iwd",
    "limine", "snapper", "btrfs-progs", "cryptsetup", "mkinitcpio", "sddm", "mesa",
}
CORE_PREFIXES = ("omarchy", "linux", "hypr", "systemd-", "nvidia")

# Names too generic, or too shared, to pin a folder on one app.
SHARED = rules.PROTECTED_CACHE_NAMES | {
    "cache", "config", "data", "logs", "log", "app", "apps", "desktop", "electron", "chromium", "mozilla",
    "fontconfig", "gtk-3.0", "gtk-4.0", "dconf", "thumbnails", "pip", "yay", "paru", "mise", "uv", "go",
    "npm", "node", "java", "qt", "mesa_shader_cache", "nvidia",
}


def is_core(package):
    return package in CORE or package.startswith(CORE_PREFIXES)


def read_entry(path):
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",), comment_prefixes=("#",))
    parser.optionxform = str
    try:
        parser.read(path, encoding="utf-8")
        section = parser["Desktop Entry"]
    except (configparser.Error, KeyError, UnicodeError, OSError):
        return None
    return {key: section.get(key, "") for key in
            ("Name", "Exec", "Icon", "Type", "NoDisplay", "Hidden", "StartupWMClass")}


def desktop_dirs(ctx):
    return [f"{ctx.data}/applications", ctx.system_path("/usr/local/share/applications"),
            ctx.system_path("/usr/share/applications")]


def entries(ctx):
    """desktop id -> entry. A user file shadows the system one with the same id."""
    found = {}
    for directory in desktop_dirs(ctx):
        for path in sorted(glob.glob(f"{glob.escape(directory)}/*.desktop")):
            desktop_id = os.path.basename(path)[:-len(".desktop")]
            entry = read_entry(path)
            if entry and desktop_id not in found:
                found[desktop_id] = dict(entry, path=path, user=directory.startswith(ctx.home + "/"))
    return found


def owners(ctx, paths):
    """path -> package that installed it."""
    if not paths:
        return {}
    _, out = ctx.run([PACMAN, "-Qo", "--", *paths], timeout=60)
    found = {}
    for line in out.splitlines():
        match = re.match(r"^(.*) is owned by (\S+) \S+$", line)
        if match and PACKAGE.match(match.group(2)):
            found[match.group(1)] = match.group(2)
    return found


def installed_packages(ctx):
    status, out = ctx.run([PACMAN, "-Qq"], timeout=60)
    if status != 0 or not out.strip():
        raise Error("cannot list installed packages")
    return set(out.split())


def kind_of(entry):
    command = entry["Exec"]
    if entry["user"]:
        if "omarchy-launch-webapp" in command or "omarchy-webapp-handler" in command:
            return "webapp"
        if re.search(r"(^|\s)(\$TERMINAL|xdg-terminal-exec)\s.*-e(\s|$)", command):
            return "tui"
    return None


def apps(ctx, everything=None):
    """Apps with a visible launcher that Dustpan knows how to remove."""
    everything = everything or entries(ctx)
    package_of = owners(ctx, [e["path"] for e in everything.values() if not e["user"]])
    # A user copy of a packaged launcher still belongs to the package.
    shadowed = {i: f"{ctx.system_path('/usr/share/applications')}/{i}.desktop"
                for i, e in everything.items() if e["user"] and not kind_of(e)}
    shadow_owner = owners(ctx, [p for p in shadowed.values() if os.path.isfile(p)])
    flatpaks = set()
    if ctx.which("flatpak"):
        flatpaks = set(ctx.run(["flatpak", "list", "--app", "--columns=application"])[1].split())

    found = []
    for desktop_id, entry in everything.items():
        if entry["Type"] not in ("", "Application") or "true" in (entry["NoDisplay"], entry["Hidden"]):
            continue
        kind, package = kind_of(entry), None
        if not kind:
            package = package_of.get(entry["path"]) or shadow_owner.get(shadowed.get(desktop_id))
            if desktop_id in flatpaks:
                kind = "flatpak"
            elif package and not is_core(package):
                kind = "package"
            else:
                continue
        found.append({"id": desktop_id, "name": entry["Name"] or desktop_id, "kind": kind, "package": package})
    return sorted(found, key=lambda a: a["name"].lower())


def removal_of(ctx, package):
    """(packages pacman would remove, why it refuses)."""
    status, out = ctx.run([PACMAN, "-Rs", "--print", "--print-format", "%n", "--", package], timeout=60)
    names = [n for n in out.split() if PACKAGE.match(n)]
    if status != 0 or package not in names:
        status, info = ctx.run([PACMAN, "-Qi", "--", package], timeout=60)
        needed = re.search(r"^Required By\s*:\s*(.+)$", info, re.MULTILINE)
        if needed and needed.group(1).strip() != "None":
            return [], "needed by " + ", ".join(needed.group(1).split())
        return [], "pacman cannot remove it"
    core = [n for n in names if is_core(n)]
    if core:
        return [], "it would also remove " + ", ".join(core)
    return names, ""


def identifiers(desktop_id, entry, package):
    """Exact names an app may use for its folders."""
    names = {desktop_id, entry.get("StartupWMClass", "")}
    if package:
        names |= {package, re.sub(r"-(bin|git)$", "", package)}
    return {n for n in names if n and "/" not in n and n not in (".", "..")}


def leftovers(ctx, guard, app, everything, removed):
    """Cache and state folders named after the app and nothing else."""
    entry = everything[app["id"]]
    if app["kind"] in ("webapp", "tui"):
        return []
    if app["kind"] == "flatpak":
        path = f"{ctx.home}/.var/app/{app['id']}/cache"
        return [Item(path, "~" + path[len(ctx.home):], fsafe.disk_usage(guard, path))] if usable(guard, path) else []

    mine = identifiers(app["id"], entry, app["package"])
    others, gone = set(), set(removed)
    package_of = owners(ctx, [e["path"] for e in everything.values() if not e["user"]])
    for desktop_id, other in everything.items():
        package = package_of.get(other["path"])
        if desktop_id == app["id"] or package in gone:
            mine |= identifiers(desktop_id, other, package) if package == app["package"] else set()
            continue
        others |= identifiers(desktop_id, other, package)
    others |= installed_packages(ctx) - gone
    others = {n.lower() for n in others} | {n.lower() for n in SHARED}
    wanted = {n.lower() for n in mine} - others

    candidates = []
    for root, subdirs in ((ctx.cache, None), (ctx.state, None),
                          (ctx.config_home, [*rules.ELECTRON, "logs"]), (ctx.data, ["logs"])):
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for name in sorted(names):
            if name.lower() not in wanted:
                continue
            if subdirs is None:
                candidates.append(f"{root}/{name}")
            else:  # the folder holds data or settings: only its caches and logs
                candidates += [f"{root}/{name}/{sub}" for sub in subdirs]
    return [Item(p, "~" + p[len(ctx.home):], fsafe.disk_usage(guard, p))
            for p in candidates if os.path.isdir(p) and usable(guard, p)]


def launcher_files(ctx, guard, app, everything):
    """A web app or TUI is its launcher, and its icon when nothing else shows it."""
    entry = everything[app["id"]]
    paths = [entry["path"]]
    icon = entry["Icon"]
    shared = any(i != app["id"] and e["Icon"] == icon for i, e in everything.items())
    if icon and not shared:
        if icon.startswith(ctx.data + "/icons/") or icon.startswith(f"{ctx.data}/applications/icons/"):
            paths.append(icon)
        elif "/" not in icon:
            base = glob.escape(ctx.data)
            paths += glob.glob(f"{base}/icons/hicolor/*/apps/{glob.escape(icon)}.*")
    return [Item(p, "~" + p[len(ctx.home):], fsafe.disk_usage(guard, p)) for p in paths if usable(guard, p)]


def describe(ctx, guard, app_id):
    """What uninstalling this app would do. Changes nothing."""
    everything = entries(ctx)
    app = next((a for a in apps(ctx, everything) if a["id"] == app_id), None)
    if app is None:
        raise Error(f"not an app Dustpan can uninstall: {app_id}")
    removes, problem, launcher = [], "", []
    if app["kind"] == "package":
        removes, problem = removal_of(ctx, app["package"])
    elif app["kind"] in ("webapp", "tui"):
        launcher = launcher_files(ctx, guard, app, everything)
        if not launcher:
            problem = "its launcher cannot be moved"
    found = [] if problem else leftovers(ctx, guard, app, everything, removes)
    procs = ctx.procs(refresh=True)
    keys = identifiers(app["id"], everything[app_id], app["package"])
    running = app["kind"] == "package" and procs.running(names=sorted(keys))
    return {"app": app, "removes": removes, "problem": problem, "running": bool(running),
            "launcher": [i.as_dict() for i in launcher], "leftovers": [i.as_dict() for i in found]}


def plan_path(ctx, plan_id):
    if not PLAN_ID.match(plan_id):
        raise Error("not a plan id")
    return f"{ctx.state_dir}/uninstall/{plan_id}.json"


def make_plan(ctx, app_id):
    found = describe(ctx, fsafe.Guard(ctx), app_id)
    found.update(id=secrets.token_hex(8), created=time.time(), chosen=[])
    os.makedirs(f"{ctx.state_dir}/uninstall", mode=0o700, exist_ok=True)
    for name in os.listdir(f"{ctx.state_dir}/uninstall"):
        path = f"{ctx.state_dir}/uninstall/{name}"
        if time.time() - os.path.getmtime(path) > PLAN_TTL:
            os.unlink(path)
    write_json(plan_path(ctx, found["id"]), found)
    return found


def load(ctx, plan_id):
    try:
        with open(plan_path(ctx, plan_id), encoding="utf-8", errors="surrogateescape") as handle:
            found = json.load(handle)
    except FileNotFoundError:
        raise Error("that plan no longer exists: start again") from None
    if time.time() - found["created"] > PLAN_TTL:
        raise Error("that plan has expired: start again")
    return found


def select(ctx, plan_id, paths):
    found = load(ctx, plan_id)
    unknown = set(paths) - {i["path"] for i in found["leftovers"]}
    if unknown:
        raise Error("not in this plan: " + ", ".join(sorted(unknown)))
    found["chosen"] = sorted(set(paths))
    write_json(plan_path(ctx, plan_id), found)
    return found


def apply(ctx, plan_id):
    """Uninstall, then move the chosen leftovers to the Trash."""
    with Lock(ctx):
        found = load(ctx, plan_id)
        os.unlink(plan_path(ctx, plan_id))
        app = found["app"]
        guard = fsafe.Guard(ctx)
        now = describe(ctx, guard, app["id"])
        if now["problem"]:
            raise Error(now["problem"])
        if now["app"] != app or now["removes"] != found["removes"]:
            raise Error("the system changed since you looked: start again")
        if [(i["path"], i["ident"]) for i in now["launcher"]] != [(i["path"], i["ident"]) for i in found["launcher"]]:
            raise Error("the launcher changed since you looked: start again")
        if now["running"]:
            raise Error(f"close {app['name']} first")

        # Decided before anything is removed, so a rule cannot widen afterwards.
        planned = {i["path"]: i["ident"] for i in found["leftovers"] if i["path"] in found["chosen"]}
        leftover = [i for i in now["leftovers"] if i["path"] in planned and i["ident"] == planned[i["path"]]]

        skipped, failed, trashed, size = [], [], [], 0
        if app["kind"] == "package":
            if not PACKAGE.match(app["package"]) or app["package"] not in installed_packages(ctx):
                raise Error("that package is not installed")
            ctx.run([SUDO, PACMAN, "-Rns", "--", app["package"]], interactive=True)
            gone = app["package"] not in installed_packages(ctx)
            ctx.run([SUDO, "-k"])
        elif app["kind"] == "flatpak":
            gone = ctx.run(["flatpak", "uninstall", "--", app["id"]], interactive=True)[0] == 0
        else:
            gone = True
            leftover = now["launcher"] + leftover

        if not gone:
            failed.append("not uninstalled: nothing else was touched")
        else:
            procs = ctx.procs(refresh=True)
            for item in leftover:
                if procs.uses(item["path"]):
                    skipped.append(f"in use: {item['path']}")
                    continue
                try:
                    trashed.append([fsafe.trash(guard, item["path"], item["ident"]), item["path"]])
                    size += item["bytes"]
                except fsafe.Refused as refusal:
                    skipped.append(str(refusal))
            if app["kind"] in ("webapp", "tui"):
                ctx.run(["update-desktop-database", f"{ctx.data}/applications"])

        return record_history(ctx, plan_id, 0, [{
            "id": app["id"], "label": f"Uninstall {app['name']}", "bytes": size, "removed": int(gone),
            "skipped": skipped, "failed": failed, "trashed": True,
        }], trashed)
