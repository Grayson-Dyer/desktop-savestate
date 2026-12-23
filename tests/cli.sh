#!/bin/bash
# The savestate command's own logic, no service needed: editing rules.txt (what the
# panel widget does) and the status lines.
cd "$(dirname "$0")/.." || exit 1
FAILS=0
ok() { if eval "$1"; then echo "  ok    $2"; else echo "  FAIL  $2"; FAILS=$((FAILS + 1)); fi; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/home" "$T/bin" "$T/slice"
cat > "$T/bin/busctl" <<'EOS'
#!/bin/bash
[ -e "$SERVICE_DOWN" ] && exit 1
echo "$*" >> "$CALLS"
case "$*" in
  *SwapStatus*) echo 's "frozen apps move to swap when free RAM drops below 8.0 GiB (25%, 50% while a fullscreen window is on screen); 14.2 GiB free now"' ;;
  *SetPaused*) echo 's "{}"' ;;
  *) exit 1 ;;
esac
EOS
printf '#!/bin/sh\necho active\n' > "$T/bin/systemctl"
chmod +x "$T/bin/busctl" "$T/bin/systemctl"
ss() { env HOME="$T/home" PATH="$T/bin:$PATH" SAVESTATE_APP_SLICE="$T/slice" SAVESTATE_DATA_DIR="$PWD/share" \
         SERVICE_DOWN="$T/down" CALLS="$T/calls" bash bin/savestate "$@" 2>&1; }
R="$T/home/.config/desktop-savestate/rules.txt"
rules() { grep -v '^#' "$R" | grep -v '^$'; }       # the rules, without the template's comments

# 1. add: a new file starts from the commented template, one line per app
ss rule add Code keep-in-ram
ok 'grep -q "^# Desktop Save States: rules for single apps" "$R" && [ "$(rules)" = "code keep-in-ram" ]' \
   "add: from the template, the rule in lowercase"
ss rule add code freeze-after=5m
ok '[ "$(rules)" = "code keep-in-ram freeze-after=5m" ]' "add: a second setting goes on the same line"
ss rule add code freeze-after=30s
ok '[ "$(rules)" = "code keep-in-ram freeze-after=30s" ]' "add: replaces a setting of the same kind"
ss rule add floorp-desktop-2 swap-first
ok '[ "$(rules | tail -1)" = "floorp-desktop-2 swap-first" ]' "add: another app gets its own line"
# 2. remove: just that setting; a line left with nothing goes; your comments stay
printf 'vesktop freeze-after=5m  # rings while I play\n' >> "$R"
ss rule remove code keep-in-ram
ok '[ "$(rules | head -1)" = "code freeze-after=30s" ]' "remove: only that setting"
ss rule remove code freeze-after
ok '! rules | grep -q "^code"' "remove: by kind (no time needed); the empty line goes"
ss rule add vesktop keep-in-ram
ok 'grep -q "^vesktop freeze-after=5m keep-in-ram  # rings while I play$" "$R"' "a comment at the end of a line stays"
ss rule add other never-swap; ss rule remove other keep-in-ram
ok '! rules | grep -q "^other"' "never-swap and keep-in-ram are the same setting"
ok 'grep -q "^# code        keep-in-ram" "$R"' "the template's examples stay comments"
# 3. bad input changes nothing
before=$(cat "$R")
out=$(ss rule add code keep-in-rm); rc=$?
ok '[ $rc = 1 ] && [[ "$out" == *usage* ]] && [ "$(cat "$R")" = "$before" ]' "unknown setting: refused"
out=$(ss rule add "a b" swap-first); rc=$?
ok '[ $rc = 1 ] && [ "$(cat "$R")" = "$before" ]' "odd app name: refused"
out=$(ss rule add code swap-after); rc=$?
ok '[ $rc = 1 ]' "add: swap-after needs a time"
out=$(ss rule frob code swap-first); rc=$?
ok '[ $rc = 1 ] && [ "$(cat "$R")" = "$before" ]' "unknown action: refused"
ok '[ -z "$(find "$T/home" -name "rules.txt.*")" ]' "no temporary files left behind"
# 3b. apps on several desktops, and minimized ones
ss rule add claude all-desktops; ss rule add claude freeze-minimized
ok 'rules | grep -qx "claude all-desktops freeze-minimized"' "all-desktops and freeze-minimized: side by side"
ss rule add claude desktops=1,3
ok 'rules | grep -qx "claude freeze-minimized desktops=1,3"' "desktops= takes the place of all-desktops"
ss rule add claude desktops=Work,2; ss rule remove claude freeze-minimized
ok 'rules | grep -qx "claude desktops=work,2"' "  names too"
ss rule remove claude all-desktops
ok '! rules | grep -q "^claude"' "  and either word takes it away"
out=$(ss rule add claude desktops); rc=$?
ok '[ $rc = 1 ] && [[ "$out" == *"all-desktops, desktops=1,3, freeze-minimized"* ]]' "add: desktops needs some; the usage names them all"
ss rule add claude 'desktops=1 # x'; ok '! rules | grep -q "^claude"' "  (nothing slips into the file that way)"
: > "$T/calls"; ss rule add code keep-in-ram
ok 'grep -q "local.savestate RulesChanged" "$T/calls"' "the service is told, so it takes effect at once"
: > "$T/calls"; SAVESTATE_FROM_SERVICE=1 ss rule remove code keep-in-ram
ok '[ ! -s "$T/calls" ]' "  (not when it was the service that asked)"
mkdir -p "$T/dotfiles"; mv "$R" "$T/dotfiles/rules.txt"; ln -s "$T/dotfiles/rules.txt" "$R"; chmod 640 "$T/dotfiles/rules.txt"
ss rule add linked swap-first
ok '[ -L "$R" ] && grep -qx "linked swap-first" "$T/dotfiles/rules.txt" && [ "$(stat -c %a "$T/dotfiles/rules.txt")" = 640 ]' \
   "a rules.txt that's a link stays one, with its permissions"
ss rule remove linked swap-first
printf '#!/bin/sh\necho "$@" > "%s/edited"\n' "$T" > "$T/bin/my editor"; chmod +x "$T/bin/my editor"
printf '#!/bin/sh\necho "$@" > "%s/edited"\n' "$T" > "$T/bin/myedit"; chmod +x "$T/bin/myedit"
EDITOR="myedit --wait -n" ss rules > /dev/null
ok '[ "$(cat "$T/edited")" = "--wait -n $R" ]' "an \$EDITOR with arguments works"
EDITOR="'my editor' -x" ss exclude > /dev/null
ok '[ "$(cat "$T/edited")" = "-x $T/home/.config/desktop-savestate/never-freeze.txt" ]' "  and one with a space in its name"
# 4. status says when frozen apps move to swap (and nothing when the service isn't running)
out=$(ss status)
ok '[[ "$out" == *"Frozen apps move to swap when free RAM drops below 8.0 GiB (25%, 50% while a fullscreen window is on screen); 14.2 GiB free now"* ]]' \
   "status: when frozen apps move to swap"
touch "$T/down"; out=$(ss status)
ok '[[ "$out" != *"move to swap"* && "$out" == *"FROZEN APP"* ]]' "status: service not running, the rest still shows"
for a in 'app-visual\x2dstudio\x2dcode@1.service' app-awake-1.scope; do
  mkdir -p "$T/slice/$a"; echo $((300 << 20)) > "$T/slice/$a/memory.current"; echo 0 > "$T/slice/$a/memory.swap.current"
done
printf 'populated 1\nfrozen 1\n' > "$T/slice/app-visual\x2dstudio\x2dcode@1.service/cgroup.events"; echo 1 > "$T/slice/app-visual\x2dstudio\x2dcode@1.service/cgroup.freeze"
printf 'populated 1\nfrozen 0\n' > "$T/slice/app-awake-1.scope/cgroup.events"; echo 0 > "$T/slice/app-awake-1.scope/cgroup.freeze"
out=$(ss status)
ok '[[ "$out" == *"app-visual-studio-code@1.service "*"300 MiB"* && "$out" != *awake* ]]' "status: a frozen app, its name as you'd write it"
# 4a. thaw-all: only what's frozen is written to; sound that was taken off the sound card
# goes back (here a stand-in notes it), with the service dead or alive
mkdir -p "$T/lib" "$T/run/desktop-savestate-sound"; : > "$T/run/desktop-savestate-sound/app-game-1.scope"
printf '#!/bin/sh\necho "$@" > "%s/sound"\n' "$T" > "$T/lib/savestate-sound"; chmod +x "$T/lib/savestate-sound"
touch -d '2020-01-01' "$T/slice/app-awake-1.scope/cgroup.freeze"
XDG_RUNTIME_DIR="$T/run" SAVESTATE_LIBDIR="$T/lib" ss thaw-all > /dev/null
ok '[ "$(cat "$T/slice/app-visual\x2dstudio\x2dcode@1.service/cgroup.freeze")" = 0 ]' "thaw-all: without the service, everything's unfrozen"
ok '[ "$(date -r "$T/slice/app-awake-1.scope/cgroup.freeze" +%Y)" = 2020 ]' "  and what wasn't frozen isn't touched"
ok '[ "$(cat "$T/sound")" = "back $T/run/desktop-savestate-sound/app-game-1.scope" ]' "  sound goes back to the sound card"
rm -rf "$T/slice"/app-visual* "$T/slice/app-awake-1.scope"
# 4b. pause and resume: the service is told, so it (and the panel widget) acts at once
rm -f "$T/down"; : > "$T/calls"; P="$T/home/.config/desktop-savestate/paused"
out=$(ss pause)
ok '[ -e "$P" ] && grep -q "SetPaused b true" "$T/calls" && [[ "$out" == "Paused: everything unfrozen"* ]]' \
   "pause: its file, and the service told"
out=$(ss resume)
ok '[ ! -e "$P" ] && grep -q "SetPaused b false" "$T/calls" && [ "$out" = "Resumed: apps on other desktops freeze again." ]' \
   "resume: apps freeze again right away"
touch "$T/down"; out=$(ss resume)
ok '[[ "$out" == *"once the service runs"* ]]' "resume with the service down: says when it takes effect"
# 5. trace: records (here for 3 s, without a service, PipeWire or a working ping) and
# writes its report into the home folder
rm -f "$T/down"; mkdir -p "$T/slice/app-test-1.scope"; printf 'populated 1\nfrozen 0\n' > "$T/slice/app-test-1.scope/cgroup.events"
out=$(SAVESTATE_LIBDIR="$PWD/lib" SAVESTATE_TRACE_MAX=3 SAVESTATE_TRACE_DIR="$T/home" ss trace < /dev/null); rc=$?
report=$(find "$T/home" -maxdepth 1 -name "savestate-trace-*.txt" | head -1)
ok '[ $rc = 0 ] && [ -n "$report" ] && grep -q "^WHAT HAPPENED" "$report" && grep -q "desktop-savestate 1\.6\.0" "$report"' \
   "trace: records, stops after its time, writes the report"
ok '[[ "$out" == *"Full report: $report"* && "$out" == *"WHAT IT POINTS TO"* ]]' "trace: shows the summary and where the report is"

# 6. off and on. Fakes that remember: systemd (a unit's mask and state), KWin (its settings
# file and whether the script is loaded), plus a frozen app and a swap helper's name
F="$T/fake"; mkdir -p "$F/bin" "$T/slice/app-game-1.scope"
printf 'populated 1\nfrozen 1\n' > "$T/slice/app-game-1.scope/cgroup.events"
echo 1 > "$T/slice/app-game-1.scope/cgroup.freeze"
echo active > "$F/state"; echo enabled > "$F/enabled"; echo true > "$F/loaded"
cat > "$F/bin/systemctl" <<'EOS'
#!/bin/bash
echo "systemctl $*" >> "$FAKE/calls"
case "$*" in
  *"mask --now"*) echo masked > "$FAKE/enabled"; echo inactive > "$FAKE/state"
    mkdir -p "$HOME/.config/systemd/user"           # (as systemd masks: a link to /dev/null)
    ln -sf /dev/null "$HOME/.config/systemd/user/desktop-savestate.service" ;;
  *unmask*) echo enabled > "$FAKE/enabled"; rm -f "$HOME/.config/systemd/user/desktop-savestate.service" ;;
  *restart*) [ "$(cat "$FAKE/enabled")" = masked ] && exit 1; echo active > "$FAKE/state" ;;
  *is-enabled*) cat "$FAKE/enabled" ;;
  *is-active*) cat "$FAKE/state"; [ "$(cat "$FAKE/state")" = active ] ;;
  *show*) echo 0 ;;
esac
exit 0
EOS
cat > "$F/bin/busctl" <<'EOS'
#!/bin/bash
echo "busctl $*" >> "$FAKE/calls"
case "$*" in
  *unloadScript*) echo false > "$FAKE/loaded"; echo "b true" ;;
  *"Scripting start"*)
    grep -q '^desktop-savestateEnabled=false' "$FAKE/kwinrc" 2>/dev/null || echo true > "$FAKE/loaded" ;;
  *isScriptLoaded*) echo "b $(cat "$FAKE/loaded")" ;;
  *) exit 1 ;;
esac
EOS
cat > "$F/bin/kwriteconfig6" <<'EOS'
#!/bin/bash
echo "kwriteconfig6 $*" >> "$FAKE/calls"
sed -i "/^$6=/d" "$FAKE/kwinrc" 2>/dev/null; echo "$6=$7" >> "$FAKE/kwinrc"
EOS
cat > "$F/bin/kreadconfig6" <<'EOS'
#!/bin/bash
sed -n "s/^$6=//p" "$FAKE/kwinrc" 2>/dev/null
EOS
printf '#!/bin/sh\nexit 1\n' > "$F/bin/pgrep"; printf '#!/bin/sh\nexit 0\n' > "$F/bin/pkill"
printf '#!/bin/sh\necho "nano $*" >> "$FAKE/calls"\n' > "$F/bin/nano"
chmod +x "$F"/bin/*
sf() { env HOME="$T/home" PATH="$F/bin:$PATH" FAKE="$F" EDITOR=nano SAVESTATE_APP_SLICE="$T/slice" \
         SAVESTATE_DATA_DIR="$PWD/share" SAVESTATE_LIBDIR="$PWD/lib" bash bin/savestate "$@" 2>&1; }
OVR="$T/home/.config/systemd/user/dbus-broker.service.d/desktop-savestate.conf"
out=$(sf off); rc=$?; out=$(printf '%s' "$out" | sed 's/\x1b\[[0-9;]*m//g')    # (without the colours)
ok '[ $rc = 0 ] && [ -e "$T/home/.config/desktop-savestate/off" ]' "off: turns it off, and says so in its file"
ok 'grep -q "systemctl --user mask --now desktop-savestate.service" "$F/calls" && [ "$(cat "$F/state")" = inactive ]' \
   "off: the service is stopped and masked (nothing can start it)"
ok 'grep -q "^desktop-savestateEnabled=false" "$F/kwinrc" && [ "$(cat "$F/loaded")" = false ]' \
   "off: the KWin script is unloaded and off in KWin's settings"
ok '[ "$(cat "$T/slice/app-game-1.scope/cgroup.freeze")" = 0 ]' "off: nothing stays frozen"
ok 'grep -q "^# Desktop Save States is turned off" "$OVR"' "off: the message-bus setting is overridden"
ok '[[ "$out" == *"✓ service"*"✓ KWin script"*"✓ programs"*"✓ message bus"* && "$out" != *"✗"* ]]' \
   "off: checks each part and shows it's off"
printf 'populated 1\nfrozen 0\n' > "$T/slice/app-game-1.scope/cgroup.events"
out=$(sf doctor)
ok '[[ "$out" == *"Turned off with '"'"'savestate off'"'"' on 20"*"Everything of it is off"* ]]' "doctor: checks the off state"
out=$(sf status)
ok '[[ "$out" == *"State: OFF"*"savestate on"* ]]' "status: says it's off"
ok '[[ "$out" != *"Old home-folder install"* ]]' "  and its mask isn't taken for an old install"
out=$(sf migrate)
ok '[[ "$out" == *"No old home-folder install"* ]] && [ "$(readlink "$T/home/.config/systemd/user/desktop-savestate.service")" = /dev/null ]' \
   "migrate while off: nothing to migrate, the mask stays"
: > "$F/calls"
for c in start pause resume why layout; do
  out=$(sf "$c"); rc=$?
  ok '[ $rc = 1 ] && [[ "$out" == *"turned off"*"savestate on"* ]] && ! grep -q "restart\|Scripting start" "$F/calls"' \
     "$c: refused while off, nothing started"
done
out=$(sf settings)
ok '[[ "$out" == *"once it'"'"'s back on"* ]] && ! grep -q restart "$F/calls"' "settings: saved, the service isn't restarted while off"
out=$(sf off)
ok '[[ "$out" != *"✗"* ]] && [ "$(grep -c "^desktop-savestateEnabled" "$F/kwinrc")" = 1 ]' "off twice: still fine"
out=$(sf on); rc=$?
ok '[ $rc = 0 ] && [ ! -e "$T/home/.config/desktop-savestate/off" ] && [ ! -e "$OVR" ]' \
   "on: its file and the message-bus override are gone"
ok '[[ "$out" != *"Old home-folder install"* ]]' "on: no false warning about an old install"
ok '[ "$(cat "$F/enabled")" = enabled ] && [ "$(cat "$F/state")" = active ] && grep -q "^desktop-savestateEnabled=true" "$F/kwinrc"' \
   "on: unmasked, started, and on in KWin's settings"
ok '[ "$(cat "$F/loaded")" = true ] && [[ "$out" == *"✓ background service running"*"✓ KWin script loaded"* ]]' \
   "on: the KWin script is loaded again"
out=$(sf status)
ok '[[ "$out" != *"OFF"* ]]' "status: on again"

# 7. private desktops: KWin's desktops, its settings, its shortcuts and the service, faked
P="$T/priv"; mkdir -p "$P/bin"; : > "$P/calls"; : > "$P/kwinrc"; echo false > "$P/shown"
cat > "$P/bin/busctl" <<'EOS'
#!/bin/bash
echo "busctl $*" >> "$FAKE/calls"
case "$*" in
  *"get-property org.kde.KWin /VirtualDesktopManager"*desktops)
    echo '{"type":"a(uss)","data":[[0,"id-1","Desktop 1"],[1,"id-2","Desktop 2"],[2,"id-3","Work"]]}' ;;
  *"get-property org.kde.KWin /VirtualDesktopManager"*current) echo '{"type":"s","data":"id-2"}' ;;
  *reconfigure*) : ;;
  *invokeShortcut*) [ -e "$FAKE/no-kwin" ] && exit 1; [[ "$*" == *Show ]] && echo true > "$FAKE/shown"
    [[ "$*" == *Hide ]] && echo false > "$FAKE/shown"; : ;;
  *isScriptLoaded*) echo "b true" ;;
  *Overview*) printf '{"type":"s","data":["{\\"private\\": {\\"desktops\\": [], \\"shown\\": %s}}"]}\n' "$(cat "$FAKE/shown")" ;;
  *) exit 1 ;;
esac
EOS
cat > "$P/bin/kwriteconfig6" <<'EOS'
#!/bin/bash
echo "kwriteconfig6 $*" >> "$FAKE/calls"
sed -i "/^$6=/d" "$FAKE/kwinrc"; [ "$7" = --delete ] || echo "$6=$7" >> "$FAKE/kwinrc"
EOS
cat > "$P/bin/kreadconfig6" <<'EOS'
#!/bin/bash
sed -n "s/^$6=//p" "$FAKE/kwinrc"
EOS
chmod +x "$P"/bin/*
sp() { env HOME="$T/home" PATH="$P/bin:$PATH" FAKE="$P" SAVESTATE_LIBDIR="$PWD/lib" bash bin/savestate private "$@" 2>&1; }
priv() { sed -n 's/^PrivateDesktops=//p' "$P/kwinrc"; }
out=$(sp)
ok '[[ "$out" == "No private desktops."* ]]' "private: none yet, and how to make one"
out=$(sp on)
ok '[ "$(priv)" = id-2 ] && [[ "$out" == "Desktop 2 is private now"* ]]' "private on: the desktop you're on, by its id"
ok 'grep -q "expect-reply=no call org.kde.KWin /KWin org.kde.KWin reconfigure" "$P/calls"' "  and KWin reads its settings again"
out=$(sp on work)
ok '[ "$(priv)" = id-2,id-3 ] && [[ "$out" == "Work (desktop 3) is private now"* ]]' "private on NAME: by name, any case"
out=$(sp on 2)
ok '[ "$(priv)" = id-2,id-3 ] && [[ "$out" == *"private already"* ]]' "private on N: already private, nothing changes"
out=$(sp)
ok '[[ "$out" == *"Private: Desktop 2, Work (desktop 3)"*"hidden from screenshots"*"Normal: Desktop 1"* ]]' \
   "private: lists them, and that they're hidden"
out=$(sp show)
ok 'grep -q "invokeShortcut s DesktopSaveStatePrivateShow" "$P/calls" && [[ "$out" == *"show in screenshots"* ]]' \
   "private show: the KWin script's own shortcut"
out=$(sp)
ok '[[ "$out" == *"SHOW in screenshots and recordings right now"* ]]' "private: says when they show"
sp hide > /dev/null
ok 'grep -q "invokeShortcut s DesktopSaveStatePrivateHide" "$P/calls"' "private hide"
out=$(sp off 2)
ok '[ "$(priv)" = id-3 ] && [[ "$out" == "Desktop 2 is a normal desktop again." ]]' "private off N"
out=$(sp off 1)
ok '[ "$(priv)" = id-3 ] && [[ "$out" == *"isn'"'"'t private"* ]]' "private off: one that isn't"
printf 'PrivateDesktops=id-gone,id-3\n' > "$P/kwinrc"; sp off work > /dev/null
ok '[ -z "$(priv)" ] && ! grep -q "^PrivateDesktops" "$P/kwinrc"' "  a desktop that's gone is forgotten; none left: the setting goes"
out=$(sp on 9); rc=$?
ok '[ $rc = 1 ] && [[ "$out" == *"No desktop \"9\""*"1 = Desktop 1, 2 = Desktop 2, 3 = Work"* ]]' "a desktop that doesn't exist: says which there are"
out=$(sp sideways); rc=$?
ok '[ $rc = 1 ] && [[ "$out" == usage:* ]]' "anything else: usage"
touch "$P/no-kwin"; out=$(sp show); rc=$?
ok '[ $rc = 1 ] && [[ "$out" == *"Couldn'"'"'t reach the KWin script"* ]]' "show with KWin's script not answering: says so"
rm -f "$P/no-kwin"; mkdir -p "$T/home/.config/desktop-savestate"; touch "$T/home/.config/desktop-savestate/off"
out=$(sp on)
ok '[[ "$out" == *"turned off, so private desktops aren'"'"'t kept private"* ]]' "while turned off: saved, and says it doesn't work until on"
rm -f "$T/home/.config/desktop-savestate/off"

# 8. doctor's hibernation line: does this computer wake up from it? (logind, the kernel's log
# and the NVIDIA and boot image settings, faked)
H="$T/hib"; mkdir -p "$H/bin" "$H/root/proc/driver/nvidia" "$H/root/etc/mkinitcpio.conf.d"; : > "$H/kernel"; echo yes > "$H/can"
printf '#!/bin/sh\ncase "$*" in *CanHibernate*) echo "s \\"$(cat %s/can)\\"" ;; *) exit 1 ;; esac\n' "$H" > "$H/bin/busctl"
printf '#!/bin/sh\ncase "$*" in *-k*) cat %s/kernel ;; esac\n' "$H" > "$H/bin/journalctl"; chmod +x "$H"/bin/*
cp "$F/bin/systemctl" "$F/bin/kreadconfig6" "$H/bin/"
hib() { env HOME="$T/home" PATH="$H/bin:$PATH" FAKE="$F" SAVESTATE_ROOT="$H/root" SAVESTATE_LIBDIR="$PWD/lib" SAVESTATE_APP_SLICE="$T/slice" \
          bash bin/savestate doctor 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | grep " hibernation "; }
ok '[ "$(hib | tr -s " ")" = " ✓ hibernation set up" ]' "doctor: hibernation is set up, nothing against it"
echo na > "$H/can"; ok '[ -z "$(hib)" ]' "  not set up on this computer: no line"
echo yes > "$H/can"; printf 'UseKernelSuspendNotifiers: 0\nPreserveVideoMemoryAllocations: 1\n' > "$H/root/proc/driver/nvidia/params"
ok '[ "$(hib | tr -s " ")" = " ✓ hibernation set up" ]' "  an NVIDIA card whose driver loads after waking up: fine"
printf '# MODULES=(nvidia)\nMODULES+=(nvidia nvidia_modeset nvidia_uvm nvidia_drm)\n' > "$H/root/etc/mkinitcpio.conf.d/10-chwd.conf"
ok '[[ "$(hib)" == *"✗ hibernation"*"can'"'"'t wake up"*"out of /etc/mkinitcpio.conf.d/10-chwd.conf and run: sudo mkinitcpio -P"* ]]' "  one the boot image loads already (CachyOS): says so, and what to do"
printf 'UseKernelSuspendNotifiers: 1\nPreserveVideoMemoryAllocations: 2\n' > "$H/root/proc/driver/nvidia/params"
ok '[[ "$(hib)" == *"! hibernation"*"if the computer doesn'"'"'t wake up"* ]]' "  the same with a newer driver's way of saving memory: a hint"
echo 'nvidia 0000:01:00.0: PM: pci_pm_freeze(): nv_pmops_freeze [nvidia] returns -5' > "$H/kernel"
ok '[[ "$(hib)" == *"✗ hibernation"*"can'"'"'t wake up"* ]]' "  the kernel's log shows it happened: certain"
rm "$H/root/proc/driver/nvidia/params" "$H/root/etc/mkinitcpio.conf.d/10-chwd.conf"; echo 'PM: hibernation: Failed to load image, recovering.' > "$H/kernel"
ok '[[ "$(hib)" == *"✗ hibernation"*"couldn'"'"'t be resumed: hibernation: Failed to load image, recovering."* ]]' "  the last one failed for another reason: the kernel's words"

echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
