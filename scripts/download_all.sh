#!/bin/sh
# three years in parallel, retried until every file is cached
cd "$(dirname "$0")/.."
for y in 2023 2024 2025; do
  ( for i in 1 2 3 4 5 6; do python -u scripts/download.py $y > logs/download_$y.log 2>&1 && break; sleep 120; done ) &
done
wait
tail -n 1 logs/download_20*.log
