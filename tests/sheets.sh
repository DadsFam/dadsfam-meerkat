#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# Side-by-side sheets: stock ungoogled-chromium | DadsFam Meerkat | DadsFam Browser 3.0.0, one row per page.
#   tests/sheets.sh MODE STOCK_DIR MEERKAT_DIR REF_DIR OUT.png
# REF_DIR holds DadsFam Browser 3.0.0's pictures as start-MODE.png, panel-MODE.png, report-MODE.png, rail-MODE.png and
# blocked-light.png (3.0.0's blocked page has a single look).
mode="$1" stock="$2" meerkat="$3" ref="$4" out="$5"
tmp="$(mktemp -d)"
bg="#eef1f8"; fg="#1b2340"
[ "$mode" = dark ] && bg="#0b0f1e" && fg="#e6e9f5"
magick -size 1440x900 "xc:$bg" -fill "$fg" -font DejaVu-Sans -pointsize 34 -gravity center \
  -annotate 0 "Stock ungoogled-chromium has no report page.\nuBlock Origin's popup only shows this page's count\nand a total since it was installed." \
  "$tmp/no-report.png"
blocked_ref="$ref/blocked-light.png" blocked_note="DadsFam Browser 3.0.0 (one look for light and dark)"
[ "$mode" = light ] && blocked_note="DadsFam Browser 3.0.0"
montage -background "$bg" -fill "$fg" -font DejaVu-Sans -pointsize 19 \
  -label "Start page: stock (new tab)" "$stock/start.png" \
  -label "Start page: DadsFam Meerkat" "$meerkat/start.png" \
  -label "Start page: DadsFam Browser 3.0.0" "$ref/start-$mode.png" \
  -label "Shield panel: stock (uBlock Origin's popup)" "$stock/panel.png" \
  -label "Shield panel: DadsFam Meerkat" "$meerkat/panel.png" \
  -label "Shield panel: DadsFam Browser 3.0.0" "$ref/panel-$mode.png" \
  -label "Report: stock has none" "$tmp/no-report.png" \
  -label "Report: DadsFam Meerkat" "$meerkat/report.png" \
  -label "Report: DadsFam Browser 3.0.0" "$ref/report-$mode.png" \
  -label "Rail: stock (its own side panel)" "$stock/rail.png" \
  -label "Rail: DadsFam Meerkat" "$meerkat/rail.png" \
  -label "Rail: DadsFam Browser 3.0.0 (Shield open)" "$ref/rail-$mode.png" \
  -label "Blocked page: stock (uBlock Origin's)" "$stock/blocked.png" \
  -label "Blocked page: DadsFam Meerkat" "$meerkat/blocked.png" \
  -label "Blocked page: $blocked_note" "$blocked_ref" \
  -tile 3x5 -geometry 720x450+12+10 "$tmp/sheet.png"
magick "$tmp/sheet.png" -background "$bg" -fill "$fg" -font DejaVu-Sans-Bold -pointsize 30 -gravity north \
  -splice 0x64 -annotate +0+16 "Stock ungoogled-chromium  |  DadsFam Meerkat 1.0.0  |  DadsFam Browser 3.0.0   ($mode)" "$out"
rm -rf "$tmp"
echo "sheet: $out"
