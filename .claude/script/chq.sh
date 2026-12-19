#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: chq.sh [-p <project>] <env> \"<sql>\"" >&2
  exit 2
}

project=""
while getopts ":p:" opt; do
  case "$opt" in
    p) project="$OPTARG" ;;
    *) usage ;;
  esac
done
shift $((OPTIND - 1))

[[ $# -eq 2 ]] || usage

env_name="$1"
sql="$2"

if [[ ! "$env_name" =~ ^[a-z0-9_-]+$ ]]; then
  echo "Invalid env name: use lowercase letters, digits, - and _" >&2
  exit 2
fi

root=""
if [[ -n "$project" ]]; then
  if [[ ! "$project" =~ ^[a-z0-9_-]+$ ]]; then
    echo "Invalid project name: use lowercase letters, digits, - and _" >&2
    exit 2
  fi
  root="$HOME/code/$project"
  if [[ ! -d "$root/.env" ]]; then
    echo "No .env/ directory in $root" >&2
    exit 2
  fi
else
  home="${HOME%/}"
  dir="$PWD"
  while [[ "$dir" != "$home" && "$dir" != "/" ]]; do
    if [[ -d "$dir/.env" ]]; then
      root="$dir"
      break
    fi
    dir="$(dirname "$dir")"
  done
  if [[ -z "$root" ]]; then
    echo "No project .env/ directory found above $PWD: run inside a project or pass -p <project>" >&2
    exit 2
  fi
fi

cfg="$root/.env/$env_name/clickhouse"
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
