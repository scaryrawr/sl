#!/usr/bin/env bash
set -euo pipefail

sudo dnf install -y dnf-plugins-core cargo @c-development @rpm-development-tools rpkg

"$(dirname "$0")/../onCreateCommand.sh"