# Contributing to Desktop Save States

Thanks for helping out! Bug reports, ideas and pull requests are all welcome.

## Reporting a bug

Use the [bug report form](https://github.com/Grayson-Dyer/desktop-savestate/issues/new/choose).
The most useful things to include:

- what you expected and what happened instead,
- the output of `savestate doctor`,
- the output of `savestate why`, run on the desktop where it happened,
- the last lines of `savestate log`,
- `savestate version`, `plasmashell --version` and `uname -r`.

If something is stuck, `savestate thaw-all` unfreezes everything right away.

## Project layout

| Path | What it is |
|---|---|
| `kwin/` | KWin script: reports windows/desktops over D-Bus, puts windows where they belong, registers Meta+K and the other keys |
| `plasmoid/` | The panel widget (QML; asks the service for its `Overview`) |
| `lib/savestate_daemon.py` | The background service (Python, D-Bus `local.savestate`); `lib/desktop-savestate-daemon` only starts it |
| `lib/savestate-sound` | Takes a frozen app's sound off the sound card and microphone, and puts it back |
| `lib/savestate-floorp-setup` | Per-desktop Floorp profile setup |
| `bin/savestate` | The command-line tool |
| `bin/savestate-floorp` | Launcher that opens the current desktop's Floorp |
| `systemd/`, `dbus/` | User service, D-Bus activation, and the message bus's open-files setting |
| `share/` | Default never-freeze list, settings and rules templates |
| `man/savestate.1` | The manual |
| `docs/` | How-it-works guide and FAQ |
| `tests/` | Unit tests, a KWin script simulation and command tests; then the real service: on a private D-Bus bus, with real cgroups, under real systemd (with a real Chrome), with a real PipeWire, and with the KWin script and the widget in real Plasma |
| `PKGBUILD`, `desktop-savestate.install`, `Makefile` | Arch packaging |

## Development

```sh
make test          # daemon tests + KWin script simulation (needs python3; node optional)
make integration   # the real service on private D-Bus sessions, real cgroups and sound (~3 min)
make plasma        # the widget and the KWin script in real Plasma, off-screen (CI runs it on Arch)
makepkg -si        # build and install your working copy as a package
savestate log      # watch the service while you try things
```

After installing a change, `savestate start` restarts the service and reloads the KWin
script.

### Guidelines

- **Safety first.** Never freeze a desktop component, and always unfreeze everything when the
  service stops. Tests cover both; keep them passing.
- **Shell:** must pass `shellcheck`. **Python:** standard library plus `dbus` and `gi` only.
- **Docs travel with features.** If behaviour changes, update `man/savestate.1`,
  `README.md` and the `[Unreleased]` section of `CHANGELOG.md` in the same pull request.
- Keep messages to users plain and friendly: say what happened and what to do.

## Releasing (maintainers)

1. Bump the version in `PKGBUILD` (`pkgver`), `bin/savestate` (`VERSION`),
   `lib/savestate_daemon.py` (`VERSION`), `kwin/metadata.json`, `plasmoid/metadata.json`,
   `tests/cli.sh` and the `.TH` line of `man/savestate.1`.
2. Move `[Unreleased]` entries in `CHANGELOG.md` under the new version and date.
3. Regenerate `.SRCINFO`: `makepkg --printsrcinfo > .SRCINFO`.
4. Commit and push, then publish the release: either push a tag
   (`git tag v1.2.3 && git push origin v1.2.3`) or, on GitHub, go to
   **Releases → Draft a new release**, type the new tag `v1.2.3`, target `main`, and publish.

Either way the release workflow builds the package and attaches it to the release with
checksums; if the release notes were left empty, they're filled in from the changelog.
