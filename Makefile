PREFIX  ?= /usr
DESTDIR ?=
PKG      = desktop-savestate
# The Python that runs the service (see systemd/desktop-savestate.service)
SERVICE_PYTHON ?= /usr/bin/python3

.PHONY: install uninstall test integration plasma

install:
	install -Dm755 bin/savestate                $(DESTDIR)$(PREFIX)/bin/savestate
	install -Dm755 bin/savestate-floorp         $(DESTDIR)$(PREFIX)/bin/savestate-floorp
	install -Dm755 lib/desktop-savestate-daemon $(DESTDIR)$(PREFIX)/lib/$(PKG)/desktop-savestate-daemon
	install -Dm644 lib/savestate_daemon.py      $(DESTDIR)$(PREFIX)/lib/$(PKG)/savestate_daemon.py
	$(SERVICE_PYTHON) -m compileall -q --invalidation-mode checked-hash -s "$(DESTDIR)" -p / $(DESTDIR)$(PREFIX)/lib/$(PKG)/savestate_daemon.py
	install -Dm755 lib/savestate-floorp-setup   $(DESTDIR)$(PREFIX)/lib/$(PKG)/savestate-floorp-setup
	install -Dm755 lib/savestate-trace          $(DESTDIR)$(PREFIX)/lib/$(PKG)/savestate-trace
	install -Dm755 lib/savestate-private        $(DESTDIR)$(PREFIX)/lib/$(PKG)/savestate-private
	install -Dm755 lib/savestate-sound          $(DESTDIR)$(PREFIX)/lib/$(PKG)/savestate-sound
	install -Dm644 kwin/metadata.json           $(DESTDIR)$(PREFIX)/share/kwin/scripts/$(PKG)/metadata.json
	install -Dm644 kwin/contents/code/main.js   $(DESTDIR)$(PREFIX)/share/kwin/scripts/$(PKG)/contents/code/main.js
	install -Dm644 systemd/$(PKG).service       $(DESTDIR)$(PREFIX)/lib/systemd/user/$(PKG).service
	install -Dm644 systemd/savestate.slice      $(DESTDIR)$(PREFIX)/lib/systemd/user/savestate.slice
	install -Dm644 dbus/local.savestate.service $(DESTDIR)$(PREFIX)/share/dbus-1/services/local.savestate.service
	install -Dm644 systemd/dbus-broker-room.conf $(DESTDIR)$(PREFIX)/lib/systemd/user/dbus-broker.service.d/desktop-savestate.conf
	install -Dm644 share/never-freeze.txt       $(DESTDIR)$(PREFIX)/share/$(PKG)/never-freeze.txt
	install -Dm644 share/settings.conf          $(DESTDIR)$(PREFIX)/share/$(PKG)/settings.conf
	install -Dm644 share/rules.txt              $(DESTDIR)$(PREFIX)/share/$(PKG)/rules.txt
	install -Dm644 plasmoid/metadata.json      $(DESTDIR)$(PREFIX)/share/plasma/plasmoids/local.savestate.widget/metadata.json
	install -Dm644 -t $(DESTDIR)$(PREFIX)/share/plasma/plasmoids/local.savestate.widget/contents/ui plasmoid/contents/ui/*
	install -Dm644 -t $(DESTDIR)$(PREFIX)/share/plasma/plasmoids/local.savestate.widget/contents/images plasmoid/contents/images/*
	install -Dm644 assets/logo.svg              $(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/desktop-savestate.svg
	install -Dm644 man/savestate.1              $(DESTDIR)$(PREFIX)/share/man/man1/savestate.1
	install -Dm644 completions/savestate.fish   $(DESTDIR)$(PREFIX)/share/fish/vendor_completions.d/savestate.fish
	install -Dm644 completions/savestate.bash   $(DESTDIR)$(PREFIX)/share/bash-completion/completions/savestate
	install -Dm644 README.md                    $(DESTDIR)$(PREFIX)/share/doc/$(PKG)/README.md
	install -Dm644 CHANGELOG.md                 $(DESTDIR)$(PREFIX)/share/doc/$(PKG)/CHANGELOG.md
	install -Dm644 docs/how-it-works.md         $(DESTDIR)$(PREFIX)/share/doc/$(PKG)/docs/how-it-works.md
	install -Dm644 docs/faq.md                  $(DESTDIR)$(PREFIX)/share/doc/$(PKG)/docs/faq.md
	install -Dm644 assets/lifecycle.svg         $(DESTDIR)$(PREFIX)/share/doc/$(PKG)/assets/lifecycle.svg
	install -Dm644 assets/logo.svg              $(DESTDIR)$(PREFIX)/share/doc/$(PKG)/assets/logo.svg
	install -Dm644 LICENSE                      $(DESTDIR)$(PREFIX)/share/licenses/$(PKG)/LICENSE

test:
	python3 tests/test_daemon.py
	python3 tests/test_trace.py
	tests/launcher.sh
	tests/floorp_setup.sh
	tests/cli.sh
	@if command -v node >/dev/null; then node tests/sim_kwin.js; else echo "(node not installed: skipped KWin script simulation)"; fi

# The real service on private D-Bus sessions (needs python-dbus, python-gobject, dbus).
# Each of the others skips without what it needs: cgroups it may make (real frozen apps),
# PipeWire and WirePlumber (their sound), dbus-broker (their messages)
integration:
	dbus-run-session -- tests/integration.sh
	dbus-run-session -- tests/real_apps.sh
	dbus-run-session -- tests/sound.sh
	tests/bus_watch.sh

# The panel widget and the KWin script in real Plasma: a widget viewer with no screen, and
# a KWin of their own on a virtual screen (needs plasma-sdk, kwin, plasma-desktop and Qt's
# qml tool; each skips without them). Neither touches your own desktop or settings.
plasma:
	tests/plasma_widget.sh
	tests/real_kwin.sh
	tests/real_service.sh
