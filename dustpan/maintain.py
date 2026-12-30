"""Maintenance jobs with fixed commands, and things worth knowing."""

from .system import SUDO


def tasks(ctx):
    """id -> (label, needs sudo, commands). Nothing here takes outside input."""
    applications = f"{ctx.data}/applications"
    found = {
        "fonts": ("Rebuild the font cache", False, [["fc-cache", "-f"]]),
        "launchers": ("Rebuild the launcher database", False, [["update-desktop-database", applications]]),
        "dns": ("Flush the DNS cache", True, [["/usr/bin/resolvectl", "flush-caches"]]),
        "trim": ("Trim SSDs", True, [["/usr/bin/fstrim", "--all", "--verbose"]]),
        "locate": ("Update the file search database", True, [["/usr/bin/updatedb"]]),
        "snapshots": ("List system snapshots", True, [["/usr/bin/snapper", "-c", "root", "list"]]),
    }
    return {key: task for key, task in found.items()
            if ctx.which(task[2][0][0].rsplit("/", 1)[-1])}


def run(ctx, task):
    """True when every command succeeded."""
    _, sudo, commands = tasks(ctx)[task]
    ok = True
    try:
        for argv in commands:
            status, _ = ctx.run([SUDO, *argv] if sudo else argv, interactive=True)
            ok = ok and status == 0
    finally:
        if sudo:
            ctx.run([SUDO, "-k"])
    return ok


def health(ctx):
    orphans = ctx.run(["/usr/bin/pacman", "-Qtdq"], timeout=30)[1].split()
    trim = ctx.run(["systemctl", "is-enabled", "fstrim.timer"], timeout=10)[1].strip()
    return {"orphans": orphans, "trimTimer": trim == "enabled"}
