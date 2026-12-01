#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python3 tests/run_full_suite.py --install
