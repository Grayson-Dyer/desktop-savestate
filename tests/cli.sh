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
case "$*" in
  *SwapStatus*) echo 's "frozen apps move to swap when free RAM drops below 8.0 GiB (25%, 50% while a fullscreen window is on screen); 14.2 GiB free now"' ;;
  *) exit 1 ;;
esac
EOS
printf '#!/bin/sh\necho active\n' > "$T/bin/systemctl"
chmod +x "$T/bin/busctl" "$T/bin/systemctl"
ss() { env HOME="$T/home" PATH="$T/bin:$PATH" SAVESTATE_APP_SLICE="$T/slice" SAVESTATE_DATA_DIR="$PWD/share" \
         SERVICE_DOWN="$T/down" bash bin/savestate "$@" 2>&1; }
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
# 4. status says when frozen apps move to swap (and nothing when the service isn't running)
out=$(ss status)
ok '[[ "$out" == *"Frozen apps move to swap when free RAM drops below 8.0 GiB (25%, 50% while a fullscreen window is on screen); 14.2 GiB free now"* ]]' \
   "status: when frozen apps move to swap"
touch "$T/down"; out=$(ss status)
ok '[[ "$out" != *"move to swap"* && "$out" == *"FROZEN APP"* ]]' "status: service not running, the rest still shows"
# 5. trace: records (here for 3 s, without a service, PipeWire or a working ping) and
# writes its report into the home folder
rm -f "$T/down"; mkdir -p "$T/slice/app-test-1.scope"; printf 'populated 1\nfrozen 0\n' > "$T/slice/app-test-1.scope/cgroup.events"
out=$(SAVESTATE_LIBDIR="$PWD/lib" SAVESTATE_TRACE_MAX=3 SAVESTATE_TRACE_DIR="$T/home" ss trace < /dev/null); rc=$?
report=$(find "$T/home" -maxdepth 1 -name "savestate-trace-*.txt" | head -1)
ok '[ $rc = 0 ] && [ -n "$report" ] && grep -q "^WHAT HAPPENED" "$report" && grep -q "desktop-savestate 1\.3\.1" "$report"' \
   "trace: records, stops after its time, writes the report"
ok '[[ "$out" == *"Full report: $report"* && "$out" == *"WHAT IT POINTS TO"* ]]' "trace: shows the summary and where the report is"

echo "FAILURES: $FAILS"
[ "$FAILS" = 0 ]
