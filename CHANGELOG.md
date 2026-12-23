# Changelog

All notable changes to Desktop Save States are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project
uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.6.0] - 2026-12-22

### Added
- Apps on several desktops:
  - <kbd>Meta</kbd>+<kbd>Shift</kbd>+<kbd>K</kbd> puts the app you're in (Vesktop, Claude, a
    music player) on every desktop, now and whenever it opens. Again: only on this one.
  - Rules for it (`savestate rules`): `all-desktops`, `desktops=1,3`, and `freeze-minimized`,
    which freezes an app while all its windows are minimized. An app that's on every
    desktop never freezes otherwise.
  - The panel widget lists the apps on several desktops, with a button to undo it, and has
    an "Every desktop" button for the others.
  - After login, a window goes back to all the desktops it was on, not just the first.
  - Password prompts (admin rights, KDE's wallet, SSH and GPG keys) show on every desktop:
    what waits for one looks stuck (`SAVESTATE_PROMPTS_EVERYWHERE=0` turns it off).
  - Screens that each show their own desktop (a KWin setting): an app in sight on the other
    screen no longer freezes.
- Sleep and hibernation: right before the computer sleeps, where your windows are is saved,
  and Plasma notes which apps are open, as it does at logout. If the computer never wakes
  up to that session, the next login brings it back instead of the one from your last
  logout. After a crash too: if apps are missing half a minute after such a login, a
  notification offers to open them on their desktops, and so does `savestate reopen`.
- `savestate doctor` says whether this computer can wake up from hibernation: it knows the
  usual reason with NVIDIA cards (the boot image loads the driver too early, CachyOS's
  default) and what to do about it.
- A frozen app wakes for a few seconds when something's asked of it: a click on its tray
  icon, a file or link another program hands it, closing it from the task manager.
- Copy and paste: an app you copied something in keeps running for 5 minutes, or until you
  copy something else, so you can paste it on another desktop. Pasting from a frozen app
  made the other app wait. `SAVESTATE_PASTE_FOR` changes how long; 0 freezes it anyway.

### Changed
- Lighter: the service takes about 20 MB instead of 25 (half of it libraries shared with
  other programs) and starts in two thirds of the time. The KWin script takes half as long
  for a report: at a desktop switch it reads one property per window instead of nine.
- Moving frozen apps to swap runs in a systemd group of its own that gets only CPU time
  nothing else wants. With every CPU busy, it could take up to a quarter from a game.
- Apps opened by a login get 20 seconds to open all their windows before they freeze.
- An app that's slow to show its first window after login is still put back up to ten
  minutes later. Restoring ends as soon as no title could change anything any more.
- After an update or `savestate start`, freezing goes on at once, not at the next desktop
  switch, and apps kept running with Meta+K stay so.

### Fixed
- Electron apps (Discord, Vesktop, VS Code, Claude, Bitwarden, Obsidian...) hardly froze:
  when they start, they move their main process to a group of its own, and only that was
  frozen and moved to swap. Their pages, video and network went on running. The whole app
  freezes now, with whatever runs inside it (a server in VS Code's terminal, a download):
  <kbd>Meta</kbd>+<kbd>K</kbd> keeps one running. The never-freeze list, rules and
  `savestate why` know it by its name, not as `org.chromium.chromium`.
- A frozen app that uses PipeWire itself (Minecraft, mpv, some games) held up the sound of
  everything else, heard as robotic or cut-off voices; one that was listening to your
  microphone (a game with voice chat) silenced it in your calls. It's taken off both
  before it freezes and put back when it resumes, on the devices you use by then.
- Apps with a dash in their name (`visual-studio-code`) weren't found by the never-freeze
  list, rules and their icons. `obs` on that list also meant Obsidian, so it never froze.
- A logout that was called off could leave windows you closed later in the saved layout.
- An app that had read its messages, and got part of its memory back from swap for that,
  was left out when RAM ran low again.
- `rules.txt` and `settings.conf` may be links (dotfiles); an `$EDITOR` with arguments works.
- `savestate floorp-undo` stopped halfway if one of your own menu entries wasn't UTF-8.

## [1.5.3] - 2026-12-20

### Changed
- A window pinned to all desktops (a chat app, say) is on your private desktops too, so
  it's now kept out of screenshots and recordings while you're on one, and shown again on
  a desktop that isn't private. Before, it always showed.

### Fixed
- After login, a window that opens on all desktops (from a KWin window rule, or because
  the app asked for it) stays there. Putting windows back on their desktops moved it to
  the one it had last time.

### Documentation
- How to keep an app like Vesktop or Claude on every desktop for good: a KWin window rule
  ("Virtual Desktop: Apply Initially, All Desktops").

## [1.5.2] - 2026-12-18

### Fixed
- A session ended when its message bus ran out of the 16384 open files Desktop Save
  States gave it: dbus-broker (up to at least version 37) exits then, and takes the
  desktop with it (CVE-2026-16730). The bus now gets all the room the system allows
  (524288, or less if your limits are lower), which costs nothing until it's used.
- The service now counts the files the bus holds open once a minute, frozen apps or not
  (reading /proc, no D-Bus call). From 1000 on it finds out who's behind them
  (connections, files waiting to be read, or the bus itself) and says so in the log
  (`message bus: holds …`), the panel widget and `savestate doctor`, and past 8192 it
  sends a notification, at most once an hour.
- Plasma's "launch apps that were open" setting is read the way Plasma reads it, with
  the defaults in `XDG_CONFIG_DIRS` (CachyOS starts with an empty session there).
  `savestate doctor` said Plasma reopens apps when it didn't, and the service reopened
  each desktop's Floorp although Plasma reopened nothing else.

### Added
- `savestate doctor` notes when KWin brings windows that ask for attention to the
  desktop you're on: they then pile up on several desktops and don't freeze there.

## [1.5.1] - 2026-12-11

### Fixed
- With per-desktop Floorp, links clicked in other apps (Vesktop, Steam...) could all open
  in Desktop 1's Floorp, whatever desktop you were on. Making Floorp the default browser
  from Floorp itself (its "Make default" button or startup question) makes a menu entry of
  its own that starts Floorp without the launcher, so links got Floorp's default profile.
  Floorp now knows the launcher started it: it counts as the default browser through
  Desktop Save States' menu entry, stops asking to be made the default, and its "Make
  default" button picks that entry. `savestate floorp-setup`, `savestate start` and
  updates point links that go to Floorp without the launcher back through it, and tidy up
  KDE's browser setting if it still names the old install's `savestate-floorp.desktop`.
  Links set to open in another browser are left alone.

### Added
- `savestate doctor` has a "Links" line: whether links from other apps open in the
  Floorp of the desktop you're on.

## [1.5.0] - 2026-12-11

### Added
- Private desktops: `savestate private on` keeps the desktop you're on (or one by number
  or name) out of screenshots and screen recordings. Anything captured through KWin leaves
  its windows out, with their menus and dialogs: Spectacle, and the screen sharing of OBS,
  Discord, browsers and video calls. It's KWin's own "Hide from Screenshots and Screen
  Recordings", set for every window as it arrives on the desktop and taken off when it
  leaves; a window you show or hide yourself from its menu keeps your choice.
  <kbd>Meta</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd> (or `savestate private show` / `hide`)
  lets recordings see them for a while and hides them again, with a message on screen;
  every login starts with them hidden. The panel widget lists them, warns while they show
  and has buttons for both. `savestate private` says which desktops are private,
  `savestate private off` makes one normal. Nothing runs for it while no desktop is
  private.

### Changed
- While a game (any fullscreen window) is on screen, frozen apps move to swap at the same
  line as otherwise, a quarter of RAM free, not half. Moving gigabytes into compressed
  swap in the middle of a game, with plenty of RAM still free, cost the game memory
  bandwidth and CPU cache even at idle priority. `SAVESTATE_GAME_KEEP_FREE` still sets
  more aside for games if you want; a settings file still holding the old default (50)
  is switched to the new one.
- `savestate off` shows what private desktops hid before it turns off, so nothing of it
  is left behind; uninstalling does the same.

## [1.4.0] - 2026-12-11

### Changed
- The panel widget is an ice cube now: frozen, with pause bars, while apps on other
  desktops freeze, and a drop of water while freezing is paused. Click it to pause
  (everything unfreezes at once) or to start freezing again; it melts and freezes as it
  changes. It's grey while turned off or not running (then a click starts the service),
  with a badge in the corner when something is wrong.
- Hovering over it opens its details, which you can move into and use: whether it's
  freezing; what's wrong, if anything, and what to do about it; RAM and swap as bars with
  percentages, how much of each frozen apps hold, and the line past which they move to
  swap; and every app on other desktops: frozen for how long, moving to swap or in swap
  (with a bar of how much), or why it isn't frozen (kept running, on the never-freeze
  list, paused, about to freeze). Pointing at an app shows its "keep running" and "keep in
  RAM" buttons. Middle-click keeps the details open; on the desktop they're always shown.
- The widget costs nothing while you don't look at it. It used to run a program (`busctl`)
  every 2 seconds while open, every 10 on the desktop; now it talks to the service over
  D-Bus directly, the service tells it when what the icon shows changes, and the details
  are only asked for while they're on screen.
- `savestate resume` takes effect at once: apps on other desktops freeze again without
  waiting for the next desktop switch.

### Added
- The service tells the widget what has gone wrong: an app it couldn't unfreeze (with
  `savestate thaw-all` as the fix), freeze or move to swap; no swap, or swap nearly full,
  while RAM is low; an old KWin script, or none running; mistakes in `rules.txt`; a
  message bus crowded by a program leaking connections; logout or shutdown not being
  watched. Each stays on show until it's fixed, or 10 minutes after it last happened.
- New service calls on D-Bus: `Summary`, `SetPaused`, `KeepInRam` and the `Changed`
  signal; `Overview` also lists apps on other desktops that aren't frozen and why, and
  the system's swap.

### Note
- After updating, the new widget shows once Plasma restarts: log out and back in, or run
  `systemctl --user restart plasma-plasmashell`.

## [1.3.3] - 2026-12-07

### Fixed
- While turned off, every command warned "Old home-folder install found": the mask that
  `savestate off` puts on the service (a link to /dev/null) sits where the old installer
  kept its service file, and was taken for it. `savestate migrate` run while off would
  also have removed that mask; now it finds nothing to migrate and leaves it.

## [1.3.2] - 2026-12-07

### Added
- `savestate off` turns Desktop Save States off completely, for testing without it, until
  `savestate on`, through logins, restarts and package updates: the service is stopped
  (unfreezing everything) and masked, so neither your login nor any program asking for it
  over D-Bus can start it; the KWin script is unloaded and switched off in KWin's settings
  (Meta+K does nothing); the message bus goes back to the system's own setting from your
  next login; Floorp's icon opens your normal Floorp; the panel widget says it's off and
  stops asking the service. It checks each of these and shows the result, and `savestate
  doctor` checks them again. Settings, rules, the saved layout and Floorp copies are kept.
  While it's off, the commands that would start it say so instead, package updates leave
  it off, and the service refuses to start even if something tries.
- `savestate trace` reports say when Desktop Save States was turned off.

### Fixed
- No more `PyGIDeprecationWarning` lines in the log at startup with newer PyGObject.

## [1.3.1] - 2026-12-07

### Added
- `savestate trace`, for problems that come and go (voices cutting out, people dropping
  from a game you host, robotic audio): it records every second how your router and the
  internet answer, network traffic and errors, audio skips in PipeWire, memory and CPU
  stalls, kernel network messages, and what Desktop Save States does (freezing,
  unfreezing, moving apps to swap). Press Enter to mark a moment, Ctrl+C to stop. The
  report lists each problem with what was going on around it, says what it points to (the
  link to the router, the internet connection, a program that stopped reading its network
  data, audio on this PC), and whether Desktop Save States was busy around the problems
  more often than chance. It names apps whose audio skips nonstop (a frozen app holding
  its audio open can make other audio stutter).

## [1.3.0] - 2026-12-03

### Changed
- **Frozen apps move to swap only when RAM runs low** (`SAVESTATE_SWAP_WHEN=low-ram`, the
  new default). While there's room they stay in RAM, so coming back is instant (a 5 GB app
  came back in 0.2 s instead of 3.2 s in testing) and no CPU goes into compressing and
  decompressing memory nobody needed. Once free RAM drops below `SAVESTATE_KEEP_FREE` (25%
  of it), frozen apps move to swap, biggest first, until it's 5% of RAM above that line.
  It happens early, before anything has to wait for memory. Left to the kernel, freeing
  memory at the last moment stalls the program asking for it: in testing, a game loading
  a level missed 35 to 41% of its frames (up to 95% while using every core) and froze for
  up to 361 ms; moving frozen apps early kept it at 0 to 1%.
- **Ready for games:** while a fullscreen window is on screen, more is kept free
  (`SAVESTATE_GAME_KEEP_FREE`, 50%), and the service looks at free RAM the moment it
  appears, so the room is there before the game loads. The KWin script now reports
  windows going fullscreen.
- Moving an app to swap uses up to 4 processes at once (a quarter of the CPU threads),
  each at idle CPU priority, sharing a big app's work. Free RAM is only looked at while a
  frozen app could still move: every 10 s while there's plenty, every second when it's
  close, and not at all otherwise.
- The old way stays available: `SAVESTATE_SWAP_WHEN=frozen` (after
  `SAVESTATE_RECLAIM_AFTER` seconds frozen) or `never`. Settings from before 1.3 keep
  meaning what they did: `SAVESTATE_RECLAIM_AFTER=0` is never, and a delay other than 120
  is `frozen`.

### Added
- **Rules for single apps** (`savestate rules`, `~/.config/desktop-savestate/rules.txt`):
  `keep-in-ram` (frozen, but never moved to swap: always instant to come back to),
  `swap-first`, `swap-after=10m` (move it whatever RAM there is), and `freeze-after=5m`
  (a longer wait before freezing, e.g. so a chat app still rings). `savestate rule
  add|remove APP SETTING` changes one without an editor. `savestate why` shows them.
- **A panel widget** (Add Widgets > Desktop Save States): frozen apps with their desktop,
  time frozen and memory in RAM and swap, free RAM, buttons to keep an app running (like
  Meta+K) or in RAM, and a switch to pause freezing (or middle-click the icon). It costs
  nothing while closed.
- **The session bus gets room for 16384 open files from the moment it starts** (a
  systemd setting for `dbus-broker.service`, from your next login on). The service still
  raises the limit of a bus that's already running.
- `savestate status` and `doctor` say when frozen apps move to swap and how much RAM is
  free; `doctor` lists app rules and notices a KWin script from before 1.3.
- The project logo is installed as the `desktop-savestate` icon.
- CI runs the panel widget in real Plasma 6 and the KWin script in a real KWin (virtual
  screen): it must report windows and desktop switches, put a reopened window back on
  its desktop when told, and report a window going fullscreen.

### Fixed
- With `SAVESTATE_SWAP_WHEN=frozen`, `SAVESTATE_RECLAIM_AFTER=0` still means never.

## [1.2.1] - 2026-12-02

### Fixed
- **A session crash could also cost you your window layout.** After the crash behind
  1.1.6, the service restarted in a session with no KWin, and when you logged in again it
  saved "no windows" over the layout saved during the session, so the next login had
  nothing to put back. A service that hasn't had a window report from KWin since it
  started now leaves the saved layout alone (the log says "kept the saved layout").

### Added
- **The service names a program that leaks bus connections.** While anything is frozen
  it notes when the session bus has far more connections than a desktop needs (300 or
  more; Plasma uses about 50 to 100) and which programs hold the most: in `savestate log`
  ("message bus: … connections", and again at every 100 more) and on a new `bus
  connections` line in `savestate doctor`. It uses the bus figures the message-bus watch
  reads anyway. A program leaking connections is what ran the bus out of open files in the
  report behind 1.1.6.

## [1.2.0] - 2026-12-02

Lighter on the machine, for gaming and heavy workstation use. Everything works as before.

### Changed
- **Moving a frozen app's memory to swap never competes with what you're doing.** A
  short-lived child process does it at idle CPU priority (`SCHED_IDLE`), so compressing
  gigabytes into zram only uses CPU time nothing else wants: a game you're playing
  meanwhile keeps every cycle it asks for. Switching back to the app ends that process at
  once (before, the current 256 MiB step finished first), and the service itself never
  waits on it. Before, a worker thread did it at nice 10.
- **Reports from KWin are about 5 times cheaper while apps are frozen.** Every report
  wrote each frozen app's `cgroup.freeze` again, which takes the kernel's cgroup-wide lock
  even when nothing changes (1.3 ms per report with 9 apps frozen in the test setup, now
  0.27 ms). A report now only reads it, at most every 5 seconds per app, and freezes the
  app again if something else thawed it.
- **The KWin script sends one report per burst of changes** (logging in or out, an app
  closing all its windows, moving a window to a desktop and following it) and reads each
  window's desktops from KWin once per report instead of three times. It runs inside the
  compositor; a desktop switch is still reported at once.
- **Opening a link or starting Floorp is quicker** with per-desktop Floorp: one call to
  KWin instead of two (about 6 ms), a bare Python (`-I -S`) for the check whether the
  profile is already open (a few ms, more with many Python packages installed), and no
  `grep`.
- **Per-desktop Floorp copies take no extra disk space on btrfs** (CachyOS's default), XFS
  and bcachefs: `savestate floorp-setup` makes them as reflinks, so they're made instantly
  and only grow by what changes in each (4 copies of a 24 MiB test profile: 96 MiB before,
  0 now). On ext4 they're ordinary copies, as before. Copies you already have aren't
  touched.
- Freezing and thawing use plain system calls (3 per app instead of 7).
- While apps are frozen, the service's timers share their wakeups, and thawing an app
  cancels its planned move to swap (before, a timer still fired 2 minutes later for
  nothing). One thread fewer, and `queue`, `shutil` and `subprocess` aren't loaded.

### Fixed
- `savestate why`, `layout` and `doctor` could run a `json.py` or `dbus.py` from the folder
  you ran them in, and Python settings meant for other tools (`PYTHONPATH` and the like,
  e.g. from an AI or development setup) reached the service and the commands. Python now
  always runs with `-I`.
- The Floorp copies the service reopens after login left a zombie process behind once you
  closed them (until the service restarted). They're collected now.
- On a message bus that can't show its queues (anything but dbus-broker), every frozen
  app was woken 15 seconds after the first freeze rather than after 2 minutes, and every
  end of a read asked the bus for figures it can't give (a call that can wait 3 seconds).
- The record of which apps recently read their messages (for the log) only ever grew.
- The service's stop timeout is 10 seconds (was 90): it stops in well under a second, so a
  problem can't hold up a logout or shutdown for a minute and a half.
- Tests: one failed whenever the shell running it was over 90 seconds old (it stood in for
  a newly started KWin), and one depended on Python's set order.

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

[Unreleased]: https://github.com/Grayson-Dyer/desktop-savestate/compare/v1.5.3...HEAD
[1.6.0]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.6.0
[1.5.3]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.5.3
[1.5.2]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.5.2
[1.5.1]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.5.1
[1.5.0]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.5.0
[1.4.0]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.4.0
[1.3.3]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.3.3
[1.3.2]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.3.2
[1.3.1]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.3.1
[1.3.0]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.3.0
[1.2.1]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.2.1
[1.2.0]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.2.0
[1.1.6]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.6
[1.1.5]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.5
[1.1.4]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.4
[1.1.3]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.3
[1.1.2]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.2
[1.1.1]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.1
[1.1.0]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.1.0
[1.0.1]: https://github.com/Grayson-Dyer/desktop-savestate/releases/tag/v1.0.1
[1.0.0]: https://github.com/Grayson-Dyer/desktop-savestate/commit/8b94cf0
