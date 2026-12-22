#!/usr/bin/env bash
# Tests a copy of an npm repo inside the existing dev container of its live checkout.
# Usage: run-copy.sh -c <container> -s <source> -l <log-dir> [-d /app]
#                    [-S all|lint|typecheck|test] [-w N] [-p <tsconfig>]
#                    [-f <file>]... [-- <jest args>]
# Exit: 0 PASS, 1 FAIL, 2 SETUP_ERROR, 3 ENV_MISSING, 4 LOCKED

set -u
umask 077

die() {
  echo "$1" >&2
  echo "RESULT=SETUP_ERROR"
  exit 2
}

container= source= logs= dest=/app stage=all
files=() project=
workers=$(($(nproc) - 1))
((workers > 0)) || workers=1

while getopts c:s:l:d:S:w:f:p: opt; do
  case $opt in
    c) container=$OPTARG ;;
    s) source=$OPTARG ;;
    l) logs=$OPTARG ;;
    d) dest=$OPTARG ;;
    S) stage=$OPTARG ;;
    w) workers=$OPTARG ;;
    f) files+=("$OPTARG") ;;
    p) project=$OPTARG ;;
    *) die "usage: run-copy.sh -c <container> -s <source> -l <log-dir> [-d dir] [-S stage] [-w N] [-p tsconfig] [-f file]... [-- jest args]" ;;
  esac
done
shift $((OPTIND - 1))

[[ -n $container && -n $source && -n $logs ]] || die "-c, -s and -l are required"
[[ $stage == @(all|lint|typecheck|test) ]] || die "-S must be all, lint, typecheck or test"
[[ $stage != lint ]] || ((${#files[@]})) || die "-S lint needs -f"
[[ $workers =~ ^[1-9][0-9]*$ ]] || die "-w must be a positive integer"
source=$(cd "$source" && pwd) || die "source is not a directory"
[[ -f $source/package-lock.json ]] || die "no package-lock.json: only npm copies are supported"
! grep -q '"link": *true' "$source/package-lock.json" || die "npm workspaces and file: dependencies are not supported"
mkdir -p "$logs" || die "cannot create the log dir"
log=$logs/$container-$(basename "$source")-$$.log

read -r -d '' inner <<'SH'
exec 3>&2 2>&1
umask 077
work=$1 stage=$2 workers=$3 deadline=$(($(date +%s) + $4)) count=$5 project=$6
shift 6
dest=$PWD
lint= tsc= jest=

finish() {
  echo "RESULT=$1" >&3
  [ "$1" = LOCKED ] && exit 4
  exit 2
}
die() {
  echo "$1" >&3
  finish SETUP_ERROR
}

expired() {
  [ -z "$lint" ] || echo "lint: EXIT=$lint" >&3
  [ -z "$tsc" ] || echo "typecheck: EXIT=$tsc ($project)" >&3
  die "timeout: $1"
}

# Children get neither the lock (fd 9) nor the summary stream (fd 3).
bounded() {
  name=$1
  shift
  left=$((deadline - $(date +%s)))
  [ "$left" -gt 0 ] || expired "$name"
  timeout -k 10 "$left" "$@" </dev/null 3>&- 9>&-
  rc=$?
  # BusyBox reports expiry as 143 or 137, which before the deadline mean an outside kill.
  case $rc in
    124) expired "$name" ;;
    137 | 143) [ "$(date +%s)" -lt "$deadline" ] || expired "$name" ;;
  esac
  return "$rc"
}

for tool in flock tar sha256sum node timeout date; do
  command -v "$tool" >/dev/null || die "missing tool in container: $tool"
done
mkdir -p "$work" || die "cannot create $work"
exec 9>"$work/lock"
flock -n 9 || finish LOCKED

[ ! -L "$work/src/node_modules" ] || rm -f "$work/src/node_modules"
rm -rf "$work/src" && mkdir "$work/src" && tar -C "$work/src" -xf - || die "copy failed"
cd "$work/src" || die "copy failed"

stale=$(node - package-lock.json "$dest/node_modules/.package-lock.json" <<'LIVE'
const fs = require('fs');
const [wantedFile, liveFile] = process.argv.slice(2);
const read = (file) => JSON.parse(fs.readFileSync(file, 'utf8')).packages;

const wanted = read(wantedFile);
let live;
try {
  live = read(liveFile);
} catch {}

const differs = (installed, entry) =>
  installed.version !== entry.version ||
  (installed.integrity && entry.integrity
    ? installed.integrity !== entry.integrity
    : !installed.integrity && !entry.integrity &&
      Boolean(installed.resolved && entry.resolved) && installed.resolved !== entry.resolved);

const excluded = (list, value) =>
  Boolean(list) &&
  (list.includes('!' + value) || (list.some((item) => item[0] !== '!') && !list.includes(value)));

if (!wanted) console.log('package-lock.json has no packages');
else if (!live) console.log('no .package-lock.json');
else {
  const differ = Object.entries(wanted).filter(
    ([key, entry]) =>
      key &&
      !entry.link &&
      (live[key]
        ? differs(live[key], entry)
        : !(entry.optional || entry.devOptional || excluded(entry.os, process.platform) || excluded(entry.cpu, process.arch))),
  );
  if (differ.length) {
    const names = differ.slice(0, 3).map(
      ([key, entry]) =>
        key.split('node_modules/').pop() + ' ' + (live[key]?.version ?? 'missing') + ' != ' + entry.version,
    );
    console.log(differ.length + ' packages differ: ' + names.join(', '));
  }
}
LIVE
) || die "cannot compare package-lock.json with the live install"

if [ -z "$stale" ]; then
  mode=live modules=$dest/node_modules
else
  install=$work/install
  modules=$install/node_modules
  hash=$({ node -v; cat package-lock.json; } | sha256sum)
  if [ "$(cat "$install/.lock-hash" 2>/dev/null)" = "$hash" ] && [ -d "$modules" ]; then
    mode=reused
  else
    mode=installed
    rm -rf "$install" && mkdir "$install" && cp package.json package-lock.json "$install/" || die "cannot prepare the install"
    [ ! -f .npmrc ] || cp .npmrc "$install/"
    cd "$install" || die "cannot prepare the install"
    bounded "npm ci" env npm_config_cache="$work/npm" npm ci --ignore-scripts --prefer-offline --include=dev --no-audit --no-fund || die "npm ci failed"
    cd "$work/src" || die "copy failed"
    echo "$hash" >"$install/.lock-hash"
  fi
fi
[ -z "$stale" ] || mode="$mode (live install is stale: $stale)"
ln -s "$modules" node_modules || die "cannot link node_modules"
[ ! -f "$dest/.env" ] || [ -e .env ] || ln -sf "$dest/.env" .env

relative() {
  case $2 in /* | ../* | */../*) die "$1 must be relative to the source: $2" ;; esac
  [ -f "$2" ] || die "$1 not found in the copy: $2"
}
need() {
  [ -x "node_modules/.bin/$1" ] || die "missing node_modules/.bin/$1"
}
# Takes the file count, the files, then the jest args, which it leaves out.
lint() {
  n=$1
  shift
  total=$#
  i=0
  for arg; do
    [ "$i" -ge "$n" ] || set -- "$@" "$arg"
    i=$((i + 1))
  done
  shift "$total"
  for arg; do
    relative "lint file" "$arg"
  done
  need eslint
  bounded lint node_modules/.bin/eslint -- "$@"
}

typecheck= test=
case $stage in all | typecheck) typecheck=1 ;; esac
case $stage in all | test) test=1 ;; esac
if [ -n "$typecheck" ]; then
  need tsc
  if [ -n "$project" ]; then
    relative "tsconfig" "$project"
  elif [ -f tsconfig.build.json ]; then
    project=tsconfig.build.json
  else
    project=tsconfig.json
  fi
fi
[ -z "$test" ] || need jest

case $stage in
  all | lint)
    if [ "$count" -gt 0 ]; then
      lint "$count" "$@"
      lint=$?
    fi
    ;;
esac
shift "$count"
if [ -n "$typecheck" ]; then
  bounded typecheck node_modules/.bin/tsc --noEmit --incremental false -p "$project"
  tsc=$?
fi
if [ -n "$test" ]; then
  rm -f "$work/jest.json"
  bounded jest env CI=true node_modules/.bin/jest --maxWorkers="$workers" --cacheDirectory="$work/cache" --no-watchman \
    --json --outputFile="$work/jest.json" "$@"
  jest=$?
fi

node - "$work/jest.json" "$tsc" "$jest" "$mode" "$lint" "$project" >&3 <<'JS'
const fs = require('fs');
const path = require('path');
const [file, tsc, jest, mode, lint, project] = process.argv.slice(2);

const finish = (result, code) => {
  console.log('RESULT=' + result);
  process.exitCode = code;
};

const missingEnv = (message) => {
  const text = message
    .replace(/\x1b\[[0-9;]*m/g, '')
    .split('\n')
    .filter((line) => !/^\s*>?\s*\d*\s*\|/.test(line) && !/^\s*at /.test(line) && !/\bTS\d+:/.test(line))
    .join('\n');
  return [
    /\b([A-Z][A-Z0-9_]+)\b["']?\s+(?:is not set|is missing(?! in type| the following)|is required|must be set)\b/g,
    /\b[Mm]issing (?:required )?env(?:ironment)? var(?:iable)?: ["']?([A-Z][A-Z0-9_]+)/g,
  ]
    .flatMap((pattern) => [...text.matchAll(pattern)])
    .map((match) => match[1])
    .find((name) => !process.env[name]);
};

(() => {
  console.log('lint: ' + (lint ? 'EXIT=' + lint : 'not run'));
  if (tsc) console.log('typecheck: EXIT=' + tsc + ' (' + project + ')');
  if (jest) console.log('jest: EXIT=' + jest);
  console.log('node_modules: ' + mode);

  let envMissing = false;
  if (jest) {
    let report;
    try {
      report = JSON.parse(fs.readFileSync(file, 'utf8'));
    } catch {
      console.log('jest wrote no JSON result');
      return finish('SETUP_ERROR', 2);
    }
    for (const [label, key] of [['Test Suites', 'TestSuites'], ['Tests', 'Tests']]) {
      const skipped = report['numPending' + key] || 0;
      console.log(
        label + ': ' + report['numFailed' + key] + ' failed, ' + skipped + ' skipped, ' +
          report['numPassed' + key] + ' passed, ' + report['numTotal' + key] + ' total',
      );
    }
    console.log('Time: ' + ((Date.now() - report.startTime) / 1000).toFixed(1) + 's');
    for (const suite of report.testResults) {
      if (suite.status !== 'failed') continue;
      const name = path.relative(process.cwd(), suite.name);
      if (suite.assertionResults.length) {
        console.log('FAIL ' + name);
        continue;
      }
      const variable = missingEnv(suite.message);
      envMissing ||= Boolean(variable);
      console.log('LOAD_FAILED ' + name + (variable ? ' (missing env: ' + variable + ')' : ''));
    }
  }

  if (envMissing) return finish('ENV_MISSING', 3);
  if (Number(lint) || Number(tsc) || Number(jest)) return finish('FAIL', 1);
  finish('PASS', 0);
})();
JS
SH

err=$(mktemp) || die "mktemp failed"
trap 'rm -f "$err"' EXIT

tar -C "$source" --anchored --exclude=./dist --no-anchored --exclude=node_modules --exclude=.git -cf - . |
  docker exec -i -u "$(id -u):$(id -g)" -w "$dest" "$container" sh -c "$inner" sh \
    "${RUN_COPY_BASE:-/tmp/run-copy}/$container" "$stage" "$workers" "${RUN_COPY_TIMEOUT:-560}" "${#files[@]}" "$project" "${files[@]}" "$@" >"$log" 2>"$err"
tar_status=${PIPESTATUS[0]}

result=$(sed -n 's/^RESULT=//p' "$err" | tail -n 1)
if [[ -z $result ]] || { ((tar_status >= 2)) && [[ $result != LOCKED ]]; }; then
  result=SETUP_ERROR
fi

sed '/^RESULT=/d' "$err"
echo "RESULT=$result"
echo "log: $log"

case $result in
  PASS) exit 0 ;;
  FAIL) exit 1 ;;
  ENV_MISSING) exit 3 ;;
  LOCKED) exit 4 ;;
  *) exit 2 ;;
esac
