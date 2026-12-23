# How freezing works

This page explains what actually happens to a program when Desktop Save States freezes
it: where its data lives, what it notices, and what that means for games, servers,
GPU work and long-running jobs.

- [The short version](#the-short-version)
- [What "frozen" means](#what-frozen-means)
- [Where a frozen program's data lives](#where-a-frozen-programs-data-lives)
- [Coming back](#coming-back)
- [What a frozen program notices](#what-a-frozen-program-notices)
- [Programs made of several parts](#programs-made-of-several-parts)
- [GPU work: AI tools, rendering, encoding](#gpu-work-ai-tools-rendering-encoding)
- [Long jobs: downloads, builds, renders](#long-jobs-downloads-builds-renders)
- [Sleep, hibernate and reboots](#sleep-hibernate-and-reboots)
- [Is my data safe?](#is-my-data-safe)
- [Under the hood](#under-the-hood)

## The short version

Nothing is saved or copied when a program freezes. The Linux kernel simply stops giving
it turns on the CPU, and everything the program had (its memory, open files, network
connections, GPU memory) stays exactly where it already was. That is why freezing and
unfreezing are instant and why the program carries on as if nothing happened.

<p align="center">
  <img src="../assets/lifecycle.svg" alt="Life of a frozen app: running, frozen, compressed into swap when RAM runs low, and written to disk only if you hibernate" width="860">
</p>

## What "frozen" means

A running program is, at any moment, a set of things that already exist on your machine:

- its **memory** in RAM: variables, loaded documents, game worlds, AI models;
- for graphics and compute programs, its **GPU memory** (VRAM): textures, models,
  half-finished images;
- the exact point each of its threads has reached in its code;
- its **open files** and **network connections**.

Freezing uses the kernel's *cgroup freezer*: every thread of the program is stopped at
the next safe point and simply isn't scheduled again until it is thawed. Nothing is
written anywhere and nothing is converted into a special format. It is the same idea as
pausing a video: the frame stays on screen because nothing moved it.

A frozen program uses **no CPU** and sends **no new work to the GPU**. That goes for all of
it: Electron apps (Discord, Vesktop, VS Code, Claude, Obsidian…) split themselves over two
groups when they start, and both freeze together.

## Where a frozen program's data lives

| | Running | Frozen | Frozen, RAM running low | Hibernated |
|---|---|---|---|---|
| **CPU** | in use | none | none | machine off |
| **Normal memory** | RAM | RAM, untouched | moved to swap: compressed RAM (zram) first, disk swap only if that fills | written to disk |
| **Files it had read** (cache) | kept in RAM | kept in RAM | dropped; read again from disk when needed | gone |
| **GPU memory (VRAM)** | VRAM | VRAM, **still reserved** | VRAM, **still reserved** | saved to disk by the GPU driver (if configured) |
| **Network connections** | open | open but silent | open but silent; the other side may give up | usually broken |
| **Survives a reboot?** | no | no | no | **yes** |

A few things worth knowing:

- **zram is compressed memory, not disk.** On systems like CachyOS, swap is first a
  compressed area in RAM, typically 2 to 3 times smaller than the original. Only when that
  is full does anything go to a disk swap partition. So "moved to swap" usually means
  "squeezed, still in RAM".
- **GPU memory is never moved.** A frozen game or AI tool keeps every byte of VRAM it had.
  Other GPU programs have to fit in what's left.
- Memory moves to swap only when RAM runs low: below a quarter of it free (you can set more
  aside while a fullscreen window, usually a game, is on screen), biggest apps first, until
  it's 5% of RAM above that line. While there's room, frozen programs stay fully in RAM. `savestate
  settings` changes the line or switches to the old way (after 2 minutes frozen); a
  `keep-in-ram` rule keeps one app out of swap.

## Coming back

Unfreezing is instant: the threads are scheduled again and continue from the exact
instruction where they stopped.

If the program's memory had been moved to swap, it comes back **on demand**: each piece
is decompressed the moment the program touches it. You may see a short hitch, typically
under a second, sometimes a little longer for programs with many gigabytes in swap.

## What a frozen program notices

From the inside, nothing, except that the clock jumped forward. Everything that depends
on the **outside world** sees the gap:

- **Online games, voice calls, chat apps, remote sessions:** the other side hears nothing
  while the program is frozen. Short gaps (a few seconds) usually just look like a lag
  spike; long ones usually end in a disconnect or "timed out" (many servers give up after
  15 to 30 seconds). The program does not crash; it reacts as if your internet dropped.
- **Timers and schedules** fire late, all at once when it resumes.
- **Games** see one very long frame; most handle this fine, some skip ahead a little.
- **Audio** stops and resumes cleanly. An app that uses PipeWire itself (Minecraft, mpv,
  some games) is taken off the sound card and the microphone just before it freezes and
  put back when it resumes: PipeWire waits for each such app whenever the card needs sound,
  so a frozen one would make everything else you hear stutter, and silence you in a call.
- **Single-copy apps** (browsers, editors, settings): asking a frozen copy to open a new
  window would normally wait until you visit its desktop. Desktop Save States wakes it
  for a few seconds instead, so the window opens where you are. The same goes for a click
  on a frozen app's tray icon, a file or link another program hands it, and closing it from
  the task manager.
- **Copy and paste:** what you copy stays with the app you copied it in until you paste it.
  So that app keeps running for 5 minutes after the copy, or until you copy something else
  (`SAVESTATE_PASTE_FOR`).
- **Messages from other programs** (D-Bus): a frozen program can't read them, so they wait
  in the session's message bus. With dbus-broker (Arch's and CachyOS's default), all of
  your programs share one allowance there, and if waiting messages filled it the bus would
  start disconnecting programs that are still working, KWin included, which ends the
  session. So Desktop Save States watches the bus and lets a frozen program with messages
  piling up run for about a second to read them. A frozen game that gets no messages
  stays fully paused.

## Programs made of several parts

Freezing works per **app**: a program and everything it started count as one. That
matters for programs built from a background part and a window:

- **A server started from a terminal** (game servers, local web UIs, dev servers,
  notebooks) belongs to that terminal. If the terminal freezes, the server freezes with
  it. Start it from Konsole (never frozen), press **Meta+K** on the terminal, or run it
  as a background service with no window (see below).
- **A game started by a launcher** (Minecraft from ATLauncher, games from Lutris or
  Heroic) belongs to the launcher. They freeze and resume together.
- **Steam** is on the never-freeze list, so games it starts keep running unless you give
  a game its own group with the launch option in `man savestate`.
- **A browser tab showing a local tool** (an AI web UI, a dashboard) can freeze while the
  tool itself keeps running elsewhere. The work continues; the page catches up, or
  reconnects, when you come back.

To run something that must **never** freeze, give it no window and run it as a user
service:

```sh
systemd-run --user --unit=myserver --working-directory="$HOME/myserver" ./start.sh
systemctl --user stop myserver          # stop it
journalctl --user -u myserver -f        # watch its output
```

## GPU work: AI tools, rendering, encoding

Image generators (Stable Diffusion, ComfyUI, Forge), local language models, Blender
renders, video encoders and machine-learning jobs all behave the same way when frozen:

- The GPU finishes the small piece of work it was already given (a fraction of a second),
  then receives nothing new. The job pauses **between** operations.
- When thawed, it continues with the next operation. The result is **exactly** the same as
  if it had never paused.
- The GPU's **processing power is freed** while frozen, but its **memory is not**: models
  and intermediate results stay in VRAM. A game started meanwhile on another desktop has to
  fit in what's left and may stutter or refuse to start.
- If RAM runs low, the job's normal RAM is compressed into swap, so a tool that keeps
  models in RAM may take a second or two to warm back up (a `keep-in-ram` rule prevents
  it).

If you want a GPU job to keep going while you do something else, press **Meta+K** on its
window, or run it from a never-freeze app or as a background service.

## Long jobs: downloads, builds, renders

A frozen program makes no progress, so a download in a frozen browser, a build in a frozen
terminal or a render in a frozen app pauses too, and continues exactly where it stopped when
you come back. Downloads may need to reconnect if the server gave up in the meantime (most
resume automatically). Press **Meta+K** first if you want the job to keep running.

## Sleep, hibernate and reboots

- **Sleep** (suspend to RAM) keeps everything in RAM, frozen apps included; the machine just
  stops. Frozen apps are unaffected.
- **If the computer never wakes up** (an empty battery, a hibernation it can't resume from),
  or the session crashes, your next login starts from what was open then: which desktop
  each window was on is saved as you go and once more right before the computer sleeps,
  and so is Plasma's own list of apps to reopen, which it normally only writes when you log
  out. If apps are still missing half a minute after such a login, a notification offers to
  open them (`savestate reopen` does the same).
- **Hibernate** writes all of RAM, compressed swap included, to the disk swap partition and
  powers off. At the next boot everything comes back exactly, every desktop and every frozen
  app. It's the only way frozen apps survive a power-off. NVIDIA systems need the driver's
  video-memory preservation enabled (CachyOS enables it), and then the driver must not be
  loaded by the boot image already, or the computer can't resume: `savestate doctor` checks.
- **Reboot or shut down** ends frozen apps like any other running program. Before that
  happens, Desktop Save States unfreezes everything so apps can save their state and close
  properly, and saves which desktop each window was on. After you log back in, Plasma
  reopens your apps and each window is moved back to its desktop (`savestate layout`
  shows what will go where).
- Programs that use the GPU for computing (CUDA and similar) often do not survive sleep or
  hibernation cleanly and may crash on wake. Let GPU jobs finish, or close them, before
  sleeping or hibernating.

## Is my data safe?

Yes. Freezing never kills or restarts anything, and whenever the background service stops
(logout, update, removal, crash) everything it froze is unfrozen. Parts of the desktop are
never frozen.

The one thing freezing does not do is **save to disk**: a frozen program's unsaved work
exists only in memory, just like when it's running. A crash, power cut or reboot loses it
the same way. Save important work as usual, or hibernate.

## Under the hood

- Each app KDE starts runs in its own systemd scope (a cgroup) under `app.slice`.
- The KWin script reports every window, its desktop and its type over D-Bus, once per
  burst of changes (a zero-length `QTimer` fires as soon as KWin has handled the events
  at hand). It runs inside the compositor, so it reads as little as it can: what never
  changes about a window once, the rest when KWin signals a change. A desktop switch reads
  one property per window, its title. The service's answer to a report is usually empty; when your
  rules changed it carries the ones the script applies (`all-desktops`, `desktops=`).
- The service maps each window to its app's scope and writes `1` or `0` to that scope's
  `cgroup.freeze` file (cgroup v2 freezer). While an app stays frozen, later reports only
  read that file, at most every 5 seconds per app: a write takes the kernel's
  cgroup-wide lock even when nothing changes.
- Electron apps (and some versions of Chromium) ask systemd for a scope named after their
  main process (`app-org.chromium.Chromium-2530.scope`) and move only that there; the pages, the
  GPU process and the rest stay in the unit the app was started in
  (`app-vesktop@….service`), which then has no window. The service finds that unit through
  the main process's children (`/proc/<pid>/task/*/children`, those with Chromium's
  `--type=`), and treats both as one app if everything in the unit is the app's: not a
  terminal or a launcher it was started from. An app goes by the names of both, so
  `vesktop` in a rule or on the never-freeze list means what you'd expect.
- Memory is moved to swap by short-lived child processes that write the app's size to
  the scope's `memory.reclaim` file: the kernel then compresses it into zram. They run in
  a systemd group of their own (`savestate.slice`, `CPUWeight=idle`), which gets only CPU
  time nothing else wants. (Idle priority alone counts only within a group: under full
  load, helpers in the service's own group still took a quarter of the CPU from a game's
  group in a test, against under 1% this way.) Up to 4 run at once (a quarter
  of the CPU threads); an app alone in line gets all of them, each asking for a share of
  it, since compressing gigabytes takes seconds per core. Switching back to the app kills
  them, which stops the move at once.
- Before freezing an app that has one of PipeWire's data threads (`data-loop.0`), the
  service runs `savestate-sound park`: it moves the app's streams, playing and recording,
  to an output of their own that leads nowhere, the way a volume control moves an app to
  another device (`target.object` in PipeWire's metadata), and unplugs them there.
  WirePlumber knows where they are, so when the app thaws they go back to the right device,
  also if you've switched to headphones meanwhile. Streams PipeWire doesn't wait for
  (`node.async`) are left alone. If it doesn't work out within 2 seconds, everything stays
  as it was and the app keeps running (`savestate why` says so).
- Requests that wake a frozen app are seen on a listen-only D-Bus connection (method calls
  to `org.kde.StatusNotifierItem`, `com.canonical.dbusmenu`, `org.freedesktop.Application`,
  `org.gtk.Application` and `org.kde.KDBusService`), and through KWin, which notices when
  a window doesn't answer (`unresponsive`).
- That you copied something comes from KWin over Wayland (`ext-data-control`, as clipboard
  managers use it); what you copied is never asked for. Which app it's in is the one you
  were using at that moment, which the KWin script's next report says.
- Before sleep and shutdown, logind waits for the service (a delay inhibitor, 5 seconds at
  most): it saves `layout.json`, marked as asleep, and has Plasma's own
  `plasma-fallback-session-save` note which apps are open, which takes a fraction of a
  second. A layout still marked at login, or one that no logout finished, is how the next
  session knows the last one broke off.
- When: `SAVESTATE_SWAP_WHEN=low-ram` (the default) reads `MemAvailable` from
  `/proc/meminfo` (one `pread` on a file kept open) while a frozen app could still move,
  every 1 to 10 seconds depending on how far free RAM is above the line (it assumes a game
  can fill 2 GiB/s). Below `SAVESTATE_KEEP_FREE` it moves the biggest frozen apps (frozen
  at least 10 s, `swap-first` rules first) until free RAM is 5% of RAM above the line. If
  `SAVESTATE_GAME_KEEP_FREE` is set higher, a fullscreen window on the current desktop,
  reported by the KWin script, raises the line to it and triggers a look at once. By
  default (since 1.5) it's the same line: compressing gigabytes in the middle of a game
  costs the game memory bandwidth and CPU cache, even at idle priority, while there's
  plenty of room. The reason to act early at all:
  memory the kernel frees at the last moment is freed by the program asking for it
  (direct reclaim), which spends its own time compressing other memory into zram, and a
  game feels that as dropped frames. In a test on a 2-core VM, a game loading 2.5 GB
  while a 5 GB app sat frozen missed 35 to 41% of its loading frames that way, against 0
  to 1% with the early move.
- Rules (`rules.txt`) are read like the never-freeze list, again only when the file
  changes: `keep-in-ram` takes an app out of the moves, `swap-first` puts it first and
  skips the 10 s wait, `swap-after` plans a move by time, `freeze-after` replaces the
  freeze delay for that app (the recheck timer is set for the soonest wait), and
  `freeze-minimized` stops minimized windows from counting as in sight.
- The service is a Python module that the package ships compiled, which spares it a third
  of its memory: about 20 MB, half of which is libraries other programs use too.
- The panel widget talks to the service over D-Bus from QML (Plasma's own
  `org.kde.plasma.workspace.dbus` module), so it starts no programs, and it doesn't poll.
  It asks for the service's `Summary` (paused, how many apps are frozen and in swap, the
  worst problem) when it starts, and from then on the service sends the same as a `Changed`
  signal whenever it changes, at most one per 150 ms (a desktop switch thaws and freezes
  several apps in a row). The `Overview` (memory, swap, every app on other desktops and why
  it is or isn't frozen, problems) is asked for only while the details are on screen: when
  they open, when `Changed` arrives, and every 2 s (every 15 s on the desktop, where
  they're always open). A click calls `SetPaused`; the buttons call `KeepRunning`,
  `KeepInRam` and `Everywhere` (which run `savestate rule`, so there's one way rules get
  written). When
  the service isn't on the bus, the widget asks the systemd user manager for its unit
  file's state: `masked` is `savestate off`; anything else is "not running", and a click
  calls `StartUnit`. Problems the widget shows: an app that couldn't be unfrozen (an error)
  or frozen or moved to swap, swap missing or nearly full while RAM is low, an old KWin
  script or none loaded, mistakes in `rules.txt`, a crowded message bus, logout or
  shutdown not being watched. Each one stays until it's fixed or 10 minutes after it last
  happened.
- App launches are watched through systemd's `UnitNew` signal to wake a frozen copy of the
  same app.
- Private desktops are the KWin script's alone (the service only shows them in the
  widget): for each top-level window that arrives on or moves to a private desktop it sets
  KWin's `excludeFromCapture` (the window menu's "Hide from Screenshots and Screen
  Recordings"), which KWin passes on to the window's popups and dialogs and honours in
  every screen cast and screenshot it makes. It clears only what it set itself, so your
  own choice for a window stays, and it treats a window you show on a private desktop as
  yours. Which desktops are private is `PrivateDesktops` in `kwinrc`, group
  `[Script-desktop-savestate]`, by desktop id; `savestate private` writes it and asks
  KWin to read its settings again (`org.kde.KWin.reconfigure`), and the script re-reads it
  on KWin's `configChanged`. Showing them for a while is a script-only state, reached
  through its shortcuts (`invokeShortcut` on kglobalaccel for `savestate private show` and
  `hide`), so every login starts hidden. While no desktop is private, nothing runs for it.
- While anything is frozen, the service reads the message bus's own figures every 15
  seconds (`org.freedesktop.DBus.Debug.Stats.GetStats`, which dbus-broker answers for
  your own session bus). A frozen app with more than 1 MiB or any files waiting for it
  is thawed for a second, longer while more keep arriving (at most 10 seconds), then
  frozen again. dbus-broker's per-user allowance on the session bus comes out at
  276,447,232 bytes with the standard settings: its launcher multiplies the session
  config's 100,000 connections by 1 GB, and the broker keeps the resulting 10^14 in a
  32-bit number. Once it's used up, the broker disconnects whichever program next needs
  room for a message. `tests/bus_watch.sh` reproduces that on a real dbus-broker and
  checks that the watch prevents it.
- dbus-broker (up to at least 37) also exits when the session bus runs out of open files
  (issue #435), and it keeps the soft limit of 1024 that systemd gives user services,
  with two files per connection. When the service starts it raises the running broker's
  soft limit with `prlimit` (allowed for your own processes, up to their hard limit).
  Until 1.5.2 that was 16384, the value dbus-broker's own system-bus unit sets, and a
  real session still ran out (CVE-2026-16730 describes the same exit) with the bus watch
  never seeing a crowd of connections. Since 1.5.2 it's 524288, or the hard limit if
  that's lower: open files cost nothing until they're used. `tests/bus_watch.sh` shows a
  bus with a low limit dying from 300 connections, and surviving 600 with the service
  running. From the same `GetStats` figures the bus watch reads anyway, the service notes
  when there are 300 connections or more (Plasma uses about 50 to 100): the most it saw
  and the programs holding them, for the log and `savestate doctor`.
- Since 1.5.2 the service also counts the files the bus holds open once a minute, frozen
  apps or not, from `/proc/<broker>/fd` (no D-Bus call). From 1000 on (and every 1000
  more) it asks `GetStats` who's behind them: connections (two files each) and files
  waiting to be read, by program, and what's left over, held by the bus itself. That
  goes in the log (`message bus: holds …`), the widget and `savestate doctor`; from 8192
  on, or half the limit, also a notification, at most once an hour.

See [`man savestate`](../man/savestate.1) for every command and setting, and the
[FAQ](faq.md) for specific situations.
