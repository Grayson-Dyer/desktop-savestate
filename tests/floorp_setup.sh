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

setup() {   # setup [--relink|--undo] (with the fake KDE tools unless NOKDE=1)
  local path="$T/bin:$PATH"
  [[ "${NOKDE:-}" == 1 ]] && path="/usr/bin:/bin"
  env HOME="$T/home" PATH="$path" KCONFIG="$T/kconfig" SAVESTATE_DESKTOP_DIRS="$T/apps" \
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
out=$(setup --undo)
ok '[ "$(cat $LIST)" = "konsole" ] && [ ! -f "$MARKER" ]' "undo: floorp off the list, yours kept"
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

echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
