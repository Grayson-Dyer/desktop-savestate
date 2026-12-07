# bash completion for savestate (Desktop Save States)
_savestate() {
  local cmds="status why layout pause resume thaw-all exclude rules rule settings log start off on doctor trace floorp-setup floorp-undo migrate version help"
  [ "$COMP_CWORD" -eq 1 ] && mapfile -t COMPREPLY < <(compgen -W "$cmds" -- "${COMP_WORDS[1]}")
}
complete -F _savestate savestate
