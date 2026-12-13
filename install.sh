#!/bin/sh
set -eu
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
ln -sf "$SCRIPT_DIR/flitz" "$BIN_DIR/flitz"
case ":${PATH}:" in
  *":$BIN_DIR:"*) ;;
  *) printf 'Flitz installiert. Füge bei Bedarf diese Zeile zu deiner Shell-Konfiguration hinzu:\nexport PATH="$BIN_DIR:$PATH"\n' ;;
esac
printf 'Flitz-Befehl verfügbar unter %s/flitz\n' "$BIN_DIR"
