#!/usr/bin/env bash
# One full update. Used by GitHub Actions, and works the same on your own computer.
#   scripts/run.sh morning   settle yesterday (if the evening run didn't), cards for today + tomorrow
#   scripts/run.sh evening   settle today, refresh tomorrow's cards
# Cards: The Racing API free plan (needs RACING_API_USERNAME / RACING_API_PASSWORD).
# Results: rpscrape for one day only (~70 races) - well under the volume Racing Post blocks.
set -euo pipefail
cd "$(dirname "$0")/.."
export TZ=Europe/London
PY="${PYTHON:-python3}"
day() { "$PY" -c "import datetime as d; print((d.date.today()+d.timedelta(days=$1)).isoformat())"; }
today="$(day 0)"; yesterday="$(day -1)"; tomorrow="$(day 1)"
rm -rf work && mkdir -p work

settled() { "$PY" -c "import json,sys; d=json.load(open('docs/data/cards/$1.json')); sys.exit(0 if d.get('settled') and len(d.get('results',{})) >= sum(len(m.get('races',[])) for m in d.get('meetings',[])) else 1)" 2>/dev/null; }

settle() {
  if [ ! -f "docs/data/cards/$1.json" ]; then echo "no cards for $1 - nothing to settle"; return; fi
  bash scripts/rp.sh setup >/dev/null || return 1
  bash scripts/rp.sh results "$1" || echo "WARNING: results for $1 incomplete (exit $?) - using what was fetched"
  if ls work/results_*.csv >/dev/null 2>&1; then
    "$PY" -m trends.tracker work/results_*.csv || echo "::warning::Tracker result import failed"
    "$PY" -m trends settle work/results_*.csv
  else
    echo "no results for $1 (no racing, or Racing Post refused the request)"
  fi
  rm -f work/results_*.csv
}

cards() {
  "$PY" scripts/fetch_cards.py "$1" || return 1
  "$PY" -m trends cards "work/cards_$1.json" --date "$2"
}

# Revisit recent completed dates in both modes, including delayed post-midnight runs.
# Bound retries to three days; missing or abandoned races cannot cause an endless crawl.
for offset in -3 -2 -1; do
  past="$(day "$offset")"
  if [ -f "docs/data/cards/$past.json" ] && ! settled "$past"; then
    settle "$past" || echo "::warning::Settlement failed for $past"
  fi
done

case "${1:-morning}" in
  morning)
    cards today "$today" || echo "::warning::Today refresh failed"
    cards tomorrow "$tomorrow" || echo "::warning::Tomorrow refresh failed"
    ;;
  evening)
    # A delayed evening run may execute before the current day has raced.
    if [[ "$(date +%H%M)" > "2139" ]]; then
      settle "$today" || echo "::warning::Settlement failed"
    fi
    if [ ! -s "docs/data/cards/$today.json" ]; then cards today "$today" || echo "::warning::Missing today"; fi
    cards tomorrow "$tomorrow" || echo "::warning::Tomorrow refresh failed"
    ;;
  *) echo "usage: $0 morning|evening" >&2; exit 2 ;;
esac

"$PY" -m trends.declarations || echo "::warning::Horse declaration refresh failed"

"$PY" -m trends.tracker || echo "::warning::Strategy tracker refresh failed"

# Greyhound research runs independently of the horse calculations.
( "$PY" -m pip install --quiet --no-deps --only-binary=:all: --require-hashes --target work/greydeps -r grey/requirements.txt &&
  PYTHONPATH=work/greydeps "$PY" grey/cards.py ) || echo "::warning::Greyhound refresh failed"

# Notify open tabs when this batch is published.
printf '{"version":"%s"}\n' "$(date -u +%s)" > docs/data/refresh.json
