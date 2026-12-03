# Changelog

All notable changes to Desktop Save States are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.1.6] - 2026-12-02

### Fixed
- **The session's message bus could run out of open files and end the session.**
  dbus-broker uses two open files for each connected program and keeps the 1024 that
  systemd gives user services; up to at least version 37 it then exits instead of
  refusing the connection (dbus-broker issue #435, CVE-2026-16730), and with it goes the
  whole Plasma session. This is what ended the session in the report that led to 1.1.5,
  whose explanation of it was wrong: the bus's log showed "Too many open files". The
  service now raises the running bus's limit to 16384, the value dbus-broker uses for
  the system bus, as soon as it starts. No restart or logout is needed. (1.1.5's
  message-bus watch stays: the message allowance it guards is a separate, real limit.)
- A frozen app with any files waiting for it in the bus now gets to read them (it took
  more than 16 before): each one holds one of the bus's open files.
- The service no longer waits 25 seconds at startup when the systemd user manager isn't
  on the session bus.

### Added
- `savestate doctor` shows the bus's connections and open files against its limit, and
  the programs holding the most connections.
- `tests/bus_watch.sh` also shows a bus with a low limit dying from 300 connections, and
  surviving them with the service running.

## [1.1.5] - 2026-12-02

### Fixed
- **Leaving apps paused for a long time could end your whole session.** A frozen app
  can't read its D-Bus messages, so they pile up in the session's message bus. With
  dbus-broker (Arch's and CachyOS's default), all of a user's programs share one
  allowance there, about 264 MiB with its usual settings; once messages for paused apps
  filled it, the bus disconnected programs that were still working, KWin included, and
  the desktop went black. While anything is frozen, the service now looks at the bus's
  queues every 15 seconds and lets a frozen app with messages piling up run for about a
  second to read them (longer while more keep coming, at most 10 seconds). A paused app
  that gets no messages, like most games, stays fully paused. On a bus that can't show
  its queues, every frozen app gets that second every 2 minutes.

### Added
- `savestate doctor` shows the message-bus watch, and the log a `drain` line when a
  frozen app is let read its messages.
- A test on a real dbus-broker (`tests/bus_watch.sh`, run in CI): with the watch off it
  reproduces the disconnects; with it on, a flood well past the allowance drops nobody.

## [1.1.4] - 2026-12-02

### Fixed
- **Extra Floorp windows after login.** Plasma's older session restore restarted every
  Floorp copy without its profile (Firefox-based browsers don't register it), so each copy
  came back as one more window of Desktop 1's Floorp, which desktop memory then moved onto
  the copies' desktops. Per-desktop Floorp now puts `floorp` on Plasma's Ignored
  applications (it still closes Floorp normally at logout) and reopens every desktop's
  Floorp itself, Desktop 1's included, once each: alongside Plasma's single launch of
  Floorp, or right away if Plasma isn't going to launch it. `floorp-undo` takes it off
  the list again.
- **A window showing only its app's name could be sent to the wrong desktop**, and a match
  on such a placeholder title ("Ablaze Floorp", an empty title) couldn't be corrected later.
  Such windows now wait for their real title, which puts them straight on the right
  desktop, without moving back and forth.
- Every Floorp reopened at login carries on with the windows and tabs it had at logout,
  Desktop 1's too: the launcher sets Floorp's own one-time "resume" flag, as Plasma's
  restart used to (Floorp only resumes by itself after a session-manager restart).
- Floorp profiles reopened by the service get the session's current environment, even if
  the service started before Plasma had finished setting it up.

### Added
- `savestate doctor` checks that Plasma leaves Floorp to Desktop Save States.
- `savestate start` and package updates keep the per-desktop Floorp setup current.
- Tests for the Plasma side of the Floorp setup (`tests/floorp_setup.sh`); the integration
  test reopens per-desktop Floorp both ways and checks placeholder titles on a real bus.

## [1.1.3] - 2026-12-01

### Fixed
- **Updating in the middle of a session could move windows you had just opened.** The
  first start after updating to 1.1.2 took the running session for a new login and put the
  old layout back. Windows are now only restored right after a real login: the service
  checks how long ago KWin started.
- **A restored Floorp copy could pull you to its desktop at login.** Restored copies now
  open in the background, without the launch's permission to take focus.
- **A restored Floorp copy could open a blank tab** instead of the pages it had open: copies
  only reopened their tabs after an unclean exit. They now always reopen their windows and
  tabs, through a line in each copy's `user.js` (a startup page you set there yourself wins).

### Changed
- Floorp copies that Plasma doesn't reopen itself come back 5 seconds after Plasma reopens
  the others, and at most 15 seconds after login (it was 30 seconds after the service
  started).
- Restoring lasts a minute and a half from login (it was three minutes from when the
  service started).

### Added
- Tests for the Floorp launcher (`tests/launcher.sh`), run in CI and by `make test`.
- The integration test reproduces an update in the middle of a session.

## [1.1.2] - 2026-12-01

### Fixed
- **Windows didn't go back to their desktops after logging out and back in** when the
  user's runtime folder (`/run/user/UID`) survived the logout, which is common on real
  desktops: the "already restored for this login" marker from the previous login was still
  there. Logins are now told apart by the KWin process itself, which also covers the
  service restarting within a login and the service staying alive across a logout.
- `savestate start` now really reloads the KWin script (it used to keep an already loaded,
  possibly older copy).

### Added
- `savestate doctor`: checks the package, the command on your PATH, leftovers of the old
  script install, the service, the KWin script and its version, desktop memory, what
  happened to the restore at this login, logout/shutdown detection and Plasma's
  "reopen apps" setting, then shows this boot's restore and logout log.
- The service logs every restore decision, how many windows it saved at logout, and warns
  when KWin is still running an old script that can't report window ids.
- The integration test now logs out and back in three different ways.

## [1.1.1] - 2026-12-01

### Changed
Faster and lighter, with no change in behaviour:
- About two thirds fewer file reads on every desktop switch: each process is looked up once
  per update, the never-freeze list is only re-read when it changes, and the check for
  desktop parts runs right before an app is frozen instead of on every update.
- No background polling: memory is moved to swap by a worker that sleeps until an app has
  been frozen long enough (it used to wake up every 10 seconds).
- `layout.json` is written within 5 seconds when windows open, close or move; title-only
  changes wait up to a minute (browsers retitle constantly).
- After login, restoring ends as soon as every remembered window is back, and the KWin
  script then stops asking about new windows.
- `savestate status` reads files directly instead of starting three helper programs per
  app (about 17 times faster with 40 apps open).
- The Floorp launcher finds the current desktop without starting Python.

### Fixed
- The service crashed whenever KDE started saving or ending the session (logout, restart,
  "Save session"): its logout listener let the D-Bus library answer a message it was only
  meant to observe, so the bus dropped the connection and the service exited. systemd
  restarted it, but without knowing the session was ending, so it could freeze apps again
  during logout. Found by the new integration test, which now runs on every push.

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

[Unreleased]: https://github.com/Grayson-Dyer/desktop-savestate/compare/v1.1.6...HEAD
[1.1.6]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.6
[1.1.5]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.5
[1.1.4]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.4
[1.1.3]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.3
[1.1.2]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.2
[1.1.1]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.1
[1.1.0]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.0
[1.0.1]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.0.1
[1.0.0]: https://github.com/Grayson-Dyer/desktop-savestate/commit/8b94cf0
