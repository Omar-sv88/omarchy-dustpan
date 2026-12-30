"""What takes up the space. Reads sizes only; nothing here removes or opens a file."""

import json
import os
import stat
import time

from . import fsafe
from .context import write_json
from .plan import Error

KEPT = 1024 * 1024       # folders smaller than this are cheap to walk again
FRESH = 600              # seconds a walk stays usable
SHOWN = 100


def walk(path, device, mounts, seen, sizes):
    """(bytes, partial) under a directory, without following links or leaving its filesystem.

    Totals of large folders are recorded in sizes.
    """
    # An explicit stack: a deep tree must not exhaust recursion.
    # frame: path, entries left, bytes, partial, bytes counted in another folder
    stack = [[path, None, 0, False, 0]]
    result = (0, False)
    while stack:
        frame = stack[-1]
        if frame[1] is None:
            try:
                with os.scandir(frame[0]) as entries:
                    # Always in name order, so a file shared by two folders is counted in the same one.
                    frame[1] = sorted(entries, key=lambda e: e.name, reverse=True)
            except OSError:
                frame[1], frame[3] = [], True
        if frame[1]:
            entry = frame[1].pop()
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                frame[3] = True
                continue
            if stat.S_ISDIR(info.st_mode):
                if info.st_dev == device and entry.path not in mounts:
                    stack.append([entry.path, None, info.st_blocks * 512, False, 0])
                continue
            if info.st_nlink > 1:
                if (info.st_dev, info.st_ino) in seen:
                    frame[4] += info.st_blocks * 512
                    continue
                seen.add((info.st_dev, info.st_ino))
            frame[2] += info.st_blocks * 512
            continue
        stack.pop()
        result = (frame[2], frame[3])
        # Also a folder that only looks small because its files were counted elsewhere:
        # measuring it again on its own would count them twice.
        if frame[2] + frame[4] >= KEPT:
            sizes[frame[0]] = [frame[2], frame[3]]
        if stack:
            stack[-1][2] += frame[2]
            stack[-1][3] = stack[-1][3] or frame[3]
            stack[-1][4] += frame[4]
    return result


def cached(ctx, path, device):
    """Folder sizes from a recent walk that covered this path."""
    try:
        with open(f"{ctx.state_dir}/explore.json", encoding="utf-8", errors="surrogateescape") as handle:
            found = json.load(handle)
        root = found["root"]
        # A walk never leaves its volume, so it says nothing about another one.
        if found["device"] == device and time.time() - found["at"] < FRESH and (path == root or path.startswith(root.rstrip("/") + "/")):
            return found
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def explore(ctx, path=None, refresh=False):
    path = os.path.realpath(path or ctx.home)
    try:
        info = os.lstat(path)
        with os.scandir(path) as listing:
            children = list(listing)
    except OSError as error:
        raise Error(f"cannot read {path}: {error.strerror}") from None
    mounts = fsafe.Guard(ctx).mounts
    cache = None if refresh else cached(ctx, path, info.st_dev)
    if cache is None:
        sizes = {}
        walk(path, info.st_dev, mounts, set(), sizes)
        cache = {"root": path, "device": info.st_dev, "at": time.time(), "sizes": sizes}
        os.makedirs(ctx.state_dir, mode=0o700, exist_ok=True)
        write_json(f"{ctx.state_dir}/explore.json", cache)

    entries, seen = [], set()
    for child in children:
        try:
            meta = child.stat(follow_symlinks=False)
        except OSError:
            continue
        size, partial = meta.st_blocks * 512, False
        if stat.S_ISLNK(meta.st_mode):
            kind = "link"
        elif not stat.S_ISDIR(meta.st_mode):
            kind = "file"
        elif meta.st_dev != info.st_dev or child.path in mounts:
            # Another disk or volume: measured only if the user goes into it.
            kind, size = "volume", -1
        else:
            kind = "dir"
            known = cache["sizes"].get(child.path)
            size, partial = known if known else walk(child.path, info.st_dev, mounts, seen, {})
        entries.append({"name": child.name, "path": child.path, "kind": kind, "bytes": size, "partial": partial})
    entries.sort(key=lambda e: (-e["bytes"], e["name"]))

    space = os.statvfs(path)
    rest = entries[SHOWN:]
    return {
        "path": path, "parent": None if path == "/" else os.path.dirname(path),
        "bytes": sum(max(e["bytes"], 0) for e in entries), "partial": any(e["partial"] for e in entries),
        "entries": entries[:SHOWN], "more": {"count": len(rest), "bytes": sum(max(e["bytes"], 0) for e in rest)},
        "freeBytes": space.f_bavail * space.f_frsize, "totalBytes": space.f_blocks * space.f_frsize,
        "age": int(time.time() - cache["at"]),
    }
