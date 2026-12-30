"""Turns rules and finders into scannable, cleanable targets.

A target's scan() is the whole rule. Applying a plan scans again and only acts
on what both scans returned, so every condition is re-evaluated.
"""

import glob
import os
import shlex
import stat
import time

from . import fsafe, rules
from .busy import lock_pid

DAY = 86400


class Item:
    def __init__(self, path, label, size, key=None, note=""):
        self.path, self.label, self.bytes, self.note = path, label, size, note
        self.key = key or path
        try:
            info = os.lstat(path) if path else None
        except OSError:
            info = None
        self.ident = [info.st_dev, info.st_ino] if info else None

    def as_dict(self):
        return {"key": self.key, "path": self.path, "label": self.label,
                "bytes": self.bytes, "ident": self.ident, "note": self.note}


class Target:
    """tier: regen | opt | unknown | personal | final | system"""

    def __init__(self, id, section, tier, label, scan, clean=None, sudo=False,
                 per_item=False, preselect=None, note=""):
        self.id, self.section, self.tier, self.label = id, section, tier, label
        self.scan_fn = scan
        self.clean_fn = clean or (trash_items if tier == "personal" else delete_items)
        self.sudo, self.per_item, self.note = sudo, per_item, note
        self.preselect = tier == "regen" if preselect is None else preselect
        self.busy = []  # names of apps that made the last scan leave things out
        self.total = None  # real reclaimable size, when items overlap

    def scan(self, ctx, guard):
        self.busy, self.total = [], None
        return self.scan_fn(self, ctx, guard)


def expand(ctx, pattern):
    for name, value in (("$CACHE", ctx.cache), ("$DATA", ctx.data), ("$CONFIG", ctx.config_home)):
        pattern = pattern.replace(name, glob.escape(value))
    if pattern.startswith("~/"):
        pattern = glob.escape(ctx.home) + pattern[1:]
    return pattern


def short(ctx, path):
    return "~" + path[len(ctx.home):] if path.startswith(ctx.home + "/") else path


def usable(guard, path):
    """A real (non-symlink) path the guard would let us remove."""
    if os.path.islink(path) or not os.path.lexists(path):
        return False
    try:
        fd, _, _ = guard.open_parent(path)
    except fsafe.Refused:
        return False
    os.close(fd)
    return path not in guard.mounts


def path_item(ctx, guard, path, label=None, note=""):
    size = fsafe.disk_usage(guard, path)
    return Item(path, label or short(ctx, path), size, note=note) if size else None


def matches(ctx, guard, patterns):
    seen = []
    for pattern in patterns:
        for path in sorted(glob.glob(expand(ctx, pattern), include_hidden=True)):
            if path not in seen and usable(guard, path):
                seen.append(path)
    # A folder inside another match would be counted and removed twice.
    return [p for p in seen if not any(p.startswith(other + "/") for other in seen)]


def busy_words(ctx, spec):
    names, patterns, locks = [], [], []
    for word in spec.split():
        if word.startswith("re:"):
            patterns.append(word[3:])
        elif word.startswith("lock:"):
            locks.append(expand(ctx, word[5:]))
        else:
            names.append(word)
    return names, patterns, locks


def collect(target, ctx, guard, paths, app=None, spec="", size_zero=False):
    """Items for paths that no running process is using."""
    procs = ctx.procs()
    if spec and procs.running(*busy_words(ctx, spec)):
        if paths:
            target.busy.append(app or spec.split()[0])
        return []
    items = []
    for path in paths:
        if procs.uses(path):
            target.busy.append(app or os.path.basename(path))
            continue
        item = path_item(ctx, guard, path)
        if item:
            items.append(item)
    return items


def path_target(row):
    id, section, tier, label, patterns, spec = row

    def scan(target, ctx, guard):
        paths = matches(ctx, guard, patterns)
        if id == "aur":  # yay keeps vcs.json next to the clones: it tracks -git packages
            paths = [p for p in paths if os.path.isdir(p)]
        return collect(target, ctx, guard, paths, label, spec)

    return Target(id, section, tier, label, scan)


# --- removal -----------------------------------------------------------------

def delete_items(target, ctx, guard, items):
    total = fsafe.Result()
    for item in items:
        done = fsafe.remove(guard, item.path, item.ident)
        total.bytes += done.bytes
        total.removed += done.removed
        total.skipped += done.skipped
        total.failed += done.failed
    return total


def empty_items(target, ctx, guard, items):
    total = fsafe.Result()
    for item in items:
        done = fsafe.remove(guard, item.path, item.ident, contents_only=True)
        total.bytes += done.bytes
        total.removed += done.removed
        total.skipped += done.skipped
        total.failed += done.failed
    return total


def trash_items(target, ctx, guard, items):
    total = fsafe.Result()
    total.trashed = []
    for item in items:
        try:
            stored = fsafe.trash(guard, item.path, item.ident)
        except fsafe.Refused as refusal:
            total.skipped.append(str(refusal))
            continue
        total.removed += 1
        total.bytes += item.bytes
        total.trashed.append([stored, item.path])
    return total


# --- browsers ----------------------------------------------------------------

def prewarm_only(ctx, lock, desktop):
    """The running browser is just Omarchy's hidden warm-up instance."""
    pid = lock_pid(lock)
    if pid is None or not desktop:
        return False
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as handle:
            if b"--keep-alive-for-test" not in handle.read():
                return False
    except OSError:
        return False
    status, default = ctx.run(["omarchy-cmd-default-browser"])
    if status != 0 or default.strip() != desktop:
        return False
    if ctx.run(["systemctl", "--user", "is-active", "--quiet", "omarchy-browser-prewarm.service"])[0] != 0:
        return False
    return ctx.which("omarchy-runs-browser") is not None and ctx.run(["omarchy-runs-browser"])[0] != 0


def chromium_target(id, label, cache, profile, desktop):
    patterns = [f"$CACHE/{cache}"] + [f"$CONFIG/{profile}/{p}" for p in rules.CHROMIUM_CACHES]

    def lock_of(ctx):
        return f"{ctx.config_home}/{profile}/SingletonLock"

    def scan(target, ctx, guard):
        paths = matches(ctx, guard, patterns)
        target.prewarm = prewarm_only(ctx, lock_of(ctx), desktop)
        if target.prewarm:
            target.note = "pauses the browser warm-up"
            return [i for i in (path_item(ctx, guard, p) for p in paths) if i]
        if lock_pid(lock_of(ctx)) is not None:
            if paths:
                target.busy.append(label)
            return []
        return collect(target, ctx, guard, paths, label)

    def clean(target, ctx, guard, items):
        if not target.prewarm:
            return delete_items(target, ctx, guard, items)
        unit = "omarchy-browser-prewarm.service"
        result = fsafe.Result()
        if ctx.run(["systemctl", "--user", "stop", unit])[0] != 0:
            result.skipped.append(f"could not pause {unit}")
            return result
        try:
            for _ in range(30):
                if lock_pid(lock_of(ctx)) is None:
                    return delete_items(target, ctx, guard, items)
                time.sleep(0.1)
            result.skipped.append(f"{label} stayed open")
            return result
        finally:
            ctx.run(["systemctl", "--user", "start", unit])

    target = Target(id, "browsers", "regen", f"{label} cache", scan, clean)
    target.prewarm = False
    return target


def firefox_target(id, label, cache, profiles, names):
    spec = names + (f" lock:~/{profiles}/*/lock" if profiles else "")
    return path_target((id, "browsers", "regen", f"{label} cache", [f"$CACHE/{cache}"], spec))


def browser_models():
    def scan(target, ctx, guard):
        items = []
        for _, label, _, profile, _ in rules.CHROMIUM:
            paths = matches(ctx, guard, [f"$CONFIG/{profile}/{m}" for m in rules.CHROMIUM_MODELS])
            items += collect(target, ctx, guard, paths, label, f"lock:$CONFIG/{profile}/SingletonLock")
        return items

    return Target("browser-ai-models", "browsers", "opt", "On-device browser AI models", scan)


# --- apps found by looking ---------------------------------------------------

def electron_target():
    skip = {"chromium", "google-chrome", "google-chrome-beta", "google-chrome-unstable", "microsoft-edge",
            "BraveSoftware", "vivaldi", "opera"}

    def scan(target, ctx, guard):
        items = []
        for root in sorted(glob.glob(f"{glob.escape(ctx.config_home)}/*", include_hidden=True)):
            app = os.path.basename(root)
            if app in skip or not any(os.path.isdir(f"{root}/{m}") for m in ("GPUCache", "Code Cache")):
                continue
            paths = matches(ctx, guard, [f"{glob.escape(root)}/{sub}" for sub in rules.ELECTRON])
            procs = ctx.procs()
            running = (procs.running([app.lower().replace(" ", "-")], locks=[f"{glob.escape(root)}/SingletonLock"])
                       or (len(app) >= 4 and procs.running(
                           patterns=[rf"(^|[/\s_-]){_literal(app)}([/\s._-]|$)"])))
            if running:
                if paths:
                    target.busy.append(app)
                continue
            items += collect(target, ctx, guard, paths, app)
        return items

    return Target("app-caches", "apps", "regen", "Desktop app caches", scan)


def _literal(text):
    import re
    return re.escape(text)


def flatpak_cache_target():
    def scan(target, ctx, guard):
        running = set()
        if ctx.which("flatpak"):
            running = set(ctx.run(["flatpak", "ps", "--columns=application"])[1].split())
        items = []
        for cache in sorted(glob.glob(f"{glob.escape(ctx.home)}/.var/app/*/cache")):
            app = cache.split("/")[-2]
            paths = [p for p in matches(ctx, guard, [f"{glob.escape(cache)}/*"])
                     if os.path.basename(p) not in ("huggingface", "torch", "whisper", "lm-studio", "ollama",
                                                    "ms-playwright", "puppeteer", "Cypress", "JetBrains",
                                                    "Google", "lutris", "deno", "nvidia")
                     and "shader_cache" not in p]
            if app in running:
                if paths:
                    target.busy.append(app)
                continue
            items += collect(target, ctx, guard, paths, app)
        return items

    return Target("flatpak-caches", "apps", "regen", "Flatpak app caches", scan)


def unclassified_target(claimed):
    def scan(target, ctx, guard):
        paths = [p for p in matches(ctx, guard, ["$CACHE/*"])
                 if os.path.isdir(p)
                 and os.path.basename(p) not in claimed | rules.PROTECTED_CACHE_NAMES
                 and not p.endswith(rules.PROTECTED_CACHE_SUFFIXES)]
        return collect(target, ctx, guard, paths)

    return Target("unclassified", "review", "unknown", "Unrecognised folders in ~/.cache", scan, per_item=True)


# --- trash -------------------------------------------------------------------

def trash_target():
    def scan(target, ctx, guard):
        items = []
        for root in [f"{ctx.data}/Trash"] + guard.external_trash():
            for sub in ("files", "info", "expunged"):
                path = f"{root}/{sub}"
                if os.path.isdir(path) and not os.path.islink(path) and os.listdir(path):
                    items.append(Item(path, short(ctx, path), fsafe.disk_usage(guard, path)))
        return items

    return Target("trash", "system", "final", "Empty the Trash", scan, empty_items)


# --- downloads ---------------------------------------------------------------

def downloads_dir(ctx):
    status, out = ctx.run(["xdg-user-dir", "DOWNLOAD"])
    value = out.strip().rstrip("/")
    if status == 0 and value.startswith(ctx.home + "/"):
        return value
    return f"{ctx.home}/Downloads"


def old_files(ctx, guard, suffixes, days, use_ctime):
    root = downloads_dir(ctx)
    limit = time.time() - days * DAY
    for path in matches(ctx, guard, [f"{glob.escape(root)}/*"]):
        info = os.lstat(path)
        if (stat.S_ISREG(info.st_mode) and path.lower().endswith(suffixes) and info.st_mtime < limit
                and (not use_ctime or info.st_ctime < limit)):
            yield path


def installers_target():
    suffixes = (".deb", ".rpm", ".pkg.tar.zst", ".pkg.tar.xz", ".iso", ".dmg", ".exe", ".msi")

    def scan(target, ctx, guard):
        return collect(target, ctx, guard,
                       list(old_files(ctx, guard, suffixes, ctx.config["stale_days"], True)))

    return Target("installers", "review", "personal", "Old installers in Downloads", scan, per_item=True)


def partials_target():
    def scan(target, ctx, guard):
        return collect(target, ctx, guard,
                       list(old_files(ctx, guard, (".crdownload", ".part"), 7, False)))

    return Target("partial-downloads", "system", "personal", "Unfinished downloads", scan, per_item=True)


# --- old versions and leftovers of updates -----------------------------------

def old_versions_target():
    def scan(target, ctx, guard):
        pairs = [(f"{ctx.data}/{n}/versions", f"{ctx.home}/.local/bin/{n}")
                 for n in ("claude", "codex", "cursor-agent")]
        pairs += [(p, f"{ctx.home}/.local/bin/copilot")
                  for p in glob.glob(f"{glob.escape(ctx.home)}/.copilot/pkg/*")]
        paths = []
        for root, link in pairs:
            if not os.path.isdir(root) or not os.path.islink(link):
                continue
            active = os.path.realpath(link)
            if not active.startswith(os.path.realpath(root) + "/"):
                continue
            current = active[len(os.path.realpath(root)) + 1:].split("/")[0]
            others = [p for p in matches(ctx, guard, [f"{glob.escape(root)}/*"]) if os.path.basename(p) != current]
            others.sort(key=lambda p: os.lstat(p).st_mtime, reverse=True)
            paths += others[1:]  # keep one previous version
        return collect(target, ctx, guard, paths)

    return Target("ai-cli-versions", "dev", "regen", "Old AI CLI versions", scan)


def editor_extensions_target():
    editors = [(".vscode/extensions", "VS Code", "code"), (".vscode-insiders/extensions", "VS Code Insiders",
               "code-insiders"), (".vscode-oss/extensions", "VSCodium", "codium vscodium code-oss"),
               (".cursor/extensions", "Cursor", "cursor")]

    def scan(target, ctx, guard):
        import json
        items = []
        for rel, label, spec in editors:
            root = f"{ctx.home}/{rel}"
            try:
                with open(f"{root}/.obsolete", encoding="utf-8") as handle:
                    obsolete = json.load(handle)
                names = [k for k, v in obsolete.items() if v is True and k not in ("", ".", "..") and "/" not in k]
            except (OSError, ValueError, AttributeError):
                continue
            paths = [f"{root}/{n}" for n in names if usable(guard, f"{root}/{n}")]
            items += collect(target, ctx, guard, paths, label, spec)
        return items

    return Target("editor-extensions", "dev", "regen", "Obsolete editor extensions", scan)


# --- project build output ----------------------------------------------------

JS, PY = ("package.json",), ("pyproject.toml", "setup.py", "setup.cfg", "tox.ini", "noxfile.py")
ARTIFACTS = {
    **{n: JS for n in ("node_modules", ".next", ".nuxt", ".output", ".svelte-kit", ".astro", ".expo",
                       ".turbo", ".parcel-cache", ".angular", "coverage")},
    **{n: PY for n in (".tox", ".nox", ".pytest_cache", ".mypy_cache", ".ruff_cache")},
    "target": ("Cargo.toml", "pom.xml"), ".gradle": ("build.gradle*", "settings.gradle*"),
    ".cxx": ("build.gradle*",), ".zig-cache": ("build.zig",), "zig-out": ("build.zig",),
    ".dart_tool": ("pubspec.yaml",), "vendor": ("composer.json",),
    "_build": ("mix.exs", "dune-project", "rebar.config"), ".stack-work": ("stack.yaml",),
    ".terragrunt-cache": ("terragrunt.hcl",), ".build": ("Package.swift",), ".venv": (), "venv": (),
}


def is_artifact(path):
    parent, name = os.path.split(path)
    if name in (".venv", "venv"):
        return os.path.isfile(f"{path}/pyvenv.cfg")
    if name == "target" and os.path.isdir(f"{path}/deploy"):
        return False  # Solana keeps program keys there
    return any(glob.glob(f"{glob.escape(parent)}/{marker}") for marker in ARTIFACTS[name])


def changed_since(root, limit, depth):
    """Anything modified after limit, looking `depth` levels down, skipping build output."""
    try:
        if os.lstat(root).st_mtime > limit:
            return True
        with os.scandir(root) as entries:
            for entry in entries:
                if entry.name in ARTIFACTS or entry.name == ".DS_Store":
                    continue
                if entry.stat(follow_symlinks=False).st_mtime > limit:
                    return True
                if depth > 1 and entry.is_dir(follow_symlinks=False) and changed_since(entry.path, limit, depth - 1):
                    return True
    except OSError:
        return True
    return False


def git_keeps(ctx, path):
    """Tracked files, or git unable to tell."""
    parent, name = os.path.split(path)
    if not ctx.which("git"):
        probe = parent
        while probe.startswith(ctx.home):
            if os.path.exists(f"{probe}/.git"):
                return True
            probe = os.path.dirname(probe)
        return False
    status, _ = ctx.run(["git", "-C", parent, "rev-parse", "--is-inside-work-tree"])
    if status != 0:
        probe = parent
        while probe.startswith(ctx.home):
            if os.path.exists(f"{probe}/.git"):
                return True  # a repository git refuses to read
            probe = os.path.dirname(probe)
        return False
    status, out = ctx.run(["git", "-C", parent, "ls-files", "--", name])
    return status != 0 or bool(out.strip())


def workspace_root(project, root):
    probe = project
    while probe == root or probe.startswith(root + "/"):
        if any(os.path.isfile(f"{probe}/{f}") for f in
               ("pnpm-workspace.yaml", "lerna.json", "nx.json", "turbo.json")):
            return probe
        try:
            with open(f"{probe}/package.json", errors="replace") as handle:
                if '"workspaces"' in handle.read():
                    return probe
        except OSError:
            pass
        probe = os.path.dirname(probe)
    return project


def projects_target():
    def scan(target, ctx, guard):
        limit = time.time() - ctx.config["stale_days"] * DAY
        procs = ctx.procs()
        items = []
        for name in ctx.config["project_dirs"]:
            root = name if name.startswith("/") else f"{ctx.home}/{name}"
            if root == ctx.home or not root.startswith(ctx.home + "/") or os.path.islink(root) or guard.protected(root):
                continue
            for base, dirs, _ in os.walk(root):
                if base[len(root):].count("/") >= 6:
                    dirs[:] = []
                    continue
                found = [d for d in dirs if d in ARTIFACTS]
                dirs[:] = [d for d in dirs if d not in ARTIFACTS and d != ".git"
                           and f"{base}/{d}" not in guard.mounts]
                for artifact in found:
                    path = f"{base}/{artifact}"
                    if not usable(guard, path) or not is_artifact(path):
                        continue
                    if procs.uses(base) or procs.uses(workspace_root(base, root)):
                        target.busy.append(os.path.basename(base))
                        continue
                    if (os.lstat(path).st_mtime > limit or changed_since(base, limit, 3)
                            or git_keeps(ctx, path)):
                        continue
                    item = path_item(ctx, guard, path)
                    if item:
                        items.append(item)
        return items

    return Target("project-artifacts", "projects", "opt", "Stale project builds", scan, per_item=False)


# --- broken launchers and large files ----------------------------------------

def launch_program(path):
    """The program a desktop entry runs, or None when we cannot be sure."""
    section, line = None, None
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                raw = raw.strip()
                if raw.startswith("["):
                    section = raw
                elif section == "[Desktop Entry]" and raw.startswith("Exec="):
                    line = raw[5:]
                    break
    except OSError:
        return None
    if not line:
        return None
    try:
        words = shlex.split(line)
    except ValueError:
        return None
    if words and os.path.basename(words[0]) == "env":
        words = words[1:]
    while words and "=" in words[0] and not words[0].startswith("/"):
        words = words[1:]
    if not words or words[0].startswith("-") or "$" in words[0] or "\\" in words[0]:
        return None
    return words[0]


def broken_launchers_target():
    def scan(target, ctx, guard):
        items = []
        for path in matches(ctx, guard, ["$DATA/applications/*.desktop", "$CONFIG/autostart/*.desktop"]):
            program = launch_program(path)
            if not program:
                continue
            found = (os.access(program, os.X_OK) if program.startswith("/")
                     else ctx.which(program) or os.access(f"{ctx.home}/.local/bin/{program}", os.X_OK))
            if not found:
                items.append(Item(path, f"{os.path.basename(path)} → {program}", os.lstat(path).st_blocks * 512))
        return items

    return Target("broken-launchers", "review", "personal", "Broken launchers", scan, per_item=True)


def large_files_target():
    def scan(target, ctx, guard):
        minimum = ctx.config["large_mb"] * 1024 * 1024
        found = []
        device = os.stat(ctx.home).st_dev
        for base, dirs, files in os.walk(ctx.home):
            dirs[:] = [d for d in dirs
                       if d not in ("node_modules", ".git") and not (base == ctx.home and d.startswith("."))
                       and not guard.protected(f"{base}/{d}") and f"{base}/{d}" not in guard.mounts]
            for name in files:
                path = f"{base}/{name}"
                try:
                    info = os.lstat(path)
                except OSError:
                    continue
                if (stat.S_ISREG(info.st_mode) and info.st_dev == device and info.st_blocks * 512 >= minimum
                        and not guard.protected(path)):
                    found.append(Item(path, short(ctx, path), info.st_blocks * 512,
                                      note=time.strftime("%Y-%m-%d", time.localtime(info.st_mtime))))
        return sorted(found, key=lambda i: -i.bytes)[:100]

    return Target("large-files", "review", "personal", "Large files", scan, per_item=True)


def build_path_targets():
    targets = [path_target(row) for row in rules.PATHS]
    targets += [chromium_target(*row) for row in rules.CHROMIUM]
    targets += [firefox_target(*row) for row in rules.FIREFOX]
    claimed = set()
    patterns = [p for row in rules.PATHS for p in row[4]]
    patterns += [f"$CACHE/{row[2]}" for row in rules.CHROMIUM + rules.FIREFOX]
    for pattern in patterns:
        if pattern.startswith("$CACHE/"):
            first = pattern.split("/")[1]
            if "*" not in first:
                claimed.add(first)
    claimed |= {"mise", "uv", "go-build"}
    targets += [browser_models(), electron_target(), flatpak_cache_target(), unclassified_target(claimed),
                trash_target(), installers_target(), partials_target(), old_versions_target(),
                editor_extensions_target(), projects_target(), broken_launchers_target(), large_files_target()]
    return targets
