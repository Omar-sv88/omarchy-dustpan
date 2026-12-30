# Dustpan

Clean caches, old versions and leftovers on Omarchy 4.6+, carefully.

**Status: 0.1, early.** Cleanup, Trash and the bar panel; the panel has had little real-world use. The uninstaller (0.2), memory and
maintenance (0.3) and the disk explorer (1.0) are not built yet; see [DESIGN.md](DESIGN.md).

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
