# Maintainer: Grayson Dyer <https://github.com/Grayson-Dyer>
pkgname=desktop-savestate
pkgver=1.6.0
pkgrel=1
pkgdesc="Freeze apps on KDE Plasma virtual desktops you aren't using; resume them exactly where they were"
arch=('any')
url="https://github.com/Grayson-Dyer/desktop-savestate"
license=('MIT')
depends=('python' 'python-dbus' 'python-gobject' 'systemd' 'kwin')
optdepends=('libnotify: heads-up when a desktop has no Floorp copy yet'
            'floorp: one browser copy per desktop (savestate floorp-setup)'
            'kservice: refresh the app menu after Floorp setup (kbuildsycoca6)'
            'xdg-utils: only for "savestate migrate" from the old script install'
            'kconfig: Floorp setup (Plasma and default-browser settings), "savestate migrate"'
            'pipewire: keep frozen apps from holding up other sound'
            'wireplumber: the same')
install=desktop-savestate.install
# Built straight from this folder: clone the repo, then run makepkg -si (or paru -Bi .)
source=()

check() {
  cd "$startdir"
  python3 tests/test_daemon.py > /dev/null
  python3 tests/test_trace.py > /dev/null
}

package() {
  cd "$startdir"
  make DESTDIR="$pkgdir" PREFIX=/usr install
}
