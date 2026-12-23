<p align="center">
  <img src="assets/logo.svg" width="128" height="128" alt="Desktop Save States logo">
</p>

<h1 align="center">Desktop Save States</h1>

<p align="center">
  <b>Save states for your KDE Plasma virtual desktops.</b><br>
  Switch away and everything on that desktop pauses. Switch back and it continues from the exact moment it stopped.
</p>

<p align="center">
  <a href="https://github.com/Grayson-Dyer/desktop-savestate/actions/workflows/ci.yml"><img src="https://github.com/Grayson-Dyer/desktop-savestate/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/Grayson-Dyer/desktop-savestate/releases/latest"><img src="https://img.shields.io/github/v/release/Grayson-Dyer/desktop-savestate?sort=semver&label=release" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Grayson-Dyer/desktop-savestate" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/KDE_Plasma-6-1d99f3?logo=kde&logoColor=white" alt="KDE Plasma 6">
  <img src="https://img.shields.io/badge/session-Wayland-ffbc00?logo=wayland&logoColor=white" alt="Wayland">
  <img src="https://img.shields.io/badge/package-Arch_Linux-1793d1?logo=archlinux&logoColor=white" alt="Arch Linux package">
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#usage">Usage</a> ·
  <a href="docs/how-it-works.md">How it works</a> ·
  <a href="docs/faq.md">FAQ</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

---

Desktop Save States turns every virtual desktop into a **save slot**. Apps on desktops
you aren't using are paused: no CPU, no GPU work, frozen mid-video, mid-game, mid-sentence.
Come back and they carry on instantly, exactly where they were. When RAM runs low, paused
apps' memory is compressed into swap, biggest first, before anything you're using has to
wait for memory.

It runs natively, with no virtual machine and no performance cost for the apps you're
using, and it never kills or restarts anything.

## Features

- **Instant pause and resume:** uses the Linux kernel's cgroup freezer. Nothing is saved or
  copied, so switching is instant both ways.
- **Frees resources:** paused apps use zero CPU. Their memory stays in RAM while there's
  room (so coming back is instant) and moves to compressed swap once RAM runs low, early
  enough that a game never waits for memory, using only CPU time nothing else wants.
- **Smart about what to pause:** never touches apps with a window on your current desktop,
  pinned windows, background services, or any part of the desktop itself.
- **Meta+K:** keep the app you're looking at running on other desktops, for calls,
  downloads, servers and online games.
- **Apps on every desktop:** <kbd>Meta</kbd>+<kbd>Shift</kbd>+<kbd>K</kbd> puts the app
  you're looking at (a chat app, an assistant, a music player) on every desktop, now and
  whenever it opens. Rules can put one on just some desktops, or let it freeze while it's
  minimized. Password prompts show on every desktop too, so nothing waits for one you can't see.
- **Private desktops:** `savestate private on` keeps a desktop's windows out of
  screenshots and screen recordings (Spectacle, OBS, Discord and browser screen sharing).
  <kbd>Meta</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd> lets recordings see them for a moment, and
  hides them again.
- **Never-freeze list:** Discord, Steam, Spotify, OBS and your terminal stay live by default.
- **Rules for single apps:** keep one in RAM so it's always instant, swap another first, or
  let a chat app keep running a few minutes after you leave its desktop.
- **Panel widget:** an ice cube you click to pause freezing (it melts into a drop) or start
  it again. Hover over it for RAM and swap at a glance, every app on other desktops and
  what it's doing, anything that's wrong, and one-click "keep running" / "keep in RAM".
  It costs nothing while you don't look at it: no polling, no programs started.
- **One browser per desktop:** `savestate floorp-setup` gives each desktop its own Floorp,
  so each one pauses on its own, and links from other apps open in the one you're on.
- **Wakes apps when they're needed:** launch an app whose running copy is paused elsewhere,
  click its tray icon, open a file in it or close it from the task manager, and it wakes to
  do it. What you copied in an app can still be pasted after you leave its desktop.
- **Desktop memory:** after a restart, the windows Plasma reopens go back to the desktop
  they were on (Plasma on Wayland normally piles them all onto one), or to all the desktops
  they were on, and per-desktop Floorp copies come back on their own with their tabs.
- **Survives a bad night:** your windows are saved before the computer sleeps or
  hibernates. If it never wakes up, or the session crashes, your next login brings back
  what was open then, and `savestate reopen` opens whatever Plasma missed.
- **Explains itself:** `savestate why` tells you, app by app, why something is or isn't
  paused.
- **Safe by design:** everything is unfrozen whenever the service stops, updates or is
  removed, and before you log out or shut down so apps can save and close normally.
  `savestate thaw-all` is the emergency button.
- **A real package:** pacman-managed, starts at every login, with a man page, fish and bash
  completions, and clean uninstall.

## How it works

<p align="center">
  <img src="assets/lifecycle.svg" alt="Life of a frozen app: running, frozen after 2 seconds away, memory compressed into swap when RAM runs low, written to disk only when you hibernate; switching back resumes instantly" width="860">
</p>

Freezing doesn't save anything anywhere. The kernel simply stops scheduling the app, and its
memory, GPU memory, files and connections stay exactly where they were. Read the full
explanation in **[How freezing works](docs/how-it-works.md)**, including what happens to
games, servers, GPU and AI workloads, and hibernation.

## Install

**Requirements:** Arch Linux or an Arch-based distro (CachyOS, EndeavourOS, Manjaro…), KDE
Plasma 6 on Wayland, systemd with cgroup v2 (the default).

### From a release (prebuilt package)

Download the latest `.pkg.tar.zst` from
[Releases](https://github.com/Grayson-Dyer/desktop-savestate/releases/latest), then:

```sh
sudo pacman -U desktop-savestate-*.pkg.tar.zst
```

### From source

```sh
git clone https://github.com/Grayson-Dyer/desktop-savestate
cd desktop-savestate
makepkg -si          # or: paru -Bi .
```

That's it. It starts right away and at every login after that; `savestate start` confirms
it's running.

> **Upgrading from the old `install-desktop-savestate.sh` script?** Run
> `/usr/bin/savestate migrate` once after installing. It removes the old copy (keeping your
> settings and Floorp copies) and switches to the package.

### Update and uninstall

```sh
git pull && makepkg -si                    # update (from source)
sudo pacman -Rns desktop-savestate         # uninstall
```

Uninstalling unfreezes everything first. Your settings stay in
`~/.config/desktop-savestate/`, and your Floorp icon and links keep working. To put Floorp
fully back the way it was (one profile, restored by Plasma itself), run
`savestate floorp-undo` before uninstalling.

## Usage

Just use your virtual desktops (Ctrl+F1–F4, or Meta+Ctrl+arrows). Everything else is
optional.

| Command | What it does |
|---|---|
| `savestate` | Show what's paused and how much memory it uses |
| `savestate why` | Explain why each app is or isn't paused |
| `savestate layout` | Which desktop each window goes back to after a restart |
| `savestate pause` / `resume` | Turn pausing off for a while / back on (or click the widget) |
| `savestate thaw-all` | Emergency: unfreeze everything now |
| `savestate exclude` | Edit the never-freeze list |
| `savestate rules` | Rules for single apps (keep in RAM, swap first, freeze later, on every desktop) |
| `savestate settings` | Change the freeze delay and when apps move to swap |
| `savestate reopen` | After a crash, or a sleep the computer didn't wake up from: open the apps that aren't back |
| `savestate log` | Watch it work, live |
| `savestate start` | Start it now and check it's running |
| `savestate doctor` | Check that everything is set up and working |
| `savestate off` / `on` | Turn it off completely (nothing of it runs, through restarts and updates), and back on |
| `savestate trace` | Record what happens while something keeps going wrong (voices cutting out, people dropping), then report on each time |
| `savestate private on` / `off` | Keep the desktop you're on (or one by number) out of screenshots and screen recordings, or not |
| `savestate floorp-setup` / `floorp-undo` | One Floorp per desktop / back to one |
| <kbd>Meta</kbd>+<kbd>K</kbd> | Keep the focused app running on other desktops (toggle) |
| <kbd>Meta</kbd>+<kbd>Shift</kbd>+<kbd>K</kbd> | The focused app on every desktop, now and whenever it opens (toggle) |
| <kbd>Meta</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd> | Let screenshots and recordings see private desktops for now, or hide them again |

Full manual: `man savestate`.

## What gets paused

An app is paused only when **all** of these are true:

1. It has at least one window.
2. None of its windows (menus and popups included) is on your current desktop or pinned to
   all desktops. (With a `freeze-minimized` rule, minimized ones don't count.)
3. It isn't on your never-freeze list and you haven't pressed Meta+K on it.
4. It isn't part of the desktop itself (Plasma, KWin, Xwayland, audio and portals are
   always protected).
5. You've been away from its desktop for more than 2 seconds.

## Good to know

- **Online games and calls** go silent while paused: a few seconds looks like lag, longer
  usually disconnects. Use Meta+K, or `savestate pause` for a gaming session.
- **Steam games** aren't paused by default (Steam is on the never-freeze list); a launch
  option opts single-player games in. See the [FAQ](docs/faq.md#why-dont-my-steam-games-freeze).
- **Servers and scripts** belong to the terminal that started them; run them as a user
  service to keep them always on.
- **GPU work** (AI image generation, rendering) pauses between steps and resumes with an
  identical result. GPU memory stays reserved while paused.
- **Reboots** end paused apps like any running program. Plasma reopens your apps and
  Desktop Save States puts each window back on its desktop; hibernate to keep everything
  exactly as it was.

More in the [FAQ](docs/faq.md).

## Documentation

- `man savestate`: the complete manual
- [How freezing works](docs/how-it-works.md): what happens to RAM, VRAM, swap, disk and the network
- [FAQ](docs/faq.md): games, calls, servers, AI tools, browsers
- `pacman -Qi desktop-savestate`: package info; docs are installed to `/usr/share/doc/desktop-savestate/`

## Contributing

Bug reports and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). When
reporting a problem, please include the output of `savestate why`.

## License

[MIT](LICENSE) © 2026 Grayson Dyer
