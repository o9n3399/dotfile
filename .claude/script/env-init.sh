#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: env-init.sh [-p <project>] <env> [tool...]" >&2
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

[[ $# -ge 1 ]] || usage
env_name="$1"
shift
tools=("$@")
[[ ${#tools[@]} -gt 0 ]] || tools=(clickhouse portainer postgres mongo web)

if [[ ! "$env_name" =~ ^[a-z0-9_-]+$ ]]; then
  echo "Invalid env name: use lowercase letters, digits, - and _" >&2
  exit 2
fi

keys_for() {
  case "$1" in
    clickhouse) echo "CH_URL CH_USER CH_PASSWORD CH_DATABASE" ;;
    portainer) echo "PORTAINER_URL PORTAINER_ENDPOINT_ID PORTAINER_USER PORTAINER_PASSWORD" ;;
    postgres) echo "PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE" ;;
    mongo) echo "MONGO_HOST MONGO_PORT MONGO_USER MONGO_PASSWORD MONGO_DATABASE" ;;
    web) echo "WEB_URL WEB_USER WEB_PASSWORD" ;;
    *) return 1 ;;
  esac
}

for tool in "${tools[@]}"; do
  keys_for "$tool" >/dev/null || { echo "Unknown tool: $tool (clickhouse portainer postgres mongo web)" >&2; exit 2; }
done

root=""
if [[ -n "$project" ]]; then
  if [[ ! "$project" =~ ^[a-z0-9_-]+$ ]]; then
    echo "Invalid project name: use lowercase letters, digits, - and _" >&2
    exit 2
  fi
  root="$HOME/code/$project"
  if [[ ! -d "$root" ]]; then
    echo "No project directory $root" >&2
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

umask 077
base="$root/.env"
target="$base/$env_name"
mkdir -p "$target"
chmod 700 "$base" "$target"

for tool in "${tools[@]}"; do
  file="$target/$tool"
  [[ -e "$file" ]] && continue
  for key in $(keys_for "$tool"); do
    echo "$key="
  done > "$file"
  chmod 600 "$file"
  echo "$file"
done
