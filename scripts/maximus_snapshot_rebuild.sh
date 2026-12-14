#!/usr/bin/env bash
# Shared historical rebuild: CI and protected readback use the same commands.
# No cloud credentials; caller supplies isolated disposable worktree and output.
set -euo pipefail
test "$#" = 2
source_dir="$1"
bundle_dir="$2"
test "$(git -C "$source_dir" rev-parse HEAD)" = f7ae11f0a916d169c7cacb85ae5fd2d8d8dcdfe7
test "$(node --version)" = v22.24.0
test "$(npm --version)" = 10.9.9
[[ "$bundle_dir" = /* ]]
test ! -e "$bundle_dir"
cd "$source_dir"
printf '%s  package-lock.json\n' 'b90734079d068d2ca6fdb636bef9e7acdf294f07592832a552a25bac98847983' | sha256sum --check --strict
npm ci --no-audit --no-fund
./node_modules/.bin/wrangler deploy --dry-run --outdir "$bundle_dir"
