#!/bin/sh
# sandbox-allow-proxy <ipv6 address> <port>: let this Machine reach the backend that sent the current
# command, and nothing else. Runs as root just before each command (fly_sandbox.py); replaces the
# previous rule, so an old backend address stops working when the backend moves.
set -eu
addr="$1"
port="$2"
case "$addr" in *[!0-9a-fA-F:]* | "") echo "sandbox-allow-proxy: not an IPv6 address: $addr" >&2; exit 1 ;; esac
case "$port" in *[!0-9]* | "") echo "sandbox-allow-proxy: not a port: $port" >&2; exit 1 ;; esac
ipt=$(cat /run/sandbox-ip6tables)
"$ipt" -F ROARR_PROXY
"$ipt" -A ROARR_PROXY -d "$addr" -p tcp --dport "$port" -j ACCEPT
