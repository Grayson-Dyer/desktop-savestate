#!/bin/bash
# Tests for bin/savestate-floorp (the per-desktop Floorp launcher), with fake busctl,
# systemd-run and floorp. Run from anywhere: tests/launcher.sh
set -u
cd "$(dirname "$0")/.." || exit 1
T=$(mktemp -d)
mkdir -p "$T/bin" "$T/home/.config/desktop-savestate" "$T/main" "$T/savestate-profiles/desktop-"{2,3,4}
printf "FLOORP_CMD=(floorp)\nFLOORP_ROOT='%s'\nFLOORP_MAIN_NAME='main'\nFLOORP_MAIN_DIR='%s/main'\n" \
  "$T" "$T" > "$T/home/.config/desktop-savestate/floorp.conf"

# Fake KWin desktops (CUR = current desktop id) and the service's restore answer (CLAIM)
# (like the real busctl: one line per property asked for; every call is logged)
cat > "$T/bin/busctl" <<'EOF'
#!/bin/bash
echo "$*" >> "$BUSCTL_LOG"
case "$*" in
  *FloorpRestoreNext*) echo "s \"${CLAIM:-}\""; exit 0 ;;
esac
for prop in "$@"; do
  case "$prop" in
    current)  echo "s \"$CUR\"" ;;
    desktops) echo 'a(uss) 4 0 "id1" "Desktop 1" 1 "id2" "Desktop 2" 2 "id3" "Desktop 3" 3 "id4" "Desktop 4"' ;;
  esac
done
EOF
# systemd-run stands in for Floorp starting: show its arguments and focus permission
printf '#!/bin/bash\nshift 7\necho "token=${XDG_ACTIVATION_TOKEN:-none} $* launcher=${MOZ_APP_LAUNCHER:-none}"\n' \
  > "$T/bin/systemd-run"
printf '#!/bin/sh\nexit 0\n' > "$T/bin/floorp"
chmod +x "$T/bin/"*

launch() {   # launch [VAR=value ...] -- [floorp args...]
  local -a envs=()
  while [[ $# -gt 0 && "$1" != -- ]]; do envs+=("$1"); shift; done
  shift
  env -u MOZ_APP_LAUNCHER HOME="$T/home" PATH="$T/bin:$PATH" XDG_ACTIVATION_TOKEN=tok123 BUSCTL_LOG="$T/busctl.log" \
    "${envs[@]}" bash bin/savestate-floorp "$@" 2>&1
}
FAILS=0
ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS+1)); fi; }
lines() { grep -c 'browser.startup.page' "$1" 2>/dev/null || echo 0; }

# 1. Plasma reopens Floorp after login: the service hands out copy 2
out=$(launch CUR=id1 CLAIM=2 --)
ok '[[ "$out" == *"-P desktop-2"* ]]' "restore launch opens the copy the service hands out"
ok '[[ "$out" == token=none* ]]' "restore launch can't take focus (no desktop jump)"
ok '[ "$(lines $T/savestate-profiles/desktop-2/user.js)" = 1 ]' "copy now reopens its tabs (user.js)"
# 2. The service relaunches a copy Plasma didn't reopen
out=$(launch CUR=id1 SAVESTATE_FLOORP_DESKTOP=4 --)
ok '[[ "$out" == *"-P desktop-4"* && "$out" == token=none* ]]' "relaunched copy: right profile, no focus"
# 3. You open Floorp on Desktop 3 (no restore going on): normal, keeps focus
out=$(launch CUR=id3 CLAIM= --)
ok '[[ "$out" == *"-P desktop-3"* && "$out" == token=tok123* ]]' "your own launch keeps focus"
ok '[ "$(lines $T/savestate-profiles/desktop-3/user.js)" = 1 ]' "every copy reopens its tabs"
# 4. Desktop 1 is your own profile: never touched
out=$(launch CUR=id1 CLAIM= --)
ok '[[ "$out" == *"-P main"* ]] && [ ! -e $T/main/user.js ]' "your main profile is left alone"
# 5. A link opens in the current desktop's copy, with focus, and never asks for a restore
: > "$T/busctl.log"
out=$(launch CUR=id2 CLAIM=4 -- https://example.com)
ok '[[ "$out" == *"-P desktop-2"* && "$out" == *"https://example.com"* && "$out" == token=tok123* ]]' \
   "links open in this desktop's copy (no restore hand-out)"
ok '[ "$(grep -c . "$T/busctl.log")" = 1 ] && grep -q " current desktops$" "$T/busctl.log"' \
   "a link asks KWin once (both properties in one call)"
# 6. Your own startup page in a copy is respected; nothing is added twice
printf 'user_pref("browser.startup.page", 1);\n' > "$T/savestate-profiles/desktop-4/user.js"
launch CUR=id4 CLAIM= -- >/dev/null; launch CUR=id2 CLAIM= -- >/dev/null
ok 'grep -q "page\", 1)" $T/savestate-profiles/desktop-4/user.js && [ "$(lines $T/savestate-profiles/desktop-4/user.js)" = 1 ]' \
   "your own startup page wins"
ok '[ "$(lines $T/savestate-profiles/desktop-2/user.js)" = 1 ]' "never added twice"
printf 'user_pref("browser.startup.page", 0);' > "$T/savestate-profiles/desktop-3/user.js"   # no newline at the end
launch CUR=id3 CLAIM= -- >/dev/null
ok '[ "$(lines $T/savestate-profiles/desktop-3/user.js)" = 1 ]' "found on a last line without a newline too"
# 7. After login Desktop 1's own profile is reopened too: in the background, settings untouched
out=$(launch CUR=id3 CLAIM=1 --)
ok '[[ "$out" == *"-P main"* && "$out" == token=none* ]] && [ ! -e $T/main/user.js ]' \
   "Desktop 1's Floorp reopened after login: background, your settings untouched"
# 8. Reopened after login: Floorp resumes the session it saved at logout (its one-time
#    flag, as when Plasma restarted it); your other settings and normal launches untouched
prefs() { printf '%s\n' '// Mozilla User Preferences' \
  'user_pref("browser.sessionstore.resume_session_once", false);' \
  'user_pref("browser.sessionstore.resuming_after_os_restart", true);' \
  'user_pref("browser.startup.page", 1);' > "$T/main/prefs.js"; }
prefs; launch CUR=id1 CLAIM= -- >/dev/null
ok 'grep -q "resuming_after_os_restart\", true" $T/main/prefs.js' "your own launch: prefs untouched"
launch CUR=id1 CLAIM=1 -- >/dev/null
ok 'grep -q "resume_session_once\", true" $T/main/prefs.js && ! grep -q "resuming_after_os_restart" $T/main/prefs.js' \
   "reopened after login: resumes its session once"
ok '[ "$(grep -c resume_session_once $T/main/prefs.js)" = 1 ] && grep -q "startup.page\", 1" $T/main/prefs.js' \
   "one flag line, your startup page kept"
prefs; /usr/bin/python3 -c 'import fcntl,sys,time; f=open(sys.argv[1],"a"); fcntl.lockf(f,fcntl.LOCK_EX); time.sleep(2)' \
  "$T/main/.parentlock" & LOCKER=$!; sleep 0.5
launch CUR=id1 CLAIM=1 -- >/dev/null; wait $LOCKER
ok 'grep -q "resuming_after_os_restart\", true" $T/main/prefs.js' "already running: its files are left alone"
# 9. A copy that doesn't exist yet falls back to your main profile
mv "$T/savestate-profiles/desktop-3" "$T/gone"
out=$(launch CUR=id3 CLAIM= --)
ok '[[ "$out" == *"-P main"* ]]' "missing copy: opens your main profile"
# 10. Turned off ('savestate off'): plain Floorp, and nobody is asked anything
printf '#!/bin/sh\necho "plain floorp $*"\n' > "$T/bin/floorp"
touch "$T/home/.config/desktop-savestate/off"; : > "$T/busctl.log"
out=$(launch CUR=id2 CLAIM=4 -- https://example.com)
ok '[ "$out" = "plain floorp https://example.com" ]' "turned off: plain Floorp with your link, no profile picked"
ok '[ ! -s "$T/busctl.log" ]' "turned off: neither the service nor KWin is asked"
rm -f "$T/home/.config/desktop-savestate/off"
# 11. Floorp is told the menu entries' launcher started it, so links through that entry
#     count as Floorp being the default browser and its "Make default" button picks that
#     entry (instead of making one that skips the launcher and opens Desktop 1's Floorp)
out=$(launch CUR=id2 CLAIM= --)
ok '[[ "$out" == *" launcher=none" ]]' "no menu entries of ours yet: Floorp isn't told any launcher"
L="$T/home/.local/share/desktop-savestate/floorp-launch"
mkdir -p "${L%/*}"; printf '#!/bin/sh\n' > "$L"; chmod +x "$L"
out=$(launch CUR=id2 CLAIM= -- https://example.com)
ok '[[ "$out" == *"-P desktop-2"*"https://example.com launcher=$L" ]]' "Floorp is told the menu entries' launcher started it"
out=$(launch CUR=id1 CLAIM=1 --)
ok '[[ "$out" == *"-P main"*" launcher=$L" ]]' "also when reopened after login"
printf '#!/bin/sh\necho "plain floorp launcher=${MOZ_APP_LAUNCHER:-none}"\n' > "$T/bin/floorp"
touch "$T/home/.config/desktop-savestate/off"
out=$(launch CUR=id2 CLAIM= --)
ok '[ "$out" = "plain floorp launcher=$L" ]' "turned off too (the menu entries still go through the launcher)"
rm -f "$T/home/.config/desktop-savestate/off"
sed -i 's/^FLOORP_CMD=.*/FLOORP_CMD=(flatpak run one.ablaze.floorp)/' "$T/home/.config/desktop-savestate/floorp.conf"
out=$(launch CUR=id2 CLAIM= --)
ok '[[ "$out" == *"flatpak run one.ablaze.floorp -P desktop-2"*" launcher=none" ]]' "not the flatpak (it can't see these menu entries)"

echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
