#!/bin/bash
# Downloads NSE bhavcopies for sampled dates.
# Old format (with ISIN): pre-July-2020 -> content/historical/EQUITIES/YYYY/MMM/cmDDMMMYYYYbhav.csv.zip
# New format (sec_bhavdata_full, no ISIN): 2020-07 onwards
OUT="$1"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
mkdir -p "$OUT"

OLD_DATES="30JUN2014 31DEC2014 30JUN2015 30JUN2016 02JAN2017 30JUN2017 29JUN2018 04OCT2018 01FEB2019 28JUN2019 31MAR2020 30JUN2020"
for d in $OLD_DATES; do
  yr="${d: -4}"; mon="${d:2:3}"
  f="$OUT/cm${d}bhav.csv"
  [ -s "$f" ] && { echo "skip $d"; continue; }
  url="https://archives.nseindia.com/content/historical/EQUITIES/${yr}/${mon}/cm${d}bhav.csv.zip"
  code=$(curl -s -o "$OUT/tmp.zip" -w "%{http_code}" -H "User-Agent: $UA" "$url")
  if [ "$code" = "200" ]; then unzip -o -q "$OUT/tmp.zip" -d "$OUT" && echo "OK old $d"; else echo "FAIL old $d http=$code"; fi
  sleep 1.2
done

NEW_DATES="30062021 30062022 09102022 30122022 30062023 02012024 07022024 28062024"
for d in $NEW_DATES; do
  f="$OUT/sec_bhavdata_full_$d.csv"
  [ -s "$f" ] && { echo "skip $d"; continue; }
  url="https://archives.nseindia.com/products/content/sec_bhavdata_full_${d}.csv"
  code=$(curl -s -o "$f" -w "%{http_code}" -H "User-Agent: $UA" -H "Accept: text/csv,*/*" "$url")
  if [ "$code" = "200" ]; then echo "OK new $d"; else echo "FAIL new $d http=$code"; rm -f "$f"; fi
  sleep 1.2
done
rm -f "$OUT/tmp.zip"
