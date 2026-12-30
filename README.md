<p align="center">
  <img src="assets/banner.png" alt="Dustpan: clean up Omarchy, carefully" width="760">
</p>

<p align="center">
  <a href="https://github.com/Omar-sv88/omarchy-dustpan/actions/workflows/test.yml"><img
    src="https://github.com/Omar-sv88/omarchy-dustpan/actions/workflows/test.yml/badge.svg" alt="Tests"></a>
</p>

A bar plugin for [Omarchy](https://omarchy.org) 4.6+ that frees disk space, uninstalls apps and shows
what is using your machine. It reviews before it removes, and it never does anything you did not ask.

<p align="center">
  <img src="assets/screenshot-home.png" alt="Home screen: free space, what is ready to clean and the sections" width="380" valign="top">
  <img src="assets/screenshot-pick.png" alt="See and choose: categories grouped by what happens to them" width="380" valign="top">
</p>

## What it does

| | |
|---|---|
| **Clean** | App, browser and developer caches, old tool versions, stale project builds, installers, containers, pacman and journal |
| **Uninstall** | pacman and AUR packages, web apps and terminal apps, with their leftover cache and state |
| **Disk** | What takes up space, folder by folder |
| **Memory** | RAM per app, close or force close, stuck processes |
| **Maintenance** | Font and launcher caches, DNS, TRIM, file search database, snapshots |
| **Weekly scan** | Optional: looks and notifies, never cleans |

## Install

```bash
omarchy plugin add https://github.com/Omar-sv88/omarchy-dustpan.git --enable
```

To remove it, turn the weekly scan off first if you turned it on, then:

```bash
omarchy plugin remove io.github.omar-sv88.dustpan
```

## Requirements

Omarchy 4.6 or later and Python 3 (`/usr/bin/python3`). No Python packages are needed.

Everything else is optional: a section only shows up, or only works, when its tool is installed.
`paccache` (pacman-contrib), Docker, Podman, Flatpak, Snapper, mise and the developer tools whose
caches are cleaned (pnpm, uv, Go). Some system cleanups and maintenance jobs ask for `sudo` in a
terminal.

## Safe by design

- **Nothing runs on its own.** Opening the panel shows the last result and its age. A check removes
  nothing; it saves a plan that expires after an hour and can be used once.
- **Checked twice.** Cleaning looks again and only touches what both looks found.
- **Undo where it matters.** Personal files (installers, large files, broken launchers, leftovers) go
  to the Trash. Caches are deleted. System items and containers cannot be undone, and are labelled so.
- **Hands off.** Running apps and open files are left out. Symlinks are not followed and mounts are not
  crossed. `.ssh`, `.gnupg`, keyrings, synced folders and your exclusions are never touched.
- **No root of its own.** `sudo` only receives system binaries, in a terminal. The code that builds
  that command lives in your plugin folder, which your user can write to.
- **Private.** No network, no telemetry.

## The panel

The home screen has the free space, what is ready to clean, one button and the way into each section.
The button says *Check* when there is no result or it is over an hour old. **Esc** or the arrow goes
back.

### Clean

*See and choose* groups categories by what happens to them: it comes back on its own, review it first,
or it cannot be undone. Confirming always lists what is about to happen.

- The crossed eye next to an item or category means *never touch this*.
- *Remember this selection* ticks the same categories next time. Only fully ticked ones are saved.

**Settings** (the gear) has the exclusions, the history with undo, how long things are kept, which
folders hold your projects and the weekly scan.

### Uninstall

A search box, filters by type and a list grouped by type. Flatpak is experimental.

- Packages are removed by `pacman -Rns` in a terminal, where pacman asks for itself. Dustpan refuses
  if another package needs it, or if a core part of the desktop would go too. Removing a package
  cannot be undone, and its `/etc` settings go without a copy.
- Leftovers are only cache, state and logs in folders named exactly after the app. Configuration and
  data, where profiles and saves live, are never offered. Nothing is preselected.
- A web app or terminal app is its launcher and icon: they move to the Trash and can be restored.
- Command line tools without a launcher are not listed.

### Disk

Biggest first, one folder at a time. It only looks, apart from opening a folder in the file manager.
Other volumes are measured when you go into them, `≥` marks a folder with parts that cannot be read,
and a file shared by several folders is counted once.

### Memory and maintenance

- RAM is PSS, grouped as systemd starts each app. *Close* asks its windows to close; *Force close*
  kills it and unsaved work is lost. Session services and Omarchy's helpers are not offered.
- Maintenance is a fixed list of jobs. Those needing sudo run in a terminal.
- The weekly scan adds a systemd user timer and a `post-update` hook. It notifies when 1 GiB or more
  can be cleaned or disk space is low.

## Command line

```bash
cd ~/.config/omarchy/plugins/io.github.omar-sv88.dustpan
bin/dustpan scan --items          # look, remove nothing
bin/dustpan clean --dry-run       # what the preselected cleanup would do
bin/dustpan clean                 # asks before removing
bin/dustpan apply PLAN --item large-files=/path/to/file
bin/dustpan apps                  # apps that can be uninstalled
bin/dustpan uninstall-plan ID     # what it would do; changes nothing
bin/dustpan uninstall PLAN --leftover PATH
bin/dustpan memory                # RAM per app
bin/dustpan quit ID [--force]
bin/dustpan maintain [JOB]
bin/dustpan health
bin/dustpan schedule on|off|status
bin/dustpan settings [KEY VALUE]
bin/dustpan explore [PATH]
bin/dustpan history
bin/dustpan undo ID               # restore what a cleanup moved to the Trash
bin/dustpan exclude add '~/Projects/keep-this'
```

Settings live in `~/.config/dustpan/config.json`: `exclude`, `pacman_keep`, `journal_weeks`,
`stale_days`, `large_mb`, `project_dirs`.

## Limits

- It is new and has had little real-world use.
- Sizes are approximate on Btrfs (compression, shared extents, snapshots).
- Item notes produced by the engine are in English in every language.
- Flatpak support has not been run against a real Flatpak install.

## Tests

```bash
python -B -m unittest discover -s tests
```

The design and its reasons are in [DESIGN.md](DESIGN.md).

## Thanks

Dustpan stands on two projects that got there first. Both are worth a look.

- [**omasweep**](https://github.com/e2goon/omasweep) by e2goon: many of the cleanup rules, and the
  care about how to delete: through file descriptors, watching for mounts and running apps, and using
  each tool's own cleanup command.
- [**Omarchy Cleaner**](https://github.com/momostifler96/omarchy-cleaner) by momoledev: the idea of a
  panel fed by a command line with JSON, and features such as memory, maintenance and large files.

## License

MIT. What is ported from those two projects keeps its copyright notice: see [NOTICE](NOTICE).
