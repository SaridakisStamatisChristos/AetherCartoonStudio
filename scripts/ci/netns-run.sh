#!/usr/bin/env bash
# A6 / AC-10 offline isolation boundary (Linux): run a command, as the calling user and with the calling environment,
# inside a NEW network namespace whose only interface is loopback (brought up; no other interface, no route). DNS
# (the 127.0.0.53 stub, any nameserver), TCP, UDP and ICMP to anything outside cannot leave the namespace; loopback,
# which the renderer and the browser use, works. The host's own network is not touched.
#
#   scripts/ci/netns-run.sh COMMAND [ARGS...]
#
# Needs: Linux, sudo without a password (CI runners), util-linux unshare + setpriv, iproute2.
set -euo pipefail
[ "$#" -ge 1 ] || { echo "usage: $0 COMMAND [ARGS...]" >&2; exit 64; }
uid="$(id -u)"; gid="$(id -g)"
exec sudo --preserve-env env "PATH=$PATH" "HOME=$HOME" unshare --net -- \
  bash -c 'set -e; ip link set lo up; ip -o link | grep -qv " lo:" && { echo "netns-run: unexpected interface" >&2; exit 70; }
           exec setpriv --reuid="$0" --regid="$1" --init-groups -- "${@:2}"' "$uid" "$gid" "$@"
