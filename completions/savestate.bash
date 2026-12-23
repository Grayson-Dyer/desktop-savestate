# bash completion for savestate (Desktop Save States)
_savestate() {
  local cmds="status why layout pause resume thaw-all exclude rules rule settings reopen log start off on doctor trace private floorp-setup floorp-undo migrate version help"
  if [ "$COMP_CWORD" -eq 1 ]; then
    mapfile -t COMPREPLY < <(compgen -W "$cmds" -- "${COMP_WORDS[1]}")
  elif [ "$COMP_CWORD" -eq 2 ] && [ "${COMP_WORDS[1]}" = private ]; then
    mapfile -t COMPREPLY < <(compgen -W "on off show hide" -- "${COMP_WORDS[2]}")
  elif [ "$COMP_CWORD" -eq 2 ] && [ "${COMP_WORDS[1]}" = rule ]; then
    mapfile -t COMPREPLY < <(compgen -W "add remove" -- "${COMP_WORDS[2]}")
  elif [ "$COMP_CWORD" -eq 4 ] && [ "${COMP_WORDS[1]}" = rule ]; then
    mapfile -t COMPREPLY < <(compgen -W "keep-in-ram swap-first swap-after=10m freeze-after=30s all-desktops desktops=1,3 freeze-minimized" -- "${COMP_WORDS[4]}")
  fi
}
complete -F _savestate savestate
