#!/bin/sh
# Boot of a sandbox Machine; runs as root. Blocks all outgoing traffic, DNS included: the only way
# out is the ROARR_PROXY chain, which sandbox-allow-proxy fills before each command with the one
# backend address and port that sent it. Then waits for commands (Machines API exec, run as
# `agent` by backend/app/sandbox/fly_sandbox.py). If the firewall can't be set, the script exits,
# the Machine stops (restart policy "no") and the sandbox reports itself unavailable instead of
# running code with network access.
set -eu

# iptables-nft where the kernel has nftables, else the legacy backend.
pick() {
  for cmd in "$1" "$1-legacy"; do
    if "$cmd" -S >/dev/null 2>&1; then
      echo "$cmd"
      return 0
    fi
  done
  echo "sandbox-init: no usable $1" >&2
  exit 1
}
IPT4=$(pick iptables)
IPT6=$(pick ip6tables)

for ipt in "$IPT4" "$IPT6"; do
  "$ipt" -A OUTPUT -o lo -j ACCEPT
  "$ipt" -A OUTPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
done
# IPv6 neighbor discovery: without it the kernel can't find the gateway (fe80::1) and even the
# allowed backend address fails with "No route to host". Only the kernel sends these packets: the
# agent runs without capabilities, so it has no raw sockets to forge one.
"$IPT6" -A OUTPUT -p ipv6-icmp --icmpv6-type neighbour-solicitation -j ACCEPT
"$IPT6" -A OUTPUT -p ipv6-icmp --icmpv6-type neighbour-advertisement -j ACCEPT
"$IPT6" -N ROARR_PROXY
"$IPT6" -A OUTPUT -j ROARR_PROXY
"$IPT4" -P OUTPUT DROP
"$IPT6" -P OUTPUT DROP
echo "$IPT6" > /run/sandbox-ip6tables

# Fly's local API socket would let code manage this app's Machines: root only.
if [ -e /.fly ]; then chmod go-rwx /.fly; fi

echo "sandbox-init: firewall set, waiting for commands"
exec sleep infinity
