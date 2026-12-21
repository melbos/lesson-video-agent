#!/bin/sh
# Downloads the optional brand assets used on slides. They are not stored in this repo:
# the WordPress logo is a trademark of the WordPress Foundation, and Inter and EB Garamond have their own licence (SIL OFL 1.1).
# EB Garamond is the serif used on the Training team's title card template and Learn WordPress lesson slides.
set -e
cd "$(dirname "$0")/../assets"
curl -fsSL -o WordPress-logotype-wmark.png https://s.w.org/style/images/about/WordPress-logotype-wmark.png
curl -fsSL -o Inter-latin.woff2 https://wordpress.org/wp-content/mu-plugins/pub-sync/global-fonts/Inter/Inter-latin.woff2
curl -fsSL -o EBGaramond.ttf "https://raw.githubusercontent.com/google/fonts/main/ofl/ebgaramond/EBGaramond%5Bwght%5D.ttf"
echo "Assets downloaded to $(pwd)"
