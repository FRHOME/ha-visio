#!/bin/bash
# Start a throwaway Asterisk for the SIP tests (config from this folder, state in /tmp/ast).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
pkill -x asterisk 2>/dev/null || true; sleep 0.5
rm -rf /tmp/ast; mkdir -p /tmp/ast/{etc,lib,agi,spool,run,log}
cp "$HERE"/*.conf /tmp/ast/etc/
exec asterisk -C /tmp/ast/etc/asterisk.conf -f -U root -vvv > /tmp/ast/console.log 2>&1
