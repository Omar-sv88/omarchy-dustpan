# Design: Dustpan, a cleaner for Omarchy

Plugin id: `io.github.omar-sv88.dustpan`. Released in stages (see section 7); this document describes
the target, not only what is already built.

## 1. Goal

An Omarchy (4.6+) plugin that brings together cleanup, uninstall and disk analysis, reaches parity
with omasweep and Omarchy Cleaner, and puts deletion safety first.

Out of scope: antivirus, RAM "optimizers" (including `drop_caches`) and a duplicate finder.

## 2. Lessons from existing code

omasweep (87d5cd1, v0.3.0):
- Deletes through file descriptors, detects mounts and running apps, uses each tool's own cleanup
  command, has about 76 targets, a whitelist, dry run, log and broad tests.
- Re-checks the whole condition before deleting (process in use, recent changes, git).

Omarchy Cleaner (1993016, v0.2.1):
- A CLI with `--json` that feeds the panel; a root helper with fixed verbs.
- The root helper lives in a folder the user can write to and runs through `pkexec`.
- Deletes with `rm -rf --one-file-system` behind path guards; does not check whether the app is open.
- The Trash is part of the default cleanup. "Freed" space comes from the scan.
- One IPC action (`cleanDefaults`) cleans without asking.

## 3. Architecture

```
manifest.json          bar-widget
BarWidget.qml          only paints; calls the CLI and reads JSON
bin/dustpan            CLI (Python, standard library only)
dustpan/               scan, plan, guarded deletion, targets, history
i18n/                  English and Spanish
tests/                 fake HOME, no root
```

- **Python rather than Bash:** native descriptor-based deletion and JSON, easier tests. The cost is
  that omasweep's rules are ported rather than copied.
- **Plan and apply:** `scan` stores a plan. `apply <id>` **runs the whole rule again** and only acts on
  what appears in both the plan and the new scan, with the same device and inode. The plan expires and
  is used once.
- A cleanup that runs in a terminal reports back to the panel through an atomically written file.

### Panel
A home screen with one primary button, and one screen per task with a way back. Opening it reads the
stored scan and never starts one; a result older than the plan's life asks to check again. Secondary
actions (excluding, forcing an app closed) show only once a row is opened.

## 4. Safety

| Tier | Examples | What happens | Preselected |
|---|---|---|---|
| Regenerated | known caches, Docker build cache | deleted after confirming | yes, if the app is closed |
| Optional | models, shader caches, project builds | deleted after confirming | no |
| Personal | installers, large files, app leftovers | moved to the Trash | no |
| Unclassified | unrecognised folders in `~/.cache` | deleted after confirming | no |
| Final | emptying the Trash, images, containers | irreversible, with a warning | no |
| System | pacman, journal, coredumps | irreversible, shown first | pacman and journal |

- What goes to the Trash **frees no space** until the Trash is emptied; the interface says so.
- Never follow links, cross mounts or touch `.ssh`, `.gnupg`, keyrings or exclusions, nor move a
  **folder that contains** one of those.
- Synced folders are detected from each client's settings, not only by name.
- Trash names are reused once it is emptied: undo checks the recorded original path first.
- Deletion and Trash take the `[device, inode]` that was approved. A folder is checked through the
  descriptor it is emptied from; a file or emptied folder is first renamed to a private name, checked
  and then removed; a move to the Trash is checked again after it. Renames never replace anything.
- The Trash uses `rename` on descriptors, not `gio trash` with a path. Another filesystem is refused
  rather than copied.
- One `apply` at a time, and none during `omarchy update` or pacman.
- IPC has no destructive actions.
- No network, no telemetry.

### Root
- No script of ours runs as root; only `/usr/bin/sudo` with system binaries.
- Remaining limit: the code that builds the command sits in a folder the user can write to. This
  reduces the risk, it does not remove it.
- Omarchy's floating launcher runs its text with `bash -c`: the terminal receives only a validated plan
  id. Package names are checked against `pacman -Qq`.
- Dustpan always asks on its own, even with passwordless sudo. `sudo -k` when done.

### Docker
- Build cache: regenerated. Images: opt-in, flagging those with no remote origin. Stopped containers:
  one by one. Volumes: never.
- Without the `docker` group, measuring needs sudo: offered with unknown size.

## 5. Features

| Feature | omasweep | Cleaner | Version |
|---|---|---|---|
| App, browser and developer caches | yes | partial | 0.1 |
| Browser AI models, shaders, Steam, Wine, Lutris, Spotify, Telegram, Kdenlive, JetBrains, cloud | yes | partial | 0.1 |
| Running apps and pausing the browser warm-up | yes | no | 0.1 |
| Each tool's own cleanup command | yes | partial | 0.1 |
| Old versions (mise, AI CLIs), obsolete extensions | yes | no | 0.1 |
| Docker and Podman | yes | Docker | 0.1 |
| AI models and test browsers (opt-in) | yes | yes | 0.1 |
| Stale project builds | yes | no | 0.1 |
| pacman (and partial downloads), journal, coredumps, AUR | yes | yes | 0.1 |
| Flatpak (experimental) | yes | no | 0.1 |
| Old installers and unfinished downloads | yes | no | 0.1 |
| Emptying the Trash, external drives included | yes | yes | 0.1 |
| Unclassified cache folders | no | yes | 0.1 |
| Broken launchers, large files | no | yes | 0.1 |
| Exclusions, only/skip targets, saved selection | yes | yes | 0.1 |
| Configurable retention (versions, days, project folders) | yes | partial | 0.1 |
| Warning under 10 GiB free | yes | no | 0.1 |
| Dry run, log, history, CLI with JSON, IPC | yes | yes | 0.1 |
| Graphical panel, English and Spanish | summary | yes | 0.1 |
| **Undo** (through the Trash) | no | partial | 0.1 |
| **Uninstaller with leftovers** | no | no | 0.2 |
| RAM per app, quit, force quit, stuck processes | no | yes | 0.3 |
| Maintenance (fonts, launcher database, DNS, TRIM, locate) | no | yes | 0.3 |
| Scheduled scan and notice after `omarchy update` | hook | timer | 0.3 |
| Orphans and snapshots (informative; Omarchy cleans them) | no | yes | 0.3 |
| **Disk explorer** | no | no | 1.0 |

### Criteria
- Journal: by age (4 weeks). Coredumps: not preselected, they help diagnose crashes.
- Orphans and snapshots: `omarchy update` already cleans them; only shown.
- Freed space: the estimate and the real change on disk are reported separately.

### Uninstaller (0.2)
- Tells apps apart the way `omarchy-remove-launcher-entry` does. It does not call Omarchy's removal
  scripts: they delete with `rm`, skip pacman's confirmation or remove user data.
- A web app or terminal app is uninstalled by moving its `.desktop` and icon to the Trash.
- Leftovers are found beforehand, by exact match, discarding any another app uses. They are moved only
  if the uninstall succeeded.
- Nothing preselected. Only cache and state; data and profiles are not offered.
- `pacman -Rns` without `--noconfirm`. `-n` removes `/etc` configuration without a copy: say so.

### Memory, maintenance and scheduling (0.3)
- An app is a user `app-*.scope`. Closing goes through the window manager so the app can ask to save;
  without windows it gets `SIGTERM`. Forcing signals through a pidfd after rechecking the scope.
- Maintenance is a fixed table of commands; nothing from outside reaches them.
- The weekly scan is opt-in, only notifies, and never overwrites or removes a file it did not write.

### Disk explorer (1.0)
- Read-only first; moving to the Trash later. Sizes are approximate under compression.
- One walk, never across links or volumes; large folder totals are kept for ten minutes.

### Snapshots
On a default Omarchy install `/home`, `/var/log` and the pacman cache are separate subvolumes and only
`/` is snapshotted, so a note on the actions that touch `/` is enough.

## 6. Verification

- Fake HOME: links, a folder swapped between scan and removal, a project touched again, a tampered or
  expired plan, the parent of a protected path, mounts, exclusions, an open app, names with `;`, `$()`
  or newlines, two `apply` at once, a busy pacman, a Trash on another filesystem.
- Every protection is checked by breaking it: a test must fail without it.
- CI in an Arch container. The panel is tried on a real Omarchy.

## 7. Stages

- **0.1:** engine, cleanup, Trash and panel.
- **0.2:** uninstaller.
- **0.3:** RAM, maintenance and scheduling. Parity is reached here.
- **0.4:** exclusions, saved selection, history, preview and settings in the panel.
- **1.0:** disk explorer.

## 8. License

MIT. What is ported from omasweep and Omarchy Cleaner keeps its copyright notice (see `NOTICE`).
