#!/usr/bin/env bash
BASE="${1:-http://localhost:5000}"
ROUNDS="${2:-20}"

for i in $(seq 1 "$ROUNDS"); do
  curl -s -X POST "$BASE/notes" -H 'Content-Type: application/json' \
       -d "{\"title\":\"Note $i\",\"content\":\"created by traffic script\"}" > /dev/null
  curl -s "$BASE/notes" > /dev/null
  curl -s "$BASE/notes/1" > /dev/null
  curl -s "$BASE/notes/99999" > /dev/null
  curl -s -X POST "$BASE/notes" -H 'Content-Type: application/json' -d '{}' > /dev/null
  if (( i % 4 == 0 )); then curl -s "$BASE/demo/error" > /dev/null; fi
  if (( i % 7 == 0 )); then curl -s "$BASE/demo/slow" > /dev/null; fi
  sleep 0.3
done
echo "Done: $ROUNDS rounds sent to $BASE"
