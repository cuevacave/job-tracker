#!/bin/bash
cd "$(dirname "$0")" || exit 1
clear
if [ ! -x app/.venv/bin/python ]; then echo "Run Setup first."; read -n1 -r; exit 1; fi
# First run (Check Email has never saved anything): suggest a preview.
DEF=$(app/.venv/bin/python -c "import json; print(2 if json.load(open('app/state.json')).get('last_run') else 1)" 2>/dev/null)
DEF=${DEF:-1}
echo "  1 = preview (shows what would change; changes nothing)"
echo "  2 = check and update the tracker"
echo "  3 = look further back, once (adds applications from before you used the tracker)"
read -r -p "  Choose [$DEF]: " c
c=${c:-$DEF}
if [ "$c" = "3" ]; then
  read -r -p "  Start from which date? (like 2026-08-01): " since
  [ -z "$since" ] && { echo "  No date given. Nothing was done."; read -n1 -r; exit 0; }
  read -r -p "  Preview first? (y/n) [y]: " pv
  if [ "${pv:-y}" = "y" ]; then
    app/.venv/bin/python app/check_email.py --preview --since "$since" || { read -n1 -r; exit 1; }
    [ -f app/debug/email_preview.csv ] && open app/debug/email_preview.csv
    echo
    read -r -p "  Now update the tracker with this? (y/n) " go
    [ "$go" = "y" ] || exit 0
  fi
  app/.venv/bin/python app/check_email.py --since "$since"
  echo
  read -r -p "  Open the tracker now? (y/n) " ans
  [ "$ans" = "y" ] && open Job_Tracker.xlsx
  exit 0
fi
if [ "$c" = "1" ]; then
  app/.venv/bin/python app/check_email.py --preview
  echo
  read -r -p "  Open the full list now? (y/n) " ans
  [ "$ans" = "y" ] && [ -f app/debug/email_preview.csv ] && open app/debug/email_preview.csv
  exit 0
fi
app/.venv/bin/python app/check_email.py
echo
read -r -p "  Open the tracker now? (y/n) " ans
[ "$ans" = "y" ] && open Job_Tracker.xlsx
