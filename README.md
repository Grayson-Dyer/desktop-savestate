# Desktop Save States

Turn every KDE Plasma virtual desktop into a **save slot**. Switch away from a desktop and
its apps pause: no CPU, no GPU work, frozen exactly where they were (mid-video, mid-game,
cursor in place). Switch back and they continue from that exact moment, instantly. Apps
that stay paused for a while also have their memory moved into compressed swap, so they
stop using your RAM.

Everything runs natively. There's no virtual machine and no performance cost for the apps
you're using. Pausing uses the Linux cgroup v2 freezer (the same thing as
`systemctl --user freeze`); nothing is ever killed or restarted.

Built for **KDE Plasma 6 on Wayland** with systemd (developed on CachyOS).

## Install

```sh
git clone https://github.com/Grayson-Dyer/desktop-savestate
cd desktop-savestate
makepkg -si          # or: paru -Bi .
```

It starts by itself right away and at every login. Check with `savestate start`.

**Coming from the old `install-desktop-savestate.sh` version?** Run this once after
installing (the full path matters, because the old copy in `~/.local/bin` would run
otherwise):

```sh
/usr/bin/savestate migrate
```

**Update:** `git pull`, then `makepkg -si` again.
**Remove:** `sudo pacman -Rns desktop-savestate`. Everything is unfrozen first; your Floorp
icon and links keep working.

## Documentation

```sh
man savestate        # the full manual
savestate help       # short command list
pacman -Qi desktop-savestate
```

## Commands

| Command | What it does |
|---|---|
| `savestate` | What's frozen, and how much memory it uses |
| `savestate why` | Why each app is (or isn't) frozen right now |
| `savestate pause` / `resume` | Turn freezing off / back on |
| `savestate thaw-all` | Emergency: unfreeze everything now |
| `savestate exclude` | Edit the never-freeze list |
| `savestate settings` | Freeze delay and swap timing |
| `savestate log` | Watch it work, live |
| `savestate start` | Start it now and check it's running |
| `savestate floorp-setup` / `floorp-undo` | One Floorp copy per desktop / back to one |
| `savestate migrate` | Switch from the old script install |
| **Meta+K** | Keep the focused app running on other desktops (toggle) |

## What gets frozen

An app is frozen only when **all** of these are true:

1. It has at least one window.
2. None of its windows (menus and popups included) is on your current desktop or pinned to all desktops.
3. It isn't on your never-freeze list and you haven't pressed Meta+K on it.
4. It isn't part of the desktop itself (Plasma, KWin, Xwayland, audio and portals are always protected).
5. You've been away from its desktop longer than 2 seconds.

Everything else keeps running. Background programs with no window are never frozen.

## Things to know

- **Per app, not per window.** A program and everything it started count as one. A
  script started in a terminal belongs to that terminal; Minecraft belongs to its launcher.
- **Browsers on several desktops:** one Floorp normally runs every Floorp window, so it
  can't be paused on just one desktop. `savestate floorp-setup` gives each desktop its own
  copy (Desktop 1 keeps your original; the others get exact copies).
- **Never frozen by default:** Vesktop/Discord (calls never drop), Steam (and the games
  it starts), Spotify, OBS, Konsole, Dolphin. Edit with `savestate exclude`.
- **Online games and servers** go silent while frozen; short trips lag, long ones
  usually disconnect you. Use Meta+K or `savestate pause` when that matters.
- **Wayland** pauses many games on hidden desktops by itself (they wait for a frame
  that's never drawn), independently of this tool.
- **Reboots:** frozen apps live in memory. Use `systemctl hibernate` to keep everything
  across a power-off.

See `man savestate` for details, game launch options, running servers so they never
freeze, settings, files and troubleshooting.

## How it works

- `kwin/`: a KWin script reports every window, its desktop and its type to the service,
  and registers the Meta+K shortcut.
- `lib/desktop-savestate-daemon`: a systemd user service (D-Bus `local.savestate`)
  that maps windows to their app's systemd scope under `app.slice`, freezes and thaws via
  `cgroup.freeze`, moves long-frozen memory to swap via `memory.reclaim`, and wakes a
  frozen app briefly when you launch it again.
- `bin/savestate`: the command-line tool. `bin/savestate-floorp` is the per-desktop
  Floorp launcher.

Run the tests with `make test`.

## License

MIT
