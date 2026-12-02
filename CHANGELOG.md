# Changelog

All notable changes to Desktop Save States are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.1.0] - 2026-12-01

### Added
- **Desktop memory:** remembers which desktop every window is on. After you log in, the
  windows Plasma reopens are moved back to their desktops (Plasma on Wayland puts them
  all on one), matched by app and title and corrected once each window shows its real
  title. Per-desktop Floorp copies that were open are reopened on their own desktops.
- `savestate layout` shows which desktop each window will go back to after a restart.
- `SAVESTATE_RESTORE_LAYOUT` setting to turn desktop memory off.

### Fixed
- Everything is unfrozen as soon as KDE starts saving or closing the session, or the
  machine starts shutting down, so frozen apps can save their state and close normally
  instead of being killed at the end of logout.

## [1.0.1] - 2026-12-01

### Added
- **How freezing works** guide (`docs/how-it-works.md`): what happens to RAM, VRAM, swap,
  disk and network connections while an app is frozen, plus GPU/AI workloads, long jobs,
  sleep and hibernation.
- New man page sections: *HOW FREEZING WORKS*, *GPU WORK AND LONG JOBS*, and
  *SLEEP, HIBERNATE AND REBOOTS*.
- FAQ (`docs/faq.md`).
- Project logo and diagram.
- Continuous integration: tests, ShellCheck, man page lint and an Arch package build on
  every push.
- Automatic GitHub releases with a prebuilt package and checksums when a version is tagged.
- Issue and pull request templates, contributing and security guides.

### Changed
- The guide, FAQ and changelog are installed to `/usr/share/doc/desktop-savestate/`.

## [1.0.0] - 2026-12-01

### Added
- Freeze apps on virtual desktops you aren't using and resume them exactly where they were,
  using the cgroup v2 freezer.
- KWin script that reports windows, desktops and window types; Meta+K toggles "keep this
  app running".
- Background service (systemd user service, D-Bus `local.savestate`) with a 2-second freeze
  delay, memory moved to compressed swap after 2 minutes, wake-on-relaunch for single-copy
  apps, and protection for desktop components.
- `savestate` command: `status`, `why`, `pause`, `resume`, `thaw-all`, `exclude`,
  `settings`, `log`, `start`, `floorp-setup`, `floorp-undo`, `migrate`, `version`.
- One Floorp profile per desktop, with a launcher that keeps working after uninstall.
- Man page `savestate(1)`, fish and bash completions.
- Arch package that starts at every login and unfreezes everything on update or removal.

[Unreleased]: https://github.com/Grayson-Dyer/desktop-savestate/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.0
[1.0.1]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.0.1
[1.0.0]: https://github.com/Grayson-Dyer/desktop-savestate/commit/8b94cf0
