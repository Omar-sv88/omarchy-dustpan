"""Guarded deletion and Trash.

Paths are only ever walked one component at a time through directory file
descriptors opened with O_NOFOLLOW, so a folder swapped for a symlink between
the check and the removal cannot redirect it. Nothing crosses a mount or a
Btrfs subvolume.
"""

import configparser
import errno
import fnmatch
import glob
import json
import os
import stat
import time
import urllib.parse

DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC

# Never removed, moved or emptied, nor is anything below them.
SECRET_TREES = (".ssh", ".gnupg", ".aws", ".password-store", ".local/share/keyrings", ".pki",
                ".local/share/omarchy/agent-local", ".local/state/omarchy/agent-local")
# These names are refused wherever they turn up inside something being moved.
SECRET_NAMES = {".ssh", ".gnupg", ".password-store", "keyrings"}
# The directory itself stays; things inside it can be cleaned.
KEEP_DIRS = (".cache", ".config", ".local", ".local/share", ".local/state", ".var", ".var/app",
             ".claude", ".codex", ".gemini", ".local/share/Trash", "Downloads", "Documents",
             "Pictures", "Videos", "Music", "Desktop")


class Refused(Exception):
    pass


def cloud_dirs(ctx):
    """Folders a sync client owns, read from each client's own settings."""
    found = set()
    home = ctx.home
    for name in os.listdir(home) if os.path.isdir(home) else []:
        lowered = name.lower()
        if lowered.startswith(("dropbox", "onedrive", "google drive", "nextcloud", "pclouddrive",
                               "megasync", "syncthing")) or name in ("My Drive", "Box", "MEGA", "Sync"):
            found.add(f"{home}/{name}")
    try:
        with open(f"{home}/.dropbox/info.json") as handle:
            found.update(v["path"] for v in json.load(handle).values() if "path" in v)
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(f"{ctx.config_home}/Nextcloud/nextcloud.cfg")
        for section in parser.sections():
            found.update(v for k, v in parser.items(section) if k.endswith("localpath"))
    except (configparser.Error, UnicodeError):
        pass
    try:
        with open(f"{ctx.config_home}/onedrive/config") as handle:
            for line in handle:
                key, _, value = line.partition("=")
                if key.strip() == "sync_dir":
                    found.add(os.path.expanduser(value.strip().strip('"').replace("~", home, 1)))
    except OSError:
        pass
    try:
        with open(f"{ctx.state}/syncthing/config.xml") as handle:
            for part in handle.read().split('path="')[1:]:
                found.add(part.split('"', 1)[0].replace("~", home, 1))
    except OSError:
        pass
    return {p.rstrip("/") for p in found if p.startswith("/") and p.rstrip("/") != home}


class Guard:
    def __init__(self, ctx):
        self.ctx = ctx
        home = ctx.home
        self.trees = {f"{home}/{p}" for p in SECRET_TREES} | cloud_dirs(ctx)
        self.trees |= {ctx.config_dir, ctx.state_dir}
        # The running shell keeps its own caches.
        self.trees |= {f"{ctx.cache}/quickshell", f"{ctx.cache}/omarchy"}
        self.keep = {home} | {f"{home}/{p}" for p in KEEP_DIRS}
        self.keep |= {ctx.cache, ctx.data, ctx.config_home, ctx.state, f"{ctx.data}/Trash"}
        self.excluded = []
        for entry in ctx.config["exclude"] or []:
            if entry.startswith("~/"):
                entry = home + entry[1:]
            if entry.startswith("/"):
                self.excluded.append(entry.rstrip("/"))
        # An excluded path reached through a symlink protects its real location too.
        for entry in list(self.excluded):
            for match in glob.glob(entry) or ([entry] if os.path.exists(entry) else []):
                real = os.path.realpath(match)
                if real != match:
                    self.excluded.append(glob.escape(real))
        self.mounts = self._read_mounts()

    def _read_mounts(self):
        mounts = set()
        try:
            with open(self.ctx.mountinfo, encoding="utf-8", errors="surrogateescape") as handle:
                for line in handle:
                    point = line.split()[4]
                    for code, char in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
                        point = point.replace(code, char)
                    mounts.add(point.rstrip("/") or "/")
        except OSError as error:
            raise Refused(f"cannot read the mount table: {error}") from error
        return mounts

    def external_trash(self):
        """Trash folders at the top of removable drives."""
        uid = os.getuid()
        user = self.ctx.env.get("USER", "")
        found = []
        for mount in sorted(self.mounts):
            if mount.startswith((f"/run/media/{user}/", "/media/")):
                path = f"{mount}/.Trash-{uid}"
                if os.path.isdir(path) and not os.path.islink(path):
                    found.append(path)
        return found

    def is_excluded(self, path):
        for entry in self.excluded:
            if path == entry or path.startswith(entry + "/") or fnmatch.fnmatchcase(path, entry):
                return True
        return False

    def protected(self, path):
        """Path is a secret, synced or excluded, or lives inside one."""
        if any(path == t or path.startswith(t + "/") for t in self.trees):
            return True
        return self.is_excluded(path)

    def anchor(self, path):
        """The trusted directory a path is walked from."""
        for trash in self.external_trash():
            if path.startswith(trash + "/"):
                return trash
        if path.startswith(self.ctx.home + "/"):
            return self.ctx.home
        raise Refused(f"outside your home: {path}")

    def check(self, path):
        if (not path.startswith("/") or os.path.normpath(path) != path
                or any(ord(c) < 32 and c != "\t" for c in path)):
            raise Refused(f"unsafe path: {path!r}")
        if path in self.keep:
            raise Refused(f"never removed: {path}")
        if self.protected(path):
            raise Refused(f"protected: {path}")
        return self.anchor(path)

    def open_parent(self, path):
        """(fd of the parent directory, leaf name, device of the anchor)."""
        anchor = self.check(path)
        parts = path[len(anchor) + 1:].split("/")
        try:
            fd = os.open(anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        except OSError as error:
            raise Refused(f"cannot open {anchor}: {error.strerror}") from error
        device = os.fstat(fd).st_dev
        current = anchor
        try:
            for part in parts[:-1]:
                current = f"{current}/{part}"
                nxt = os.open(part, DIR_FLAGS, dir_fd=fd)
                os.close(fd)
                fd = nxt
                if current in self.mounts or os.fstat(fd).st_dev != device:
                    raise Refused(f"crosses a mount: {current}")
        except OSError as error:
            os.close(fd)
            raise Refused(f"cannot open {current}: {error.strerror}") from error
        except Refused:
            os.close(fd)
            raise
        return fd, parts[-1], device


class Result:
    def __init__(self):
        self.bytes = 0
        self.removed = 0
        self.skipped = []
        self.failed = []


def _open_child(parent_fd, name):
    try:
        return os.open(name, DIR_FLAGS, dir_fd=parent_fd)
    except PermissionError:
        # Read-only trees such as the Go module cache.
        mode = os.stat(name, dir_fd=parent_fd, follow_symlinks=False).st_mode
        os.chmod(name, stat.S_IMODE(mode) | 0o700, dir_fd=parent_fd, follow_symlinks=False)
        return os.open(name, DIR_FLAGS, dir_fd=parent_fd)


def _unlink(parent_fd, name, info, result, path):
    try:
        try:
            os.unlink(name, dir_fd=parent_fd)
        except PermissionError:
            os.fchmod(parent_fd, stat.S_IMODE(os.fstat(parent_fd).st_mode) | 0o700)
            os.unlink(name, dir_fd=parent_fd)
    except FileNotFoundError:
        return
    except OSError:
        result.failed.append(path)
        return
    result.removed += 1
    if info.st_nlink == 1:
        result.bytes += info.st_blocks * 512


def _remove_entry(guard, parent_fd, name, path, device, result):
    """Remove one entry. Returns False when something inside it had to stay."""
    if guard.protected(path) or path in guard.keep:
        result.skipped.append(path)
        return False
    try:
        info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    except FileNotFoundError:
        return True
    except OSError:
        result.failed.append(path)
        return False
    if path in guard.mounts or info.st_dev != device:
        result.skipped.append(path)
        return False
    if not stat.S_ISDIR(info.st_mode):
        before = len(result.failed)
        _unlink(parent_fd, name, info, result, path)
        return len(result.failed) == before
    try:
        fd = _open_child(parent_fd, name)
    except OSError:
        result.failed.append(path)
        return False
    try:
        empty = os.fstat(fd).st_dev == device and _empty(guard, fd, path, device, result)
    finally:
        os.close(fd)
    if not empty:
        return False
    try:
        os.rmdir(name, dir_fd=parent_fd)
    except OSError:
        result.failed.append(path)
        return False
    result.removed += 1
    return True


def _empty(guard, fd, path, device, result):
    try:
        names = os.listdir(fd)
    except OSError:
        result.failed.append(path)
        return False
    empty = True
    for name in names:
        if not _remove_entry(guard, fd, name, f"{path}/{name}", device, result):
            empty = False
    return empty


def remove(guard, path, contents_only=False):
    """Delete a path, or only what is inside it. Protected entries stay behind."""
    result = Result()
    try:
        parent, name, device = guard.open_parent(path) if not contents_only else _open_for_contents(guard, path)
    except Refused as refusal:
        result.skipped.append(str(refusal))
        return result
    try:
        if contents_only:
            if path in guard.mounts:
                result.skipped.append(path)
                return result
            try:
                fd = _open_child(parent, name)
            except FileNotFoundError:
                return result
            except OSError:
                result.skipped.append(path)
                return result
            try:
                if os.fstat(fd).st_dev == device:
                    _empty(guard, fd, path, device, result)
                else:
                    result.skipped.append(path)
            finally:
                os.close(fd)
        else:
            _remove_entry(guard, parent, name, path, device, result)
    finally:
        os.close(parent)
    return result


def _open_for_contents(guard, path):
    # Emptying a kept directory (Trash/files, ~/.thumbnails) is fine; removing it is not.
    was_kept = path in guard.keep
    if was_kept:
        guard.keep.discard(path)
    try:
        return guard.open_parent(path)
    finally:
        if was_kept:
            guard.keep.add(path)


def holds_protected(guard, path):
    """Whether moving this path would carry along something that must stay."""
    if any(t == path or t.startswith(path + "/") for t in guard.trees):
        return True
    if any(e == path or e.startswith(path + "/") for e in guard.excluded):
        return True
    if os.path.islink(path) or not os.path.isdir(path):
        return False
    for base, dirs, files in os.walk(path, onerror=_raise):
        for name in dirs + files:
            child = f"{base}/{name}"
            if name in SECRET_NAMES or guard.protected(child) or child in guard.mounts:
                return True
    return False


def _raise(error):
    raise Refused(f"cannot inspect {error.filename}")


def trash(guard, path):
    """Move to the freedesktop Trash. Returns the name it got there."""
    ctx = guard.ctx
    if holds_protected(guard, path):
        raise Refused(f"holds protected files: {path}")
    parent, name, device = guard.open_parent(path)
    try:
        if path in guard.mounts:
            raise Refused(f"is a mount point: {path}")
        files, info = f"{ctx.data}/Trash/files", f"{ctx.data}/Trash/info"
        os.makedirs(files, mode=0o700, exist_ok=True)
        os.makedirs(info, mode=0o700, exist_ok=True)
        files_fd = os.open(files, DIR_FLAGS)
        try:
            if os.fstat(files_fd).st_dev != device or os.stat(name, dir_fd=parent, follow_symlinks=False).st_dev != device:
                raise Refused(f"on another filesystem than the Trash: {path}")
            stored, number = name, 1
            while True:
                record = f"{info}/{stored}.trashinfo"
                if not os.path.lexists(f"{files}/{stored}"):
                    try:
                        handle = os.open(record, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                        break
                    except FileExistsError:
                        pass
                number += 1
                stored = f"{name}.{number}"
            with os.fdopen(handle, "w") as out:
                quoted = urllib.parse.quote(os.fsencode(path))
                out.write(f"[Trash Info]\nPath={quoted}\nDeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n")
            try:
                os.rename(name, stored, src_dir_fd=parent, dst_dir_fd=files_fd)
            except OSError as error:
                os.unlink(record)
                reason = "on another filesystem than the Trash" if error.errno == errno.EXDEV else error.strerror
                raise Refused(f"{reason}: {path}") from error
        finally:
            os.close(files_fd)
    except OSError as error:
        raise Refused(f"{error.strerror}: {path}") from error
    finally:
        os.close(parent)
    return stored


def in_trash(ctx, stored, original):
    """Whether the Trash entry of that name is still the one that came from there.

    Names are reused once the Trash is emptied, so the name alone proves nothing.
    """
    if os.path.basename(stored) != stored or stored in ("", ".", ".."):
        return False
    try:
        with open(f"{ctx.data}/Trash/info/{stored}.trashinfo", encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return False
    recorded = next((line[5:] for line in lines if line.startswith("Path=")), None)
    return (recorded is not None and urllib.parse.unquote_to_bytes(recorded) == os.fsencode(original)
            and os.path.lexists(f"{ctx.data}/Trash/files/{stored}"))


def restore(guard, stored, original):
    """Put a trashed entry back where it was, never over something else."""
    ctx = guard.ctx
    if os.path.basename(stored) != stored or stored in ("", ".", ".."):
        raise Refused(f"bad Trash name: {stored}")
    source = f"{ctx.data}/Trash/files/{stored}"
    if not in_trash(ctx, stored, original):
        raise Refused(f"no longer in the Trash: {stored}")
    os.makedirs(os.path.dirname(original), exist_ok=True)
    parent, name, _ = guard.open_parent(original)
    try:
        if os.path.lexists(original):
            raise Refused(f"something else is there now: {original}")
        os.rename(source, name, dst_dir_fd=parent)
    finally:
        os.close(parent)
    try:
        os.unlink(f"{ctx.data}/Trash/info/{stored}.trashinfo")
    except FileNotFoundError:
        pass


def disk_usage(guard, path):
    """Allocated bytes under path, staying on its filesystem. Approximate on Btrfs."""
    try:
        info = os.lstat(path)
    except OSError:
        return 0
    total, seen, stack = info.st_blocks * 512, set(), []
    if stat.S_ISDIR(info.st_mode):
        stack.append(path)
    while stack:
        base = stack.pop()
        try:
            with os.scandir(base) as entries:
                for entry in entries:
                    try:
                        child = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if child.st_dev != info.st_dev or guard.is_excluded(entry.path):
                        continue
                    if child.st_nlink > 1 and not stat.S_ISDIR(child.st_mode):
                        if (child.st_dev, child.st_ino) in seen:
                            continue
                        seen.add((child.st_dev, child.st_ino))
                    total += child.st_blocks * 512
                    if stat.S_ISDIR(child.st_mode):
                        stack.append(entry.path)
        except OSError:
            continue
    return total
