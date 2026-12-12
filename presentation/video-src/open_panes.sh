#!/bin/zsh
# Launch line used on 2026-12-12; AeroSpace opened the panes on the focused
# workspace, so they were moved to their own workspace afterwards.
# One Ghostty instance per pane, configured by CLI flags so ~/.config/ghostty/config
# is not edited. If the flags are ignored by `open --args`: fall back to the
# "RECORDING ONLY" block appended to the config (backup first), as in video 2.
S=${0:A:h}
pane() {  # role font-size
  open -na Ghostty --args \
    --font-size=$2 --background-opacity=1 --background=0D0D12 --foreground=F5F5F7 \
    --window-show-tab-bar=never --cursor-style-blink=false --window-padding-x=16 --window-padding-y=12 \
    --confirm-close-surface=false --quit-after-last-window-closed=true --title="DX $1" \
    --env=ZDOTDIR=$S/zdot --env=DX_FIFO=$S/f-$1 --env=DX_TITLE="DX $1" --command=/bin/zsh
  for i in {1..40}; do [[ -s $S/f-$1.pid ]] && break; sleep 0.25; done
  [[ -s $S/f-$1.pid ]] || { echo "pane $1 did not start"; exit 1; }
  echo "$1: shell $(cat $S/f-$1.pid) on $(cat $S/f-$1.tty)"
}
# Order = AeroSpace insertion order (left to right in h_tiles).
pane consumer 22; pane producer 22; pane dashboard 22; pane bridge 22
pane queries 20
aerospace list-windows --all | grep "DX "     # note the five window ids
