"""Scan into a plan, apply a plan, remember what was done."""

import fcntl
import json
import os
import re
import secrets
import time

from . import fsafe
from .context import write_json
from .system import SUDO, build_command_targets
from .targets import build_path_targets

PLAN_TTL = 3600
PLAN_ID = re.compile(r"^[0-9a-f]{16}$")
UPDATE_FLOOR = 10 * 1024 ** 3


class Error(Exception):
    pass


def all_targets():
    return build_command_targets() + build_path_targets()


def free_bytes(path):
    info = os.statvfs(path)
    return info.f_bavail * info.f_frsize


def plan_path(ctx, plan_id):
    if not PLAN_ID.match(plan_id):
        raise Error("not a plan id")
    return f"{ctx.state_dir}/plans/{plan_id}.json"


def scan(ctx, only=(), skip=(), save=True, progress=lambda target: None):
    guard = fsafe.Guard(ctx)
    ctx.procs(refresh=True)
    excluded = set(ctx.config["exclude"] or [])
    selection = ctx.config["selection"]
    entries, errors = [], []
    for target in all_targets():
        if (only and target.id not in only) or target.id in skip or target.id in excluded:
            continue
        progress(target)
        try:
            items = target.scan(ctx, guard)
        except (OSError, fsafe.Refused) as error:
            errors.append(f"{target.id}: {error}")
            continue
        if not items and not target.busy:
            continue
        size = sum(max(i.bytes, 0) for i in items)
        if target.total is not None:
            size = min(size, target.total)
        preselected = target.preselect if selection is None else target.id in selection
        entries.append({
            "id": target.id, "section": target.section, "tier": target.tier, "label": target.label,
            "sudo": target.sudo, "perItem": target.per_item, "note": target.note,
            "bytes": size, "unknownSize": any(i.bytes < 0 for i in items),
            "selected": bool(items) and preselected and not target.per_item,
            "busy": sorted(set(target.busy)), "items": [i.as_dict() for i in items],
        })
    entries.sort(key=lambda e: -e["bytes"])
    plan = {
        "id": secrets.token_hex(8), "created": time.time(), "freeBytes": free_bytes(ctx.home),
        "updateFloorBytes": UPDATE_FLOOR, "errors": errors, "targets": entries, "chosen": None,
        "totalBytes": sum(e["bytes"] for e in entries),
        "selectedBytes": sum(e["bytes"] for e in entries if e["selected"]),
    }
    if save:
        os.makedirs(f"{ctx.state_dir}/plans", mode=0o700, exist_ok=True)
        for name in os.listdir(f"{ctx.state_dir}/plans"):
            path = f"{ctx.state_dir}/plans/{name}"
            if time.time() - os.path.getmtime(path) > PLAN_TTL:
                os.unlink(path)
        write_json(plan_path(ctx, plan["id"]), plan)
        write_json(f"{ctx.state_dir}/last-scan.json", plan)
    return plan


def last_scan(ctx):
    """The stored scan, without what has been excluded since. None if there is none."""
    try:
        with open(f"{ctx.state_dir}/last-scan.json", encoding="utf-8", errors="surrogateescape") as handle:
            found = json.load(handle)
    except FileNotFoundError:
        return None
    guard = fsafe.Guard(ctx)
    excluded = set(ctx.config["exclude"] or [])
    targets = []
    for entry in found["targets"]:
        if entry["id"] in excluded:
            continue
        items = [i for i in entry["items"] if not (i["path"] and guard.is_excluded(i["path"]))]
        if len(items) != len(entry["items"]):
            if not items and not entry["busy"]:
                continue
            entry = dict(entry, items=items, bytes=sum(max(i["bytes"], 0) for i in items))
        targets.append(entry)
    return dict(found, targets=targets, totalBytes=sum(e["bytes"] for e in targets),
                selectedBytes=sum(e["bytes"] for e in targets if e["selected"]))


def load(ctx, plan_id):
    try:
        with open(plan_path(ctx, plan_id), encoding="utf-8", errors="surrogateescape") as handle:
            plan = json.load(handle)
    except FileNotFoundError:
        raise Error("that plan no longer exists: scan again") from None
    if time.time() - plan["created"] > PLAN_TTL:
        raise Error("that plan has expired: scan again")
    return plan


def choose(plan, only=(), items=()):
    """{target id: set of item keys} from target ids and TARGET=KEY pairs."""
    known = {t["id"]: t for t in plan["targets"]}
    chosen = {}
    if not only and not items:
        if plan.get("chosen"):
            return {k: set(v) for k, v in plan["chosen"].items()}
        only = [t["id"] for t in plan["targets"] if t["selected"]]
    for target_id in only:
        if target_id not in known:
            raise Error(f"not in this plan: {target_id}")
        if known[target_id]["perItem"]:
            raise Error(f"{target_id} has to be picked item by item")
        chosen[target_id] = {i["key"] for i in known[target_id]["items"]}
    for pair in items:
        target_id, _, key = pair.partition("=")
        if target_id not in known or key not in {i["key"] for i in known[target_id]["items"]}:
            raise Error(f"not in this plan: {pair}")
        chosen.setdefault(target_id, set()).add(key)
    return {k: v for k, v in chosen.items() if v}


def select(ctx, plan_id, only=(), items=()):
    """Store a choice in the plan, so a terminal only needs the plan id."""
    plan = load(ctx, plan_id)
    plan["chosen"] = None
    chosen = choose(plan, only, items)
    plan["chosen"] = {k: sorted(v) for k, v in chosen.items()}
    write_json(plan_path(ctx, plan_id), plan)
    return chosen


class Lock:
    """One apply at a time, and none while pacman or omarchy update is working."""

    def __init__(self, ctx):
        self.ctx = ctx

    def __enter__(self):
        os.makedirs(self.ctx.runtime, exist_ok=True)
        self.handle = open(f"{self.ctx.runtime}/dustpan.lock", "a")
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.handle.close()
            raise Error("another cleanup is running") from None
        try:
            if os.path.exists(self.ctx.system_path("/var/lib/pacman/db.lck")):
                raise Error("pacman is running (or left /var/lib/pacman/db.lck behind)")
            try:
                with open(f"{self.ctx.runtime}/omarchy-update.lock") as update:
                    fcntl.flock(update, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Error("omarchy update is running") from None
            except FileNotFoundError:
                pass
        except Error:
            self.handle.close()
            raise
        return self

    def __exit__(self, *exc):
        self.handle.close()


def needs_sudo(plan, chosen):
    return [t["label"] for t in plan["targets"] if t["id"] in chosen and t["sudo"]]


def record_history(ctx, plan_id, freed, outcome, trashed):
    os.sync()
    record = {
        "id": plan_id, "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "estimatedBytes": sum(o["bytes"] for o in outcome if not o["trashed"]),
        "trashedBytes": sum(o["bytes"] for o in outcome if o["trashed"]),
        "freedBytes": freed, "trashed": trashed, "targets": outcome,
    }
    os.makedirs(ctx.state_dir, exist_ok=True)
    with open(f"{ctx.state_dir}/history.jsonl", "a", encoding="utf-8", errors="surrogateescape") as out:
        out.write(json.dumps(record) + "\n")
    write_json(f"{ctx.state_dir}/last-result.json", record)
    # What it listed is no longer there.
    try:
        os.unlink(f"{ctx.state_dir}/last-scan.json")
    except FileNotFoundError:
        pass
    return record


def apply(ctx, plan_id, chosen, report=lambda line: None):
    with Lock(ctx):
        plan = load(ctx, plan_id)
        # Single use: whoever gets here first consumes it.
        os.unlink(plan_path(ctx, plan_id))
        guard = fsafe.Guard(ctx)
        ctx.procs(refresh=True)
        targets = {t.id: t for t in all_targets()}
        outcome, trashed = [], []
        before = free_bytes(ctx.home)
        asked_sudo = False
        try:
            for entry in plan["targets"]:
                wanted = chosen.get(entry["id"])
                target = targets.get(entry["id"])
                if not wanted or target is None:
                    continue
                report(entry["label"])
                ctx.procs(refresh=True)
                planned = {i["key"]: i for i in entry["items"] if i["key"] in wanted}
                # The rule decides again; the plan only narrows it.
                current = [i for i in target.scan(ctx, guard)
                           if i.key in planned and i.ident == planned[i.key]["ident"]]
                gone = len(planned) - len(current)
                asked_sudo = asked_sudo or (bool(current) and target.sudo)
                result = target.clean_fn(target, ctx, guard, current) if current else fsafe.Result()
                skipped = list(result.skipped)
                if gone:
                    skipped.append(f"{gone} item(s) changed or in use since the scan")
                trashed += getattr(result, "trashed", [])
                outcome.append({"id": entry["id"], "label": entry["label"], "bytes": result.bytes,
                                "removed": result.removed, "skipped": skipped, "failed": result.failed,
                                "trashed": hasattr(result, "trashed")})
        finally:
            if asked_sudo:
                ctx.run([SUDO, "-k"])
            record = record_history(ctx, plan_id, free_bytes(ctx.home) - before, outcome, trashed)
    return record


def history(ctx, limit=20):
    try:
        with open(f"{ctx.state_dir}/history.jsonl", encoding="utf-8", errors="surrogateescape") as handle:
            return [json.loads(line) for line in handle.read().splitlines()[-limit:]]
    except FileNotFoundError:
        return []


def recent(ctx, limit=20):
    """History, newest first, saying how much of each can still be put back."""
    return [dict(r, restorable=sum(fsafe.in_trash(ctx, s, o) for s, o in r["trashed"]))
            for r in reversed(history(ctx, limit))]


def remember(ctx, plan_id, picked):
    """Make these targets the default choice, keeping what this scan did not show."""
    plan = load(ctx, plan_id)
    shown = {t["id"] for t in plan["targets"] if not t["perItem"]}
    unknown = set(picked) - shown
    if unknown:
        raise Error("not in this plan: " + ", ".join(sorted(unknown)))
    before = ctx.config["selection"]
    if before is None:
        before = [t.id for t in all_targets() if t.preselect and not t.per_item]
    ctx.config["selection"] = sorted(set(before) - shown | set(picked))
    ctx.save_config()


def undo(ctx, record_id):
    """Put back everything one cleanup moved to the Trash."""
    for record in history(ctx, 1000):
        if record["id"] == record_id:
            break
    else:
        raise Error("no such cleanup in the history")
    guard = fsafe.Guard(ctx)
    restored, failed = [], []
    with Lock(ctx):
        for stored, original in record["trashed"]:
            try:
                fsafe.restore(guard, stored, original)
                restored.append(original)
            except (fsafe.Refused, OSError) as error:
                failed.append(str(error))
    return {"restored": restored, "failed": failed}
