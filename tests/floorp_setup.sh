#!/bin/bash
# Tests for the Plasma side of lib/savestate-floorp-setup: "floorp" goes onto Plasma's
# Ignored applications (so Plasma doesn't restart every Floorp copy as Desktop 1's
# profile) and comes off again on undo, only if we put it there. Fake KDE tools.
# Run from anywhere: tests/floorp_setup.sh
set -u
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d)
mkdir -p "$T/bin" "$T/home/.config/desktop-savestate" "$T/apps"
printf '[Desktop Entry]\nName=Floorp\nExec=/usr/lib/floorp/floorp %%u\n' > "$T/apps/floorp.desktop"
: > "$T/home/.config/desktop-savestate/floorp.conf"

# kreadconfig6/kwriteconfig6 keep each value in a file named after file/group/key
cat > "$T/bin/kreadconfig6" <<'EOF'
#!/bin/bash
f=$2 g=$4 k=$6; cat "$KCONFIG/$f.$g.$k" 2>/dev/null; echo
EOF
cat > "$T/bin/kwriteconfig6" <<'EOF'
#!/bin/bash
f=$2 g=$4 k=$6; printf '%s' "$7" > "$KCONFIG/$f.$g.$k"
EOF
printf '#!/bin/sh\nexit 0\n' > "$T/bin/kbuildsycoca6"
chmod +x "$T/bin/"*
mkdir -p "$T/kconfig"
LIST="$T/kconfig/ksmserverrc.General.excludeApps"
MARKER="$T/home/.config/desktop-savestate/plasma-ignores-floorp"

setup() {   # setup [--relink|--undo] (with the fake KDE tools unless NOKDE=1; HOME=$SETUP_HOME)
  local path="$T/bin:$PATH"
  [[ "${NOKDE:-}" == 1 ]] && path="/usr/bin:/bin"
  env HOME="${SETUP_HOME:-$T/home}" PATH="$path" KCONFIG="$T/kconfig" SAVESTATE_DESKTOP_DIRS="$T/apps" \
    XDG_CONFIG_HOME= XDG_CONFIG_DIRS="$T/etc" XDG_DATA_HOME= XDG_DATA_DIRS="$T/share" \
    python3 lib/savestate-floorp-setup "$@" 2>&1
}
FAILS=0
ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }

# 1. Your own list is kept, floorp is added once
printf 'konsole' > "$LIST"
out=$(setup --relink)
ok '[ "$(cat $LIST)" = "konsole,floorp" ] && [ -f "$MARKER" ]' "floorp added to Plasma's Ignored applications"
ok '[[ "$out" == *"leaves Floorp to Desktop Save States"* ]]' "says so"
setup --relink >/dev/null
ok '[ "$(cat $LIST)" = "konsole,floorp" ]' "running it again changes nothing"
ok 'grep -q "X-DesktopSaveState=true" "$T/home/.local/share/applications/floorp.desktop"' "menu entry still relinked"
# 2. Undo takes it off again, keeping the rest
LATIN=$T/home/.local/share/applications/latin.desktop; printf '[Desktop Entry]\nName=Caf\351\n' > "$LATIN"
out=$(setup --undo)
ok '[ "$(cat $LIST)" = "konsole" ] && [ ! -f "$MARKER" ]' "undo: floorp off the list, yours kept"
ok '[ -e "$LATIN" ] && ! [ -e "${LATIN%/*}/floorp.desktop" ]' "  its menu entry gone, others left alone (also one that isn't UTF-8)"
ok '[[ "$out" == *"reopens Floorp again"* ]]' "undo says so"
# 3. Already on your list before: left alone, also on undo
: > "$T/home/.config/desktop-savestate/floorp.conf"
printf 'Floorp:kate' > "$LIST"
setup --relink >/dev/null
ok '[ "$(cat $LIST)" = "Floorp:kate" ] && [ ! -f "$MARKER" ]' "already listed by you: not touched"
setup --undo >/dev/null
ok '[ "$(cat $LIST)" = "Floorp:kate" ]' "undo leaves your own entry"
# 4. Empty list
: > "$T/home/.config/desktop-savestate/floorp.conf"; : > "$LIST"
setup --relink >/dev/null
ok '[ "$(cat $LIST)" = "floorp" ]' "empty list: just floorp"
setup --undo >/dev/null
ok '[ "$(cat $LIST)" = "" ]' "and empty again after undo"
# 5. No KDE config tools: explains what to do by hand, still relinks
: > "$T/home/.config/desktop-savestate/floorp.conf"
out=$(NOKDE=1 setup --relink); rc=$?
ok '[ $rc = 0 ] && [[ "$out" == *"Ignored applications"* ]]' "without kwriteconfig6: tells you what to add"

# 7. Links from other apps went to Desktop 1's Floorp: Floorp's own "Make default" entry
#    starts Floorp directly, and the old install left KDE's browser setting naming an
#    entry that's gone. Both now go through the launcher; another browser is left alone.
MA="$T/home/.config/mimeapps.list" KMA="$T/home/.config/kde-mimeapps.list"
BROWSER="$T/kconfig/kdeglobals.General.BrowserApplication"
printf '[Desktop Entry]\nName=Floorp\nExec=/usr/lib/floorp/floorp %%u\nNoDisplay=true\n' \
  > "$T/home/.local/share/applications/userapp-Floorp-JARVB3.desktop"
printf '%s\n' '[Default Applications]' 'x-scheme-handler/http=userapp-Floorp-JARVB3.desktop' \
  'x-scheme-handler/https=userapp-Floorp-JARVB3.desktop' 'text/html=userapp-Floorp-JARVB3.desktop' \
  'text/plain=org.kde.kate.desktop' '' '[Added Associations]' \
  'x-scheme-handler/https=userapp-Floorp-JARVB3.desktop;' > "$MA"
printf 'savestate-floorp.desktop' > "$BROWSER"
out=$(setup --check-links); rc=$?
ok '[ $rc = 1 ] && [[ "$out" == *"Desktop 1"*"savestate start"* ]]' "doctor's check: links skip the launcher"
out=$(setup --relink)
ok '[ "$(grep -c "=floorp.desktop$" "$MA")" = 3 ] && grep -qx "x-scheme-handler/https=floorp.desktop" "$MA"' \
   "links and web pages go to the launcher's menu entry"
ok 'grep -qx "text/plain=org.kde.kate.desktop" "$MA" && grep -qx "x-scheme-handler/https=userapp-Floorp-JARVB3.desktop;" "$MA" && ! grep -q xhtml "$MA"' \
   "the rest of your list is kept, nothing added"
ok '[ "$(cat "$BROWSER")" = floorp.desktop ]' "KDE's browser setting too (it named an entry that's gone)"
ok '[[ "$out" == *"open in the desktop you"*"again"* ]]' "says so"
out=$(setup --check-links); rc=$?
ok '[ $rc = 0 ] && [[ "$out" == *"Floorp of the desktop you"* ]]' "doctor's check: fine now"
cp "$MA" "$T/ma.before"; out=$(setup --relink)
ok 'cmp -s "$MA" "$T/ma.before" && [[ "$out" == *"Links from other apps open in the Floorp of the desktop"* ]]' \
   "running it again changes nothing"
printf '[Default Applications]\nx-scheme-handler/https=userapp-Floorp-JARVB3.desktop\n' > "$KMA"
setup --relink >/dev/null
ok 'grep -qx "x-scheme-handler/https=floorp.desktop" "$KMA" && cmp -s "$MA" "$T/ma.before"' \
   "KDE's own list (read first) is fixed where it says so"
rm -f "$KMA"
printf '[Desktop Entry]\nName=Chromium\nExec=/usr/bin/chromium %%U\n' > "$T/apps/chromium.desktop"
printf '[Default Applications]\nx-scheme-handler/https=chromium.desktop\n' > "$MA"; printf 'chromium.desktop' > "$BROWSER"
out=$(setup --relink)
ok 'grep -qx "x-scheme-handler/https=chromium.desktop" "$MA" && [ "$(cat "$BROWSER")" = chromium.desktop ]' \
   "another default browser is your choice: left alone"
ok '[[ "$out" == *"open in Chromium"* ]]' "and named"
out=$(setup --check-links); rc=$?
ok '[ $rc = 2 ] && [[ "$out" == *Chromium* ]]' "doctor's check: another browser"
printf '[Default Applications]\nx-scheme-handler/https=floorp.desktop\n' > "$MA"; printf 'savestate-floorp.desktop' > "$BROWSER"
out=$(setup --check-links); rc=$?
ok '[ $rc = 0 ]' "doctor's check: KDE's browser setting naming an entry that's gone is harmless (KDE uses the default)"
setup --relink >/dev/null
ok '[ "$(cat "$BROWSER")" = floorp.desktop ]' "  but it's tidied up"
printf '[Default Applications]\nx-scheme-handler/https=savestate-floorp.desktop\n' > "$MA"; printf '!floorp --new-tab' > "$BROWSER"
out=$(setup --check-links); rc=$?
ok '[ $rc = 1 ] && [[ "$out" == *"KDE"*"!floorp --new-tab, starts Floorp without the launcher"* ]]' \
   "doctor's check: a browser command that runs Floorp itself"
setup --relink >/dev/null
ok 'grep -qx "x-scheme-handler/https=floorp.desktop" "$MA" && [ "$(cat "$BROWSER")" = floorp.desktop ]' \
   "a default that's gone and a Floorp command: both fixed"
rm -f "$T/apps/chromium.desktop" "$MA" "$BROWSER"

# 6. The whole setup: a copy of your profile for Desktops 2-4 (KWin unknown: 4 desktops),
#    signed out of Sync, reopening its tabs, registered with Floorp
printf '#!/bin/sh\nexit 0\n' > "$T/bin/floorp"; printf '#!/bin/sh\nexit 1\n' > "$T/bin/busctl"
chmod +x "$T/bin/floorp" "$T/bin/busctl"
make_floorp() {   # make_floorp HOME MiB: a Floorp install with one profile of about MiB
  local p="$1/.floorp/abc.default-release"
  mkdir -p "$p" "$1/.config/desktop-savestate"
  printf '[Install4F96D1932A9F858E]\nDefault=abc.default-release\n\n[Profile0]\nName=default-release\nIsRelative=1\nPath=abc.default-release\nDefault=1\n\n[General]\nStartWithLastProfile=1\nVersion=2\n' > "$1/.floorp/profiles.ini"
  head -c $(( $2 << 20 )) /dev/urandom > "$p/places.sqlite"
  printf 'user_pref("browser.tabs.x", 1);\nuser_pref("services.sync.username", "me");\n' > "$p/prefs.js"
  echo '{}' > "$p/signedInUser.json"; : > "$p/.parentlock"; ln -s "127.0.0.1:+1" "$p/lock"
}
check_copies() {   # check_copies HOME
  local f="$1/.floorp" k all=1
  for k in 2 3 4; do
    cmp -s "$f/abc.default-release/places.sqlite" "$f/savestate-profiles/desktop-$k/places.sqlite" || all=0
    [ -e "$f/savestate-profiles/desktop-$k/signedInUser.json" ] && all=0
    grep -q "services.sync" "$f/savestate-profiles/desktop-$k/prefs.js" && all=0
    grep -q 'browser.startup.page", 3' "$f/savestate-profiles/desktop-$k/user.js" || all=0
    grep -q "^Name=desktop-$k$" "$f/profiles.ini" || all=0
  done
  [ "$all" = 1 ] && [ -e "$f/abc.default-release/signedInUser.json" ] && grep -q services.sync "$f/abc.default-release/prefs.js"
}
H="$T/full"; make_floorp "$H" 4
out=$(SETUP_HOME="$H" setup); rc=$?
ok '[ $rc = 0 ] && check_copies "$H"' "full setup: 3 copies, signed out of Sync, reopening tabs, registered; yours untouched"
ok 'grep -q "^FLOORP_MAIN_DIR=.*abc.default-release" "$H/.config/desktop-savestate/floorp.conf"' "floorp.conf written"
# On btrfs (CachyOS's default) the copies are reflinks: instant and no extra space.
# Give a folder on btrfs to check that: BTRFS_DIR=/mnt/somewhere tests/floorp_setup.sh
if [ -n "${BTRFS_DIR:-}" ]; then
  H=$(mktemp -d -p "$BTRFS_DIR"); make_floorp "$H" 24; sync
  before=$(df --output=used -B1 "$H" | tail -1)
  out=$(SETUP_HOME="$H" setup); rc=$?; sync
  used=$(( ($(df --output=used -B1 "$H" | tail -1) - before) >> 20 ))
  ok '[ $rc = 0 ] && check_copies "$H"' "btrfs: same result"
  ok '[ "$used" -lt 8 ] && [[ "$out" == *"as reflinks"* ]]' "btrfs: 4 copies of a 24 MiB profile took ${used} MiB (reflinks)"
  rm -rf "$H"
fi

echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
