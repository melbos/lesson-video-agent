#!/bin/sh
# Downloads the optional brand assets used on slides. They are not stored in this repo:
# the WordPress logo is a trademark of the WordPress Foundation, and Inter has its own licence (SIL OFL 1.1).
set -e
cd "$(dirname "$0")/../assets"
curl -fsSL -o WordPress-logotype-wmark.png https://s.w.org/style/images/about/WordPress-logotype-wmark.png
curl -fsSL -o Inter-latin.woff2 https://wordpress.org/wp-content/mu-plugins/pub-sync/global-fonts/Inter/Inter-latin.woff2
echo "Assets downloaded to $(pwd)"
