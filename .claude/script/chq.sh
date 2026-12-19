#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "Usage: chq.sh <env> \"<sql>\"" >&2
  exit 2
fi

env_name="$1"
sql="$2"

if [[ ! "$env_name" =~ ^[a-z0-9_-]+$ ]]; then
  echo "Invalid env name: use lowercase letters, digits, - and _" >&2
  exit 2
fi

cfg="$HOME/.config/clickhouse/$env_name"
if [[ ! -f "$cfg" ]]; then
  echo "Missing $cfg. Expected keys: CH_URL, CH_USER, CH_PASSWORD, optional CH_DATABASE" >&2
  exit 2
fi

read_key() {
  grep -E "^$1=" "$cfg" | head -n1 | cut -d= -f2- || true
}

url="$(read_key CH_URL)"
user="$(read_key CH_USER)"
password="$(read_key CH_PASSWORD)"
database="$(read_key CH_DATABASE)"

if [[ -z "$url" || -z "$user" || -z "$password" ]]; then
  echo "$cfg must set CH_URL, CH_USER and CH_PASSWORD" >&2
  exit 2
fi

[[ "$url" == https://* ]] || echo "warning: CH_URL is not https://, the password is sent in clear" >&2

args=(-sS -G --data-urlencode "query=$sql")
[[ -n "$database" ]] && args+=(--data-urlencode "database=$database")

escape() { sed -e 's/\\/\\\\/g' -e 's/"/\\"/g'; }

printf 'url = "%s"\nuser = "%s:%s"\n' \
  "$(printf '%s' "$url" | escape)" \
  "$(printf '%s' "$user" | escape)" \
  "$(printf '%s' "$password" | escape)" |
  curl -K - "${args[@]}"
