import re, csv
with open("raw_mantis.txt", encoding="utf-8", errors="ignore") as f:
    lines = [ln.strip() for ln in f if ln.strip()]
rows = []
seen = set()
price_pct_re = re.compile(r'^[\d,]+\.\d+\s+[+-]?\d+\.\d+%')
price_only_re = re.compile(r'^[\d,]+\.\d+$')
pct_re = re.compile(r'^[+-]?\d+\.\d+%')
ticker_re = re.compile(r'^[A-Z0-9&-]{2,20}$')
for i in range(2, len(lines)):
    matched = price_pct_re.match(lines[i]) or (
        price_only_re.match(lines[i]) and i + 1 < len(lines) and pct_re.match(lines[i + 1])
    )
    if matched:
        sector = lines[i - 1]
        ticker = lines[i - 2]
        if ticker_re.match(ticker) and (sector, ticker) not in seen:
            seen.add((sector, ticker))
            rows.append((sector, ticker))
with open("sectors.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Sector", "Symbol"])
    w.writerows(rows)
print(f"Extracted {len(rows)} stocks across {len(set(r[0] for r in rows))} sectors into sectors.csv")
if len(rows) == 0:
    print("--- First 10 lines of raw_mantis.txt ---")
    for ln in lines[:10]:
        print(repr(ln))
