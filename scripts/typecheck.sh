#!/usr/bin/env bash
set -eu

# ty checks types. Ruff also requires explicit parameter and return annotations.
ruff check --no-fix --select ANN --ignore ANN401 "$@"
exec ty check "$@"
