#!/usr/bin/env bash
# Shared helpers for the scripts in this folder. Sourced, not run.

# env_value NAME [DEFAULT]: read NAME from .env without executing the file.
# Strips surrounding quotes and Windows line endings.
env_value() {
  local value
  value="$(grep -E "^$1=" .env 2>/dev/null | tail -n1 | cut -d= -f2- | tr -d "\"'\r" || true)"
  echo "${value:-${2:-}}"
}
