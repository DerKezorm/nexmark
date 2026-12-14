#!/usr/bin/env bash
# The extension's symbols as PNG (16/32/48/128 and the three states of the toolbar symbol, MARK-13 AC-5), from the
# SVG sources in icons/src. Below 24 px the simple form of the mark. Needs rsvg-convert (librsvg).
set -euo pipefail
cd "$(dirname "$0")/.."
src=icons/src
for size in 16 32; do
  rsvg-convert -w "$size" -h "$size" "$src/simple.svg" -o "icons/icon-$size.png"
  for state in none saved changed; do
    rsvg-convert -w "$size" -h "$size" "$src/state-$state.svg" -o "icons/state-$state-$size.png"
  done
done
for size in 48 128; do
  rsvg-convert -w "$size" -h "$size" "$src/full.svg" -o "icons/icon-$size.png"
done
rsvg-convert -w 128 -h 128 "$src/full.svg" -o store/icon-128.png
for name in promo-small promo-marquee; do
  [ -f "store/$name.svg" ] && rsvg-convert "store/$name.svg" -o "store/$name.png"
done
echo "icons done"
