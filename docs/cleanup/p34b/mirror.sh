#!/bin/sh
# mirror kit/kitcore and scripts/kit.py into .kit, removing pieces that no longer exist
cd "$(git rev-parse --show-toplevel)"
cp scripts/kit.py .kit/kit.py
for f in kit/kitcore/*.py; do cmp -s "$f" ".kit/kitcore/$(basename $f)" || cp "$f" .kit/kitcore/; done
for f in .kit/kitcore/kitpy_*.py; do [ -e "$f" ] || continue; [ -f "kit/kitcore/$(basename $f)" ] || git rm -q "$f"; done
