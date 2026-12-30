"""The opt-in weekly scan. It only looks and notifies; it never cleans."""

import os

from . import plan as plans

MARK = "# Written by Dustpan; `dustpan schedule off` removes it."
NOTIFY_BYTES = 1024 ** 3


def paths(ctx):
    units = f"{ctx.config_home}/systemd/user"
    return {"service": f"{units}/dustpan-scan.service", "timer": f"{units}/dustpan-scan.timer",
            "hook": f"{ctx.config_home}/omarchy/hooks/post-update.d/dustpan"}


def contents(cli):
    if any(c in cli for c in '"\\\n$'):
        raise plans.Error("the plugin path has characters a unit file cannot hold")
    unit = cli.replace("%", "%%")
    return {
        "service": f'{MARK}\n[Unit]\nDescription=Dustpan scan\nConditionPathExists={unit}\n\n'
                   f'[Service]\nType=oneshot\nExecStart="{unit}" notify\nNice=19\n'
                   f'IOSchedulingClass=idle\n',
        "timer": f"{MARK}\n[Unit]\nDescription=Weekly Dustpan scan\n\n[Timer]\nOnCalendar=weekly\n"
                 f"Persistent=true\nRandomizedDelaySec=1h\n\n[Install]\nWantedBy=timers.target\n",
        # After omarchy update: started apart, so the update never waits for it.
        "hook": f"#!/bin/bash\n{MARK}\nsystemctl --user start --no-block dustpan-scan.service || true\n",
    }


def ours(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return MARK in handle.read()
    except OSError:
        return False


def enabled(ctx):
    return all(ours(p) for p in paths(ctx).values())


def enable(ctx, cli):
    files = paths(ctx)
    for path in files.values():
        if os.path.lexists(path) and (os.path.islink(path) or not ours(path)):
            raise plans.Error(f"not overwriting a file Dustpan did not write: {path}")
    for key, text in contents(cli).items():
        os.makedirs(os.path.dirname(files[key]), exist_ok=True)
        with open(files[key], "w", encoding="utf-8") as handle:
            handle.write(text)
    ctx.run(["systemctl", "--user", "daemon-reload"])
    if ctx.run(["systemctl", "--user", "enable", "--now", "dustpan-scan.timer"])[0] != 0:
        disable(ctx)
        raise plans.Error("systemd did not accept the timer")


def disable(ctx):
    ctx.run(["systemctl", "--user", "disable", "--now", "dustpan-scan.timer"])
    for path in paths(ctx).values():
        if ours(path) and not os.path.islink(path):
            os.unlink(path)
    ctx.run(["systemctl", "--user", "daemon-reload"])


def notify(ctx):
    """Scan and say something only when it is worth it."""
    found = plans.scan(ctx)
    low = found["freeBytes"] < found["updateFloorBytes"]
    if not low and found["selectedBytes"] < NOTIFY_BYTES:
        return False
    size = f"{found['selectedBytes'] / 1024 ** 3:.1f} GiB"
    spanish = ctx.env.get("LANG", "").startswith("es")
    text = (f"{size} se pueden limpiar." if spanish else f"{size} can be cleaned.")
    if low:
        text += " Queda poco espacio en disco." if spanish else " Disk space is low."
    ctx.run(["omarchy-notification-send", "Dustpan", text])
    return True
