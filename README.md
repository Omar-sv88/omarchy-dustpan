# Dustpan

Clean caches, old versions and leftovers on Omarchy 4.6+, carefully.

**Status: 1.0.** Cleanup, Trash, uninstaller, memory, maintenance, disk explorer and the bar panel.
It has had little real-world use so far.

## How it behaves

- A scan removes nothing. It saves a plan that expires after an hour and can be used once.
- Cleaning scans again and only touches what both scans found.
- Personal files (installers, large files, broken launchers) go to the Trash and can be restored.
  Caches are deleted. System items and containers cannot be undone.
- Apps that are running, and anything a process has open, are left out.
- Symlinks are not followed and mounts are not crossed. `.ssh`, `.gnupg`, keyrings, synced folders
  and your exclusions are never touched.
- Nothing of Dustpan runs as root: `sudo` only receives system binaries, in a terminal.
  The code that builds that command lives in your plugin folder, which your user can write to.
- No network, no telemetry.

## Uninstalling apps

The **Uninstall** tab lists apps with a launcher: pacman and AUR packages, Omarchy web apps and
terminal apps, and Flatpak (experimental).

- Packages are removed by `pacman -Rns` in a terminal, where pacman asks for itself. Dustpan refuses
  if another package needs it, or if a core part of the desktop would go too. Removing a package
  cannot be undone, and its `/etc` settings go without a copy.
- Leftovers are only cache, state and logs in folders named exactly after the app. Configuration and
  data, where profiles and saves live, are never offered. Nothing is preselected.
- A web app or terminal app is its launcher and icon: they move to the Trash and can be restored.
- Command line tools without a launcher are not listed.

## Memory and care

- **Memory** shows RAM per app (PSS), grouped as systemd starts them, and lists stuck processes.
  *Close* asks the app's windows to close; *Force close* kills it and unsaved work is lost. Session
  services, Omarchy's helpers and the app running the command are not offered.
- **Care** runs a fixed list of jobs: font cache, launcher database, DNS, TRIM, file search database
  and a list of snapshots. Those needing sudo run in a terminal. It also shows orphan packages and
  whether weekly TRIM is on.
- **Weekly scan** is off until you turn it on. It adds a systemd user timer and a `post-update` hook,
  notifies when 1 GiB or more can be cleaned or disk space is low, and never cleans. Turn it off
  before removing the plugin, or those files stay (they do nothing without it).

## In the panel

- Confirming a cleanup first lists what each category will delete or move to the Trash.
- The crossed eye next to an item or category means *never touch this*; **Settings** lists and removes
  those exclusions.
- *Remember this selection* ticks the same categories next time. Only fully ticked ones are saved.
- **Settings** also has the history with undo, how long things are kept and which folders hold your
  projects.

## Disk explorer

The **Disk** tab shows what takes up space, one folder at a time, biggest first. It only looks:
nothing is removed or opened from it, except opening a folder in the file manager. Links are not
followed, other volumes are measured only when you go into them, and `≥` marks a folder with parts
that cannot be read. Sizes are approximate with compression or snapshots, and a file shared by several
folders is counted once.

## Install

```bash
omarchy plugin add https://github.com/Omar-sv88/omarchy-dustpan.git --enable
```

To remove it: `omarchy plugin remove io.github.omar-sv88.dustpan`.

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

- Sizes are approximate on Btrfs (compression, shared extents, snapshots).
- Item notes produced by the engine are in English in every language.
- Flatpak support has not been run against a real Flatpak install.

## Tests

```bash
python -B -m unittest discover -s tests
```

MIT. Rules ported from omasweep and Omarchy Cleaner: see [NOTICE](NOTICE).
