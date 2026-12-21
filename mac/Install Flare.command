#!/bin/bash
# Double-click this to install Flare on a Mac.
here="$(cd "$(dirname "$0")" && pwd)"
for f in "$here/mac/install.sh" "$here/install.sh"; do
  if [ -f "$f" ]; then bash "$f"; echo; echo "You can close this window."; exit; fi
done
echo "Keep this file inside the unzipped Flare folder and try again."
