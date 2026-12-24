#!/bin/bash
set -e  # don't install if the build fails
cd "$(dirname "$0")"

.venv/bin/python3 -m PyInstaller --noconfirm "PDF Compositor.spec"

# Replace (not merge into) the installed copy, so no stale files linger.
rm -rf "/Applications/PDF Compositor.app"
ditto "dist/PDF Compositor.app" "/Applications/PDF Compositor.app"

# "Open in PDF Compositor" in the PDF menu of every print dialog: a symlink to
# the app, like Apple's own "Send in Mail" in /System/Library/PDF Services.
service="$HOME/Library/PDF Services/Open in PDF Compositor"
mkdir -p "$HOME/Library/PDF Services"
if [ -e "$service" ] && [ ! -L "$service" ]; then
  echo "Not replacing $service: it is not a symlink."
else
  ln -sfn "/Applications/PDF Compositor.app" "$service"
fi

# QUIET=1: don't bring Finder to the front (automated builds).
[ -n "$QUIET" ] || open ./dist
