#!/usr/bin/env bash
# Shared venv bootstrap: creates a --system-site-packages venv (so system
# PyGObject/WebKitGTK are visible) and installs the given requirements.
# Usage: source this file; ensure_venv <venv_dir> <requirements_file>

ensure_venv() {
  local target="$1"
  local reqs="$2"

  if [[ ! -x "$target/bin/python" ]]; then
    if python3 -m ensurepip --version >/dev/null 2>&1; then
      python3 -m venv --system-site-packages "$target"
    else
      # Debian/Ubuntu without python3-venv: create without pip, bootstrap below.
      python3 -m venv --system-site-packages --without-pip "$target"
    fi
  fi

  if ! "$target/bin/python" -m pip --version >/dev/null 2>&1; then
    local tmp
    tmp="$(mktemp -d)"
    curl -fsSL https://bootstrap.pypa.io/get-pip.py -o "$tmp/get-pip.py"
    "$target/bin/python" "$tmp/get-pip.py" -q
    rm -rf "$tmp"
  fi

  "$target/bin/python" -m pip install -q --upgrade pip
  "$target/bin/python" -m pip install -q -r "$reqs"
}
