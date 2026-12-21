#!/bin/bash
# Picks the right installer for this computer (Mac or Linux).
here="$(cd "$(dirname "$0")" && pwd)"
if [ "$(uname -s)" = "Darwin" ]; then exec bash "$here/mac/install.sh"; else exec bash "$here/linux/install.sh"; fi
