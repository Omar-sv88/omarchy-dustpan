"""Targets cleaned by a tool's own command, some of them with sudo.

Nothing of ours ever runs as root: sudo only gets system binaries, by absolute
path, with fixed or validated arguments.
"""

import glob
import json
import os
import re

from . import fsafe
from .targets import Item, Target, expand, short, usable

SUDO = "/usr/bin/sudo"
UNKNOWN = -1  # a size nobody can measure without a password


def to_bytes(text):
    match = re.match(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([kKMGT]?)(i?)B?", text or "")
    if not match:
        return 0
    number, unit, binary = match.groups()
    base = 1024 if binary else 1000
    return int(float(number) * base ** " KMGT".index(unit.upper() or " "))


def command_result(ctx, commands, size=0):
    """Run commands in order, stopping at the first failure."""
    result = fsafe.Result()
    for argv in commands:
        status, _ = ctx.run(argv, timeout=900, interactive=argv[0] == SUDO)
        if status != 0:
            result.failed.append(" ".join(argv))
            return result
        result.removed += 1
    result.bytes = max(size, 0)
    return result


def command_target(id, section, tier, label, scan, commands, sudo=False, preselect=None, per_item=False, note=""):
    def clean(target, ctx, guard, items):
        return command_result(ctx, commands(ctx, items), sum(max(i.bytes, 0) for i in items))

    return Target(id, section, tier, label, scan, clean, sudo=sudo, preselect=preselect,
                  per_item=per_item, note=note)


def one(label, size, key, note=""):
    return [Item(None, label, size, key=key, note=note)] if size else []


# --- pacman, journal, coredumps ----------------------------------------------

def paccache_bytes(ctx, flags):
    status, out = ctx.run(["/usr/bin/paccache", "-c", ctx.system_path("/var/cache/pacman/pkg"), flags])
    match = re.search(r"disk space saved: ([^)]*)\)", out)
    return to_bytes(match.group(1)) if status == 0 and match else 0


def pacman_target():
    def scan(target, ctx, guard):
        if not ctx.which("paccache"):
            return []
        keep = ctx.config["pacman_keep"]
        size = (paccache_bytes(ctx, f"-dk{keep}") + paccache_bytes(ctx, "-duk0")
                - paccache_bytes(ctx, f"-duk{keep}"))
        return one(f"Old versions (keeping {keep}) and removed packages", max(size, 0), "pacman")

    def commands(ctx, items):
        return [[SUDO, "/usr/bin/paccache", f"-rk{ctx.config['pacman_keep']}"],
                [SUDO, "/usr/bin/paccache", "-ruk0"]]

    return command_target("pacman", "system", "system", "Package cache", scan, commands, sudo=True, preselect=True)


def pacman_partials_target():
    root = "/var/cache/pacman/pkg"

    def scan(target, ctx, guard):
        found = glob.glob(f"{ctx.system_path(root)}/download-*")
        if not found:
            return []
        return [Item(None, f"{len(found)} interrupted download folder(s)", UNKNOWN, key="pacman-downloads")]

    def commands(ctx, items):
        return [[SUDO, "/usr/bin/find", root, "-mindepth", "1", "-maxdepth", "1", "-type", "d",
                 "-name", "download-*", "-exec", "/usr/bin/rm", "-rf", "--", "{}", "+"]]

    return command_target("pacman-downloads", "system", "system", "Partial package downloads", scan, commands,
                          sudo=True, preselect=True)


def journal_target():
    def scan(target, ctx, guard):
        limit = __import__("time").time() - ctx.config["journal_weeks"] * 7 * 86400
        size = 0
        for path in glob.glob(f"{ctx.system_path('/var/log/journal')}/*/*@*.journal*"):
            try:
                info = os.stat(path)
            except OSError:
                continue
            if info.st_mtime < limit:
                size += info.st_blocks * 512
        return one(f"Archived logs older than {ctx.config['journal_weeks']} weeks", size, "journal")

    def commands(ctx, items):
        return [[SUDO, "/usr/bin/journalctl", f"--vacuum-time={ctx.config['journal_weeks']}weeks"]]

    return command_target("journal", "system", "system", "System logs", scan, commands, sudo=True, preselect=True)


def coredumps_target():
    root = "/var/lib/systemd/coredump"

    def scan(target, ctx, guard):
        size = 0
        for path in glob.glob(f"{ctx.system_path(root)}/core.*"):
            try:
                size += os.stat(path).st_blocks * 512
            except OSError:
                continue
        return one("Crash dumps (useful to diagnose crashes)", size, "coredumps")

    def commands(ctx, items):
        return [[SUDO, "/usr/bin/find", root, "-mindepth", "1", "-maxdepth", "1", "-type", "f",
                 "-name", "core.*", "-delete"]]

    return command_target("coredumps", "system", "system", "Crash dumps", scan, commands, sudo=True, preselect=False)


def flatpak_unused_target():
    def scan(target, ctx, guard):
        if not ctx.which("flatpak"):
            return []
        status, out = ctx.run(["flatpak", "list", "--runtime", "--columns=application"])
        if status != 0 or not out.strip():
            return []
        return [Item(None, "Runtimes no installed app needs", UNKNOWN, key="flatpak-unused")]

    def commands(ctx, items):
        return [["flatpak", "uninstall", "--user", "--unused", "--noninteractive"],
                [SUDO, "/usr/bin/flatpak", "uninstall", "--system", "--unused", "--noninteractive"]]

    return command_target("flatpak-unused", "system", "system", "Unused Flatpak runtimes", scan, commands,
                          sudo=True, preselect=False)


# --- developer tools with their own prune ------------------------------------

def folder_ident(path):
    info = os.lstat(path)
    return info.st_dev, info.st_ino


def tool_target(id, label, tool, directories, argv, tier="regen", busy=(), size_of=None):
    """Use the tool's command; delete the folders only if it is gone or holds an exclusion."""

    def scan(target, ctx, guard):
        procs = ctx.procs()
        dirs = [d for d in directories(ctx) if os.path.isdir(d) and usable(guard, d)]
        if not dirs:
            return []
        if procs.running(busy or [tool]) or any(procs.uses(d) for d in dirs):
            target.busy.append(tool)
            return []
        size = sum(size_of(ctx, guard, d) if size_of else fsafe.disk_usage(guard, d) for d in dirs)
        found = one(", ".join(short(ctx, d) for d in dirs), size, id)
        for item in found:  # which folders were looked at, in case they are deleted by hand
            item.ident = [[d, *folder_ident(d)] for d in dirs]
        return found

    def clean(target, ctx, guard, items):
        dirs = [d for d in directories(ctx) if os.path.isdir(d) and usable(guard, d)]
        excluded = any(e == d or e.startswith(d + "/") for e in guard.excluded for d in dirs)
        if ctx.which(tool) and not excluded:
            return command_result(ctx, [argv], sum(i.bytes for i in items))
        total = fsafe.Result()
        approved = {path: ident for item in items for path, *ident in item.ident}
        for directory in dirs:
            done = fsafe.remove(guard, directory, approved.get(directory), contents_only=True)
            total.bytes += done.bytes
            total.skipped += done.skipped
            total.failed += done.failed
        return total

    return Target(id, "dev", tier, label, scan, clean)


def go_dir(ctx, name, fallback):
    value = ""
    if ctx.which("go"):
        status, out = ctx.run(["go", "env", name])
        value = out.strip() if status == 0 else ""
    return value if value.startswith(ctx.home + "/") else fallback


def mise_target():
    def scan(target, ctx, guard):
        if not ctx.which("mise"):
            return []
        status, out = ctx.run(["mise", "ls", "--prunable", "--json"])
        try:
            found = json.loads(out) if status == 0 else {}
            paths = [v["install_path"] for versions in found.values() for v in versions]
        except (ValueError, KeyError, TypeError, AttributeError):
            return []
        if not paths:
            return []
        if any(ctx.procs().uses(p) for p in paths):
            target.busy.append("mise tools")
            return []
        size = sum(fsafe.disk_usage(guard, p) for p in paths)
        return one(f"{len(paths)} version(s) no config needs", size, "mise")

    return command_target("mise", "dev", "regen", "Old mise tool versions", scan,
                          lambda ctx, items: [["mise", "prune", "-y"]])


def pnpm_store_size(ctx, guard, directory):
    """Only files no project links to are reclaimable."""
    total = 0
    for base, _, files in os.walk(directory):
        for name in files:
            try:
                info = os.lstat(f"{base}/{name}")
            except OSError:
                continue
            if info.st_nlink == 1:
                total += info.st_blocks * 512
    return total


# --- containers --------------------------------------------------------------

def engine(ctx, name):
    """(command prefix, needs sudo) or (None, needs sudo) when it cannot be queried."""
    if not ctx.which(name):
        return None, False
    if ctx.run([name, "info"], timeout=8)[0] == 0:
        return [name], False
    if name == "docker":
        if ctx.run([SUDO, "-n", "/usr/bin/docker", "info"], timeout=8)[0] == 0:
            return [SUDO, "/usr/bin/docker"], True
        if os.path.isdir(ctx.system_path("/var/lib/docker")):
            return None, True
    return None, False


def docker_prune_target(id, label, tier, kind, args, note=""):
    def scan(target, ctx, guard):
        prefix, needs = engine(ctx, "docker")
        target.sudo = needs
        if prefix is None:
            if not needs:
                return []
            return [Item(None, f"Size unknown without sudo. {note}".strip(), UNKNOWN, key=id)]
        status, out = ctx.run(prefix + ["system", "df", "--format", "{{.Type}}\t{{.Reclaimable}}"], timeout=60)
        for line in out.splitlines() if status == 0 else []:
            name, _, value = line.partition("\t")
            if name == kind:
                return one(note or label, to_bytes(value.split(" ")[0]), id)
        return []

    def commands(ctx, items):
        prefix = engine(ctx, "docker")[0] or [SUDO, "/usr/bin/docker"]
        return [prefix + args]

    return command_target(id, "containers", tier, label, scan, commands,
                          preselect=False if tier != "regen" else None)


def docker_build_target():
    target = docker_prune_target("docker-build", "Docker build cache", "regen", "Build Cache",
                                 ["builder", "prune", "-af"])
    scan = target.scan_fn

    def careful(t, ctx, guard):
        items = scan(t, ctx, guard)
        t.preselect = not t.sudo  # never ask for a password nobody requested
        return items

    target.scan_fn = careful
    return target


CONTAINER_ID = re.compile(r"^[0-9a-f]{12,64}$")


def stopped_containers_target():
    def scan(target, ctx, guard):
        prefix, needs = engine(ctx, "docker")
        target.sudo = needs
        if prefix is None:
            return []
        status, out = ctx.run(prefix + ["ps", "-a", "--filter", "status=exited", "--filter", "status=created",
                                        "--no-trunc", "--format", "{{.ID}}\t{{.Names}}\t{{.Image}}"], timeout=30)
        items = []
        for line in out.splitlines() if status == 0 else []:
            parts = line.split("\t")
            if len(parts) == 3 and CONTAINER_ID.match(parts[0]):
                items.append(Item(None, f"{parts[1]} ({parts[2]})", UNKNOWN, key=parts[0],
                                  note="data written inside it is lost"))
        return items

    def commands(ctx, items):
        prefix = engine(ctx, "docker")[0] or [SUDO, "/usr/bin/docker"]
        return [prefix + ["rm", "--", i.key] for i in items if CONTAINER_ID.match(i.key)]

    return command_target("docker-containers", "containers", "final", "Stopped Docker containers", scan, commands,
                          preselect=False, per_item=True)


def podman_images_target():
    def unused(ctx):
        if not ctx.which("podman"):
            return []
        used_status, used = ctx.run(["podman", "ps", "-a", "--no-trunc", "--format", "{{.ImageID}}"], timeout=20)
        status, out = ctx.run(["podman", "images", "--format", "json"], timeout=30)
        if used_status != 0 or status != 0:
            return []
        protected = set()
        for path in glob.glob(expand(ctx, "~/.local/state/omarchy/agent-local/*/*.json")):
            try:
                with open(path) as handle:
                    protected.add(json.load(handle).get("image"))
            except (OSError, ValueError, AttributeError):
                return []  # cannot tell which images Omarchy needs
        busy = {u.removeprefix("sha256:") for u in used.split()}
        found = []
        try:
            for image in json.loads(out or "[]") or []:
                image_id = image.get("Id", "").removeprefix("sha256:")
                names = (image.get("Names") or []) + (image.get("RepoDigests") or [])
                if (not CONTAINER_ID.match(image_id) or image_id in busy
                        or any(n.startswith("ghcr.io/omacom/omarchy-local-ai/") or n in protected for n in names)):
                    continue
                local = not names or all(n.startswith("localhost/") for n in names)
                found.append(Item(None, names[0] if names else image_id[:12], int(image.get("Size") or 0),
                                  key=image_id, note="built here, cannot be downloaded again" if local else ""))
        except (ValueError, AttributeError, TypeError):
            return []
        return found

    def scan(target, ctx, guard):
        found = unused(ctx)
        if found:  # images share layers: their sizes add up to more than is freed
            status, out = ctx.run(["podman", "system", "df", "--format", "{{.Type}}\t{{.Reclaimable}}"], timeout=60)
            for line in out.splitlines() if status == 0 else []:
                name, _, value = line.partition("\t")
                if name == "Images":
                    target.total = to_bytes(value)
        return found

    def commands(ctx, items):
        return [["podman", "rmi", "--", i.key] for i in items if CONTAINER_ID.match(i.key)]

    return command_target("podman-images", "containers", "final", "Unused Podman images",
                          scan, commands, preselect=False, per_item=True)


def build_command_targets():
    return [
        pacman_target(), pacman_partials_target(), journal_target(), coredumps_target(), flatpak_unused_target(),
        mise_target(),
        tool_target("mise-cache", "mise download cache", "mise", lambda c: [f"{c.cache}/mise"],
                    ["mise", "cache", "clear"]),
        tool_target("pnpm-store", "pnpm store (unused packages)", "pnpm", lambda c: [f"{c.data}/pnpm/store"],
                    ["pnpm", "store", "prune"], size_of=pnpm_store_size),
        tool_target("uv", "uv cache", "uv", lambda c: [f"{c.cache}/uv"], ["uv", "cache", "prune"], busy=["uv", "uvx"]),
        tool_target("go-build", "Go build cache", "go",
                    lambda c: [go_dir(c, "GOCACHE", f"{c.cache}/go-build")], ["go", "clean", "-cache"],
                    busy=["go", "gopls"]),
        tool_target("go-mod", "Go module cache", "go",
                    lambda c: [go_dir(c, "GOMODCACHE", f"{c.home}/go/pkg/mod")], ["go", "clean", "-modcache"],
                    tier="opt", busy=["go", "gopls"]),
        docker_build_target(),
        docker_prune_target("docker-images", "Unused Docker images", "final", "Images",
                            ["image", "prune", "-af"],
                            note="Images built here cannot be downloaded again."),
        stopped_containers_target(), podman_images_target(),
    ]
