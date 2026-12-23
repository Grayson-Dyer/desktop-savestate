# FAQ

- [Will freezing crash my apps?](#will-freezing-crash-my-apps)
- [Does it slow anything down?](#does-it-slow-anything-down)
- [Will my Discord call drop?](#will-my-discord-call-drop)
- [What about multiplayer games?](#what-about-multiplayer-games)
- [Why don't my Steam games freeze?](#why-dont-my-steam-games-freeze)
- [My game pauses on another desktop even with savestate paused](#my-game-pauses-on-another-desktop-even-with-savestate-paused)
- [Can I run a server that never freezes?](#can-i-run-a-server-that-never-freezes)
- [What about AI tools like Stable Diffusion?](#what-about-ai-tools-like-stable-diffusion)
- [Why doesn't my browser freeze?](#why-doesnt-my-browser-freeze)
- [I launched an app and it opened on a different desktop](#i-launched-an-app-and-it-opened-on-a-different-desktop)
- [Can frozen apps survive a reboot?](#can-frozen-apps-survive-a-reboot)
- [After a restart, all my windows opened on one desktop](#after-a-restart-all-my-windows-opened-on-one-desktop)
- [How much does Desktop Save States itself use?](#how-much-does-desktop-save-states-itself-use)
- [Does it work on X11, GNOME or other desktops?](#does-it-work-on-x11-gnome-or-other-desktops)
- [How do I keep one app always running?](#how-do-i-keep-one-app-always-running)
- [How do I keep an app like Vesktop or Claude on every desktop?](#how-do-i-keep-an-app-like-vesktop-or-claude-on-every-desktop)
- [The computer didn't wake up from hibernation](#the-computer-didnt-wake-up-from-hibernation)
- [Something is stuck. What do I do?](#something-is-stuck-what-do-i-do)

### Will freezing crash my apps?

No. Freezing pauses a program without changing anything inside it; when it resumes it
continues from the exact instruction where it stopped. What can happen is that things
*outside* the program, like a game server or a call, give up waiting while it's frozen.
See [How freezing works](how-it-works.md#what-a-frozen-program-notices).

### Does it slow anything down?

No. Apps you are using run exactly as before. Freezing and unfreezing are instant. The
only delay you may notice is a short hitch when you return to an app whose memory was
moved to swap, which only happens when RAM ran low (`savestate settings` changes when; a
`keep-in-ram` rule exempts one app, see `savestate rules`). Moving that memory runs at
idle CPU priority, so it only uses CPU time nothing else wants: a game you're playing
meanwhile isn't slowed down by it.

### Will my Discord call drop?

No. Vesktop and Discord are on the default never-freeze list, so they always keep
running. Discord in a browser tab is a different story: it freezes with the browser.

### What about multiplayer games?

A frozen game goes silent. A few seconds away usually just looks like lag; longer usually
disconnects you, just like losing your internet would. The game itself doesn't crash. For
online games, leave them unfrozen: press **Meta+K** on the game, or run `savestate pause`
for your gaming session.

### Why don't my Steam games freeze?

Steam is on the never-freeze list (so downloads, friends and the tray keep working), and
games run inside Steam. To freeze a single-player game on purpose, set its launch options to:

```
systemd-run --user --scope --slice=app.slice --collect --quiet %command%
```

### My game pauses on another desktop even with savestate paused

That's Wayland, not Desktop Save States. Many games wait for the screen to draw their next
frame, and a window on a desktop you aren't looking at is never drawn, so the game waits.
Turning VSync off in the game usually lets it keep running in the background.

### Can I run a server that never freezes?

Yes. Either start it from Konsole (never frozen by default), press **Meta+K** on its
terminal, or run it as a background service with no window:

```sh
systemd-run --user --unit=minecraft --working-directory="$HOME/mcserver" \
    java -Xmx6G -jar server.jar nogui
```

### What about AI tools like Stable Diffusion?

If the generator is frozen mid-job it pauses between steps and continues with an identical
result when you come back. The GPU's processing power is freed while frozen but its memory
(VRAM) stays reserved, so a game you start meanwhile has less to work with. If the
generator runs from Konsole or as a service and only the browser tab freezes, generation
just keeps going. Details in [GPU work](how-it-works.md#gpu-work-ai-tools-rendering-encoding).

### Why doesn't my browser freeze?

One browser program usually runs all its windows. If it has a window on the desktop you're
on, it can't be frozen for the other desktops. For Floorp, `savestate floorp-setup` gives
each desktop its own copy so each one freezes on its own. `savestate why` shows the reason
for any app.

### I launched an app and it opened on a different desktop

Some apps run only one copy and hand new windows to it. Desktop Save States wakes a frozen
copy when you launch it again so the new window opens where you are, but the app itself
decides where its window goes. If it insists on its own desktop, use that desktop or move
the window.

### Can frozen apps survive a reboot?

Only through hibernation: `systemctl hibernate` writes everything in memory to disk and
restores it at the next boot. A normal reboot ends frozen apps like any running program.

### After a restart, all my windows opened on one desktop

That's a known limitation of Plasma on Wayland: it reopens your apps but can't tell where
their windows were, because most apps don't report it. Desktop Save States remembers it
for them (since version 1.1.0): for a minute and a half after you log in, each reopened
window is moved back to its desktop, and with per-desktop Floorp every desktop's Floorp is
reopened once, in the background and with the tabs it had. Make sure Plasma reopens apps
at login (System Settings → Session → Desktop Session → "On login, launch apps that were
open"), and check what will be restored with `savestate layout`. If windows still don't
go back, run `savestate doctor`: its "restore at login" line says what happened.

### How do I turn it off completely, to test without it?

`savestate off`. Nothing of it runs after that, until `savestate on`, through logins,
restarts and package updates: the service is stopped and blocked from starting (by your
login, or by any program asking for it), the KWin script is unloaded and switched off in
KWin's settings (Meta+K does nothing), nothing stays frozen, the message bus goes back to
the system's own setting from your next login, and Floorp's icon opens your normal Floorp.
It checks each of these and shows the result; `savestate doctor` checks again any time.
Your settings, rules and Floorp copies are kept for when you turn it back on.

(`savestate pause` is lighter: it only stops freezing, and the service keeps running.)

### Voices cut out or people drop from my game: is it Desktop Save States?

Find out with `savestate trace`. Start it before a session where it happens and leave it
running; press Enter in its window whenever someone drops or voices cut out. When you
press Ctrl+C it writes a report (`~/savestate-trace-…txt`) that lists every problem, with
everything going on around it: whether your PC could still reach your router and the
internet, network errors and traffic, audio skips, memory and CPU stalls, and what
Desktop Save States was doing. It also works out whether Desktop Save States was busy
around the problems more often than chance would explain. For a direct comparison, record
one session normally and one after `savestate off` (then `savestate on`).

One known way it could be involved, until 1.6: a frozen app that uses PipeWire directly
(Minecraft, mpv and some other games) holds up other audio on the same device, which sounds
like robotic or cut-off voices; if it listens to your microphone, that goes silent in your
calls. Since 1.6 such an app is taken off both before it freezes. The report names any app
whose audio still kept skipping.

### My whole desktop went black, with only a text cursor

The session's message bus (D-Bus) stopped, and Plasma can't run without it. With
dbus-broker (Arch's and CachyOS's default) there are two ways that can happen, and
Desktop Save States guards against both:

- **It runs out of open files** (`journalctl --user -u dbus-broker` says "Too many open
  files"). dbus-broker uses two for each connected program and keeps the 1024 that
  systemd gives it, and up to at least version 37 it then exits (dbus-broker issue #435),
  so about 500 connections are enough. Since 1.1.6 the service raises that limit as soon
  as it starts; since 1.5.2 to 524288, after a session ran out of the 16384 it got before.
  `savestate doctor` shows the bus's connections and open files, and which programs hold
  the most connections: if one program holds hundreds, that program is leaking them.
  Since 1.5.2 the service also counts the bus's open files once a minute: from 1000 on,
  `savestate log` has a `message bus: holds …` line saying who's behind them
  (connections, files waiting to be read, or the bus itself), the widget shows it, and
  past 8192 you get a notification.
- **Messages for paused apps pile up** until they fill the bus's allowance, after which it
  disconnects programs that are still working, KWin included. Since 1.1.5 the service
  lets a paused app read its messages when they pile up (`drain` lines in
  `savestate log`; the "message bus" line in `savestate doctor`).

### After login there were extra Floorp windows that belong to Desktop 1's Floorp

Plasma's older session restore restarts every running Floorp at login, but Firefox-based
browsers don't tell it which profile they run, so each per-desktop copy came back as one
more window of your Desktop 1 profile. Since 1.1.4, `savestate floorp-setup` (and
`savestate start` or an update, for existing setups) puts `floorp` on Plasma's Ignored
applications (System Settings → Session → Desktop Session). Floorp still closes normally
at logout; at login Desktop Save States reopens each desktop's Floorp itself, Desktop 1's
included. `savestate doctor` shows this on its "Floorp at login" line. Close any extra
windows left from before, or Floorp reopens them as part of Desktop 1's own session.

### Links I click in other apps open in Desktop 1's Floorp

Links from other apps (Vesktop, Steam, a terminal) open in your default browser's menu
entry. Per-desktop Floorp points Floorp's own entry at its launcher, which picks the
Floorp of the desktop you're on. If links go to an entry that starts Floorp directly,
Floorp opens its default profile, which is Desktop 1's. That is what Floorp's own
"Make default" button used to make: an entry of its own, named like
`userapp-Floorp-ABC123.desktop`.

Since 1.5.1, Floorp knows the launcher started it, so it counts as the default browser
through Desktop Save States' entry and "Make default" picks that one. `savestate start`
(and every update) points links that go to Floorp without the launcher back through it;
`savestate doctor` shows where they go on its "Links" line. Restart Floorp once after
updating. Links set to open in another browser are left alone.

### A window I opened right after logging in jumped to another desktop

During the minute and a half after login, a window you open yourself can be taken for one
that's being restored, if the same app had a window on another desktop last time (two
terminals with generic titles, say). Move it back with right-click on its title bar → Move
to Desktop; once `savestate doctor` says the restore has finished, nothing is moved.

### Can I keep one app instant to come back to, or let one run a bit longer?

Yes, with a rule (`savestate rules`, or `savestate rule add APP SETTING`):

```
code        keep-in-ram         # frozen, but never moved to swap
floorp      swap-first          # when RAM runs low, this one goes first
thunderbird freeze-after=10m    # keeps running 10 minutes after you leave its desktop
claude      freeze-minimized    # freezes while it's minimized, even on this desktop
```

The panel widget has buttons for "keep in RAM" and "keep running" too: hover over its icon
and point at the app.

### Will it make my game stutter by freeing RAM?

No, that's what it avoids. When memory runs out, the kernel makes whatever program is
asking for more wait while it frees some, and a game feels that as stutter. Desktop Save
States frees memory early instead: as soon as free RAM drops below a quarter of it, it
moves frozen apps to swap in the background, at idle CPU priority, so the room is there
before the game needs it. In testing, a game loading a level while memory ran short missed
35 to 41% of its frames when the kernel freed memory at the last moment, and 0 to 1% with
frozen apps moved early. While there's room it moves nothing, so a game you're playing
doesn't share memory bandwidth or CPU cache with that work.

### How much does Desktop Save States itself use?

Almost nothing: a small Python service (about 20 MB of RAM) that sleeps until you switch
desktops, open a window or copy something. While apps are frozen it looks at free RAM
every few seconds (a tiny read, and not at all once everything frozen is in swap) and wakes
every 15 seconds to look at the message bus, for a few milliseconds. The KWin script only
runs when windows or desktops change, and sends one report per burst of changes.

### Does it work on X11, GNOME or other desktops?

It's built and tested for KDE Plasma 6 on Wayland with systemd. The freezing itself works on
any systemd Linux, but window tracking relies on KWin, so other desktops are not supported.

### How do I keep one app always running?

- For now: press **Meta+K** on its window (press again to undo; resets when the app closes).
- Always: `savestate exclude` and add a word from its name.
- Visible everywhere: right-click its title bar → Move to Desktop → All Desktops. An app
  with a window on every desktop is on the one you're on, so it never freezes.

### How do I keep an app like Vesktop or Claude on every desktop?

Press <kbd>Meta</kbd>+<kbd>Shift</kbd>+<kbd>K</kbd> while you're in it (since 1.6). All its
windows are then on every desktop, and every time it opens it's on every desktop again.
Press it once more for only this desktop. The panel widget lists such apps, with a button
to undo it, and has an "Every desktop" button for each app on other desktops. Underneath
it's a rule (`savestate rules`), and there are two more like it:

```
claude      all-desktops        # on every desktop
thunderbird desktops=1,3        # on desktops 1 and 3 (numbers, or names without spaces)
claude      freeze-minimized    # freeze it while all its windows are minimized
```

An app with a window on every desktop is always on the one you're on, so it never freezes.
`freeze-minimized` is the way around that: minimize it, and it freezes until you bring it
back.

KDE's own "All Desktops" (right-click the title bar → Move to Desktop) works too, but KDE
forgets it when the app closes, unless you give the app a window rule (More Actions →
Configure Special Application Settings… → Virtual Desktop, **Apply Initially**, **All
Desktops**). Desktop Save States goes along with both: after login, windows go back to
every desktop they were on, and while you're on a private desktop, windows on every desktop
are kept out of screenshots and recordings like the rest of it.

### Can I keep a desktop out of my screen recordings and streams?

Yes: go to that desktop and run `savestate private on` (or `savestate private on 3` for
desktop 3). Its windows then stay out of screenshots and screen recordings: Spectacle,
OBS's "Screen Capture (PipeWire)", Discord, browsers and video calls show what's behind
them instead, menus and dialogs included. Every login starts with them hidden.

To show something from it on purpose, press <kbd>Meta</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd>
(or run `savestate private show`); press it again (or `savestate private hide`) to hide
them. A message on screen says which, and the panel widget warns while they show. For one
window, use its own menu: More Actions → Hide from Screenshots and Screen Recordings.
`savestate private` lists the private desktops, `savestate private off` makes one normal.

Windows pinned to all desktops are on the private ones too: they're hidden while you're on
a private desktop, and show on the others. It doesn't cover notifications (Plasma shows
those: turn on Do Not Disturb while you record), the previews Plasma and KWin draw themselves (task
manager tooltips, the Overview), a capture where you pick that one window on purpose, or
programs that read the screen without going through KWin.

### The computer didn't wake up from hibernation

It booted normally instead, or showed a black screen and had to be restarted, so what was
running is gone. Desktop Save States saves which apps and windows were open right before
the computer sleeps, so your next login brings those back on their desktops, not the ones
from your last logout. If some are missing, a notification offers to open them, or run
`savestate reopen`.

Why it happened: `savestate doctor` has a "hibernation" line. With an NVIDIA card the usual
cause is that the driver is already loaded by the boot image while it's set to save its
video memory: it can't let go of the card then, and resuming fails. Take the `nvidia`
modules out of `MODULES` in `/etc/mkinitcpio.conf` (or the file in
`/etc/mkinitcpio.conf.d/` that doctor names) and run `sudo mkinitcpio -P`.

### Something is stuck. What do I do?

`savestate thaw-all` unfreezes everything immediately, and `savestate pause` stops freezing
until you run `savestate resume`. Then `savestate why`, `savestate doctor` and
`savestate log` show what was going on. If you think it's a bug, please
[open an issue](https://github.com/Grayson-Dyer/desktop-savestate/issues/new/choose).
