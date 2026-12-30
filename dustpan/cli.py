"""The only front end to the engine: the panel calls it with --json."""

import argparse
import json
import os
import sys

from . import explore, fsafe, maintain, memory, plan as plans, schedule, uninstall
from .context import LIMITS, write_json, Context

VERSION = "1.0.0"
CLI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "dustpan")


def human(size):
    if size < 0:
        return "?"
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


def clean_text(text):
    """File names are untrusted: no control characters reach the terminal."""
    return "".join(c if c.isprintable() else "?" for c in str(text))


def show_plan(found, items=False):
    for entry in found["targets"]:
        mark = "x" if entry["selected"] else " "
        size = "?" if entry["unknownSize"] and not entry["bytes"] else human(entry["bytes"])
        flags = " ".join(filter(None, [entry["tier"], "sudo" if entry["sudo"] else ""]))
        print(f"  [{mark}] {entry['id']:<20} {size:>10}  {clean_text(entry['label'])} ({flags})")
        if entry["busy"]:
            print(f"        left out while in use: {clean_text(', '.join(entry['busy']))}")
        if items:
            for item in entry["items"]:
                print(f"        {human(item['bytes']):>10}  {clean_text(item['label'])}")
    print(f"\n  Found {human(found['totalBytes'])} · preselected {human(found['selectedBytes'])}")
    if found["freeBytes"] < found["updateFloorBytes"]:
        print("  Less than 10 GiB free: omarchy update will refuse to run.")
    for error in found["errors"]:
        print(f"  Not scanned: {clean_text(error)}")


def show_result(record):
    for entry in record["targets"]:
        verb = "moved to Trash" if entry["trashed"] else "removed"
        print(f"  {entry['id']:<20} {verb}: {human(entry['bytes'])}")
        for line in entry["skipped"][:5]:
            print(f"      skipped: {clean_text(line)}")
        for line in entry["failed"][:5]:
            print(f"      failed: {clean_text(line)}")
    print(f"\n  Removed about {human(record['estimatedBytes'])}; free space changed by "
          f"{'-' if record['freedBytes'] < 0 else '+'}{human(abs(record['freedBytes']))}.")
    if record["trashedBytes"]:
        print(f"  {human(record['trashedBytes'])} in the Trash still takes space. "
              f"Undo with: dustpan undo {record['id']}")


def ids(value):
    return [v for v in value.split(",") if v]


def parser():
    top = argparse.ArgumentParser(prog="dustpan", description="Clean up Omarchy, carefully.")
    top.add_argument("--version", action="version", version=VERSION)
    sub = top.add_subparsers(dest="command", required=True)

    def add(name, help):
        command = sub.add_parser(name, help=help)
        command.add_argument("--json", action="store_true")
        return command

    scan = add("scan", "look for things to clean; removes nothing")
    scan.add_argument("--only", type=ids, default=[])
    scan.add_argument("--skip", type=ids, default=[])
    scan.add_argument("--items", action="store_true", help="list every item")
    for name, help in (("apply", "clean what a plan lists"), ("select", "store a choice in a plan")):
        command = add(name, help)
        command.add_argument("plan")
        command.add_argument("--only", type=ids, default=[])
        command.add_argument("--item", action="append", default=[], metavar="TARGET=KEY")
        if name == "apply":
            command.add_argument("--yes", action="store_true", help="do not ask")
            command.add_argument("--dry-run", action="store_true")
    clean = add("clean", "scan, show, confirm and clean the preselected targets")
    clean.add_argument("--only", type=ids, default=[])
    clean.add_argument("--yes", action="store_true")
    clean.add_argument("--dry-run", action="store_true")
    add("apps", "apps that can be uninstalled")
    add("uninstall-plan", "what uninstalling an app would do; changes nothing").add_argument("app")
    for name, help in (("uninstall-select", "choose leftovers in a plan"), ("uninstall", "uninstall from a plan")):
        command = add(name, help)
        command.add_argument("plan")
        command.add_argument("--leftover", action="append", default=[], metavar="PATH")
        if name == "uninstall":
            command.add_argument("--yes", action="store_true", help="do not ask (web apps and TUIs only)")
    add("memory", "RAM used by each app")
    command = add("quit", "close an app listed by memory")
    command.add_argument("app")
    command.add_argument("--force", action="store_true", help="kill it; unsaved work is lost")
    command.add_argument("--yes", action="store_true")
    command = add("maintain", "run a maintenance job; without one, list them")
    command.add_argument("task", nargs="?")
    command.add_argument("--yes", action="store_true")
    add("health", "orphans, stuck processes and the weekly scan")
    add("schedule", "weekly scan and notice after updates; never cleans").add_argument(
        "action", choices=["on", "off", "status"])
    add("notify", "scan and send a notification if there is much to clean")
    command = add("explore", "what takes up space in a folder; removes nothing")
    command.add_argument("path", nargs="?")
    command.add_argument("--refresh", action="store_true", help="measure again")
    add("status", "last scan")
    add("history", "past cleanups")
    add("undo", "restore what a cleanup moved to the Trash").add_argument("id")
    exclude = add("exclude", "paths, globs or target ids to leave alone")
    exclude.add_argument("action", choices=["list", "add", "remove"])
    exclude.add_argument("value", nargs="?")
    save = add("remember", "save the default selection")
    save.add_argument("--only", type=ids, default=[])
    save.add_argument("--reset", action="store_true")
    save.add_argument("--plan", help="keep the choices for targets that scan did not show")
    command = add("settings", "show or change how long things are kept")
    command.add_argument("key", nargs="?")
    command.add_argument("value", nargs="?")
    return top


def describe(found, chosen):
    lines = []
    for entry in found["targets"]:
        picked = [i for i in entry["items"] if i["key"] in chosen.get(entry["id"], ())]
        if picked:
            size = sum(max(i["bytes"], 0) for i in picked)
            how = "to Trash" if entry["tier"] == "personal" else "permanently"
            lines.append(f"  {clean_text(entry['label'])}: {len(picked)} item(s), {human(size)}, {how}")
    return "\n".join(lines)


def run_apply(ctx, found, chosen, args):
    if not chosen:
        raise plans.Error("nothing selected")
    if args.dry_run:
        if args.json:
            print(json.dumps({"ok": True, "dryRun": True, "chosen": {k: sorted(v) for k, v in chosen.items()}}))
        else:
            print(describe(found, chosen) + "\n  Dry run: nothing was touched.")
        return 0
    tty = sys.stdin.isatty()
    if not args.yes:
        if not tty:
            raise plans.Error("no terminal to confirm in: pass --yes")
        print(describe(found, chosen))
        if input("\n  Clean this? [y/N] ").strip().lower() not in ("y", "yes"):
            print("  Cancelled. Nothing was touched.")
            return 3
    if plans.needs_sudo(found, chosen):
        status, _ = ctx.run(["/usr/bin/sudo", "-v"], interactive=True) if tty else \
            ctx.run(["/usr/bin/sudo", "-n", "true"])
        if status != 0:
            raise plans.Error("these need sudo, run from a terminal: " + ", ".join(plans.needs_sudo(found, chosen)))
    quiet = args.json
    record = plans.apply(ctx, found["id"], chosen,
                         report=lambda label: None if quiet else print(f"==> {clean_text(label)}"))
    if args.json:
        print(json.dumps(record))
    else:
        show_result(record)
    return 4 if any(t["failed"] for t in record["targets"]) else 0


def show_uninstall(found, chosen=None):
    app = found["app"]
    print(f"  {clean_text(app['name'])} ({app['kind']})")
    if found["problem"]:
        print(f"  Cannot be uninstalled: {clean_text(found['problem'])}")
        return
    if found["removes"]:
        print("  pacman will remove: " + clean_text(", ".join(found["removes"])))
        print("  Their settings in /etc go too, without a copy.")
    for item in found["launcher"]:
        print(f"  to Trash: {clean_text(item['label'])}")
    for item in found["leftovers"]:
        mark = "" if chosen is None else "[x] " if item["path"] in chosen else "[ ] "
        print(f"  leftover: {mark}{clean_text(item['label'])}  {human(item['bytes'])}")
    if found["running"]:
        print("  It is running: close it first.")


def run_uninstall(ctx, args):
    found = uninstall.load(ctx, args.plan)
    if args.leftover:
        found = uninstall.select(ctx, args.plan, args.leftover)
    needs_terminal = found["app"]["kind"] in ("package", "flatpak")
    tty = sys.stdin.isatty()
    if needs_terminal and not tty:
        raise plans.Error("uninstalling this needs a terminal")
    if needs_terminal or not args.yes:
        if not tty:
            raise plans.Error("no terminal to confirm in: pass --yes")
        show_uninstall(found, found["chosen"])
        if input("\n  Uninstall? Chosen leftovers go to the Trash. [y/N] ").strip().lower() not in ("y", "yes"):
            print("  Cancelled. Nothing was touched.")
            # Tells a panel waiting on this terminal to stop.
            write_json(f"{ctx.state_dir}/last-result.json", {"id": args.plan, "cancelled": True})
            return 3
    record = uninstall.apply(ctx, args.plan)
    if args.json:
        print(json.dumps(record))
    else:
        show_result(record)
    return 4 if any(t["failed"] for t in record["targets"]) else 0


def confirm(args, question):
    if args.yes:
        return True
    if not sys.stdin.isatty():
        raise plans.Error("no terminal to confirm in: pass --yes")
    if input(f"\n  {question} [y/N] ").strip().lower() in ("y", "yes"):
        return True
    print("  Cancelled. Nothing was touched.")
    return False


def run_maintain(ctx, args):
    tasks = maintain.tasks(ctx)
    if not args.task:
        listed = [{"id": k, "label": v[0], "sudo": v[1]} for k, v in tasks.items()]
        if args.json:
            print(json.dumps(listed))
        for task in [] if args.json else listed:
            print(f"  {task['id']:<10} {task['label']}{' (sudo)' if task['sudo'] else ''}")
        return 0
    if args.task not in tasks:
        raise plans.Error(f"no such job: {args.task}")
    label, sudo, _ = tasks[args.task]
    if sudo and not sys.stdin.isatty():
        raise plans.Error("this needs sudo, run it from a terminal")
    if not confirm(args, f"{label}?"):
        return 3
    ok = maintain.run(ctx, args.task)
    if args.json:
        print(json.dumps({"ok": ok, "task": args.task, **({} if ok else {"error": "the job failed"})}))
    else:
        print("  Done." if ok else "  It failed.")
    return 0 if ok else 4


def main(argv=None, ctx=None):
    args = parser().parse_args(argv)
    try:
        ctx = ctx or Context()
        if args.command == "scan":
            progress = (lambda t: None) if args.json or not sys.stderr.isatty() else \
                (lambda t: print(f"\r\033[K  {t.label}…", end="", file=sys.stderr, flush=True))
            found = plans.scan(ctx, args.only, args.skip, progress=progress)
            if sys.stderr.isatty() and not args.json:
                print("\r\033[K", end="", file=sys.stderr)
            if args.json:
                print(json.dumps(found))
            else:
                show_plan(found, args.items)
                print(f"  Plan {found['id']}: dustpan apply {found['id']}")
        elif args.command == "select":
            chosen = plans.select(ctx, args.plan, args.only, args.item)
            print(json.dumps({"ok": True, "plan": args.plan, "targets": sorted(chosen)}))
        elif args.command == "apply":
            found = plans.load(ctx, args.plan)
            return run_apply(ctx, found, plans.choose(found, args.only, args.item), args)
        elif args.command == "clean":
            found = plans.scan(ctx, args.only)
            if not args.json:
                show_plan(found)
                print()
            chosen = plans.choose(found, [e["id"] for e in found["targets"] if e["id"] in args.only
                                          and e["items"] and not e["perItem"]] if args.only else [])
            return run_apply(ctx, found, chosen, args)
        elif args.command == "apps":
            found = uninstall.apps(ctx)
            if args.json:
                print(json.dumps(found))
            for app in [] if args.json else found:
                print(f"  {clean_text(app['id']):<40} {app['kind']:<8} {clean_text(app['name'])}")
        elif args.command == "uninstall-plan":
            found = uninstall.make_plan(ctx, args.app)
            if args.json:
                print(json.dumps(found))
            else:
                show_uninstall(found)
                print(f"  Plan {found['id']}: dustpan uninstall {found['id']} [--leftover PATH]")
        elif args.command == "uninstall-select":
            uninstall.select(ctx, args.plan, args.leftover)
            print(json.dumps({"ok": True, "plan": args.plan}))
        elif args.command == "uninstall":
            return run_uninstall(ctx, args)
        elif args.command == "memory":
            found = dict(memory.total(ctx), apps=memory.apps(ctx))
            if args.json:
                print(json.dumps(found))
            else:
                print(f"  {human(found['availableBytes'])} free of {human(found['totalBytes'])}")
                for app in found["apps"]:
                    print(f"  {human(app['bytes']):>10}  {clean_text(app['name'])}  [{clean_text(app['id'])}]")
        elif args.command == "quit":
            if args.force and not confirm(args, "Force close? Unsaved work is lost."):
                return 3
            done = memory.quit_app(ctx, args.app, args.force)
            print(json.dumps(dict(done, ok=True)) if args.json else f"  Asked {clean_text(done['app'])} to close.")
        elif args.command == "maintain":
            return run_maintain(ctx, args)
        elif args.command == "health":
            found = dict(maintain.health(ctx), stuck=memory.stuck(ctx), schedule=schedule.enabled(ctx))
            if args.json:
                print(json.dumps(found))
            else:
                print(f"  Orphan packages: {clean_text(', '.join(found['orphans'])) or 'none'}")
                print(f"  Weekly TRIM: {'on' if found['trimTimer'] else 'off'}")
                print(f"  Weekly scan: {'on' if found['schedule'] else 'off'}")
                for p in found["stuck"]:
                    print(f"  stuck: {p['pid']} {clean_text(p['name'])}: {p['why']}")
        elif args.command == "schedule":
            if args.action == "on":
                schedule.enable(ctx, CLI)
            elif args.action == "off":
                schedule.disable(ctx)
            on = schedule.enabled(ctx)
            print(json.dumps({"ok": True, "schedule": on}) if args.json else f"  Weekly scan: {'on' if on else 'off'}")
        elif args.command == "notify":
            sent = schedule.notify(ctx)
            if args.json:
                print(json.dumps({"ok": True, "notified": sent}))
        elif args.command == "settings":
            if args.key:
                if args.value is None:
                    raise plans.Error("give a value")
                ctx.set(args.key, args.value)
            found = {
                "numbers": [{"key": k, "value": ctx.config[k], "min": low, "max": high, "step": step}
                            for k, (low, high, step) in LIMITS.items()],
                "projectDirs": ctx.config["project_dirs"], "projectCandidates": ctx.project_candidates(),
                "exclude": ctx.config["exclude"] or [], "savedSelection": ctx.config["selection"] is not None,
            }
            if args.json:
                print(json.dumps(found))
            else:
                for number in found["numbers"]:
                    print(f"  {number['key']:<14} {number['value']}")
                print(f"  {'project_dirs':<14} {clean_text(','.join(found['projectDirs']))}")
        elif args.command == "explore":
            found = explore.explore(ctx, args.path, args.refresh)
            if args.json:
                print(json.dumps(found))
            else:
                print(f"  {clean_text(found['path'])}  {human(found['bytes'])}{' or more' if found['partial'] else ''}")
                for entry in found["entries"][:25]:
                    size = "-" if entry["bytes"] < 0 else human(entry["bytes"])
                    tail = "/" if entry["kind"] == "dir" else " (another volume)" if entry["kind"] == "volume" else ""
                    print(f"  {size:>10}  {clean_text(entry['name'])}{tail}")
        elif args.command == "status":
            found = plans.last_scan(ctx)
            if args.json:
                space = os.statvfs(ctx.home)
                print(json.dumps({"scan": found, "freeBytes": space.f_bavail * space.f_frsize,
                                  "totalBytes": space.f_blocks * space.f_frsize,
                                  "floorBytes": plans.UPDATE_FLOOR, "memory": memory.total(ctx)}))
            elif found:
                show_plan(found)
            else:
                print("No scan yet. Run: dustpan scan")
        elif args.command == "history":
            records = plans.recent(ctx)
            if args.json:
                print(json.dumps(records))
            for record in [] if args.json else records:
                print(f"  {record['at']}  {record['id']}  removed {human(record['estimatedBytes'])}, "
                      f"trashed {human(record['trashedBytes'])}")
        elif args.command == "undo":
            done = plans.undo(ctx, args.id)
            if args.json:
                print(json.dumps(done))
            else:
                for path in done["restored"]:
                    print(f"  restored {clean_text(path)}")
                for line in done["failed"]:
                    print(f"  not restored: {clean_text(line)}")
            return 4 if done["failed"] else 0
        elif args.command == "exclude":
            entries = list(ctx.config["exclude"] or [])
            if args.action != "list":
                if not args.value:
                    raise plans.Error("give a path, glob or target id")
                if args.action == "add" and args.value not in entries:
                    entries.append(args.value)
                elif args.action == "remove":
                    entries = [e for e in entries if e != args.value]
                ctx.config["exclude"] = entries
                ctx.save_config()
            print(json.dumps(entries) if args.json else "\n".join(entries))
        elif args.command == "remember":
            if args.plan and not args.reset:
                plans.remember(ctx, args.plan, args.only)
            else:
                ctx.config["selection"] = None if args.reset else args.only
                ctx.save_config()
            if args.json:
                print(json.dumps({"ok": True}))
    except (plans.Error, fsafe.Refused, ValueError, OSError) as error:
        if getattr(args, "json", False):
            print(json.dumps({"ok": False, "error": str(error)}))
        else:
            print(f"dustpan: {clean_text(error)}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n  Interrupted.", file=sys.stderr)
        return 130
    return 0
