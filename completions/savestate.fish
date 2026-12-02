# fish completions for savestate (Desktop Save States)
complete -c savestate -f
set -l cmds status why layout pause resume thaw-all exclude settings log start doctor floorp-setup floorp-undo migrate version help
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a status       -d "What's frozen and its memory use"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a why          -d "Why each app is or isn't frozen"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a layout       -d "Where windows go back after a restart"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a pause        -d "Unfreeze everything, stop freezing"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a resume       -d "Start freezing again"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a thaw-all     -d "Emergency: unfreeze everything now"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a exclude      -d "Edit the never-freeze list"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a settings     -d "Edit freeze/swap timings"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a log          -d "Watch it work, live"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a start        -d "Start it in this session"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a doctor       -d "Check that everything works"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a floorp-setup -d "One Floorp copy per desktop"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a floorp-undo  -d "Back to one shared Floorp"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a migrate      -d "Switch from the old script install"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a version      -d "Show version"
complete -c savestate -n "not __fish_seen_subcommand_from $cmds" -a help         -d "Short help (full: man savestate)"
