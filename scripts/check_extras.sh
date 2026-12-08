#!/usr/bin/env bash
#
# Check that every extra of the SDK wheel in dist/ installs from the package
# index. Run it after `uv build`.
#
# The extras name the workload identity provider distributions under
# packages/. Each provider has its own release. If the SDK is published before
# a provider that an extra names, `pip install "workos[aws]"` fails. This check
# fails first, and names the distribution that is missing.
#
# Usage:
#   ./scripts/check_extras.sh                   # resolve against PyPI
#   ./scripts/check_extras.sh --find-links DIR  # extra arguments go to uv
#
# Exit status: 0 every extra resolves, 1 one does not, 2 the check could not run.

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! command -v uv &>/dev/null; then
  echo "error: uv is not installed or not in PATH" >&2
  exit 2
fi

shopt -s nullglob
wheels=(dist/workos-*.whl)
if [ "${#wheels[@]}" -ne 1 ]; then
  echo "error: expected one SDK wheel in dist/, found ${#wheels[@]}. Run \`uv build\` in a clean checkout." >&2
  exit 2
fi
wheel="$PWD/${wheels[0]}"

# The extras come from the wheel itself, so a new extra is checked with no
# change to this script.
extras="$(unzip -p "$wheel" '*.dist-info/METADATA' | sed -n 's/^Provides-Extra: //p' | paste -sd, -)"
if [ -z "$extras" ]; then
  echo "The SDK wheel has no extras. Nothing to check."
  exit 0
fi

echo "Resolving workos[$extras] from ${wheels[0]}"

# --no-sources: the workspace must not stand in for the package index.
# The resolved versions go to stdout and are not needed. uv writes the reason
# for a failure to stderr.
if ! echo "workos[$extras] @ file://$wheel" |
  uv pip compile --no-sources --quiet "$@" - >/dev/null; then
  echo "error: an extra of the SDK does not install from the package index." >&2
  echo "Release the provider distribution that the message above names, then run this check again." >&2
  exit 1
fi

echo "Every extra resolves."
