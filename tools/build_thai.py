"""Builds the Thai equity fund (THBFUND, THB base) entirely from SIMULATED data.
No holding statement or market data is used. Holdings, quantities, book costs, price history and the
benchmark constituents are generated from a fixed seed, so the build is reproducible.
Outputs:
  public/data/Portfolio_Thai.xlsx          holdings in the mPower position-report layout
  public/data/thai_data.json               THB price series (holdings and benchmark constituents) and the benchmark definition
  public/data/Benchmark_SET_TRI.xlsx       benchmark workbook
Benchmark: SET Total Return Index (THB) approximated by its top-10 constituents, weights rescaled to 100%.
Benchmark prices are simulated with a stated drift; they are not market data.
Run: python3 tools/build_thai.py"""
import json, math, random, zlib, datetime
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
OUT_XLSX = ROOT / "public/data/Portfolio_Thai.xlsx"
OUT_JSON = ROOT / "public/data/thai_data.json"
OUT_BM = ROOT / "public/data/Benchmark_SET_TRI.xlsx"
PF_LABEL = "THBFUND"
BASE = "THB"
NAV_TARGET = 1_000_000_000            # THB, simulated fund size
VAL_DATE = datetime.date(2026, 11, 30)
START = datetime.date(2023, 8, 1)      # ~3 years of weekdays: 500-day VaR lookback + 250-day backtest
REPORT_START = "2025-12-01"           # performance reported from here; earlier history feeds VaR/backtest only
BAND = 0.10                           # holdings stay within +/-10% of their valuation price
BENCH_DRIFT = 0.05                    # stated annual drift of the benchmark constituents (assumption, not a market figure)
HDR_FILL = PatternFill("solid", fgColor="19395C"); HDR_FONT = Font(bold=True, color="FFFFFF")

# Fund holdings: code, name, sector, target weight %, simulated valuation price (THB, approximate level)
HOLDINGS = [
 ("PTT",    "PTT Public Company",                 "Energy",                  10, 33.00),
 ("PTTEP",  "PTT Exploration and Production",     "Energy",                   5, 125.00),
 ("TOP",    "Thai Oil",                           "Energy",                   3, 30.00),
 ("AOT",    "Airports of Thailand",               "Industrials",              8, 60.00),
 ("CPALL",  "CP ALL",                             "Consumer Staples",         7, 52.00),
 ("KBANK",  "Kasikornbank",                       "Financials",               7, 150.00),
 ("SCB",    "SCB X",                              "Financials",               6, 115.00),
 ("BBL",    "Bangkok Bank",                       "Financials",               6, 130.00),
 ("KTB",    "Krung Thai Bank",                    "Financials",               5, 22.00),
 ("BDMS",   "Bangkok Dusit Medical Services",     "Health Care",              6, 24.00),
 ("BH",     "Bumrungrad Hospital",                "Health Care",              4, 180.00),
 ("ADVANC", "Advanced Info Service",              "Communication Services",   7, 290.00),
 ("INTUCH", "Intouch Holdings",                   "Communication Services",   4, 75.00),
 ("GULF",   "Gulf Development",                   "Utilities",                6, 48.00),
 ("CPN",    "Central Pattana",                    "Real Estate",              4, 52.00),
 ("SCC",    "Siam Cement",                        "Materials",                5, 230.00),
 ("DELTA",  "Delta Electronics (Thailand)",       "Information Technology",   7, 120.00),
]
SIGMA = {"Energy": 0.28, "Industrials": 0.24, "Consumer Staples": 0.18, "Financials": 0.22, "Health Care": 0.20,
         "Communication Services": 0.20, "Utilities": 0.18, "Real Estate": 0.25, "Materials": 0.27,
         "Information Technology": 0.34}

# SET Total Return Index: top-10 constituents (approximate weights, not a factsheet).
# ticker (must be a holding code), name, country, currency, sector, approximate index weight %
TOP10 = [
 ("PTT",    "PTT Public Company",               "Thailand", "THB", "Energy",                  9.5),
 ("AOT",    "Airports of Thailand",             "Thailand", "THB", "Industrials",             7.0),
 ("CPALL",  "CP ALL",                           "Thailand", "THB", "Consumer Staples",        6.0),
 ("KBANK",  "Kasikornbank",                     "Thailand", "THB", "Financials",              5.5),
 ("SCB",    "SCB X",                            "Thailand", "THB", "Financials",              5.0),
 ("BDMS",   "Bangkok Dusit Medical Services",   "Thailand", "THB", "Health Care",             4.0),
 ("ADVANC", "Advanced Info Service",            "Thailand", "THB", "Communication Services",  4.0),
 ("GULF",   "Gulf Development",                 "Thailand", "THB", "Utilities",               3.5),
 ("PTTEP",  "PTT Exploration and Production",   "Thailand", "THB", "Energy",                  3.5),
 ("CPN",    "Central Pattana",                  "Thailand", "THB", "Real Estate",             3.0),
]
INDEX_TOTAL = sum(t[5] for t in TOP10)   # 51.0; weights are divided by this so the benchmark sums to 100%


def dates_list():
    out, d = [], START
    while d <= VAL_DATE:
        if d.weekday() < 5: out.append(d.isoformat())
        d += datetime.timedelta(days=1)
    return out


def simulate_bounded(key, anchor, sector, dates):
    """Holdings: a daily random path kept within +/-BAND of the valuation price, ending on it."""
    rng = random.Random(zlib.crc32(("H:" + key).encode()))
    s = SIGMA.get(sector, 0.24) / math.sqrt(252)
    lo, hi = anchor * (1 - BAND), anchor * (1 + BAND)
    p = [anchor * (1 + rng.uniform(-BAND, BAND))]
    for _ in range(len(dates) - 1):
        x = p[-1] * math.exp(rng.gauss(0, s))
        while x < lo or x > hi:               # reflect back into the band
            x = 2 * lo - x if x < lo else 2 * hi - x
        p.append(x)
    p[-1] = anchor
    return [round(x, 6) for x in p]


def simulate_drift(key, anchor, sector, n, drift):
    """Benchmark constituents: random walk with the stated drift, ending on the anchor level."""
    rng = random.Random(zlib.crc32(key.encode()))
    s = SIGMA.get(sector, 0.24) / math.sqrt(252)
    mu = math.log(1 + drift) / 252
    lvl = [1.0]
    for _ in range(n - 1): lvl.append(lvl[-1] * math.exp(mu + rng.gauss(0, s)))
    scale = anchor / lvl[-1]
    return [round(x * scale, 6) for x in lvl]


def main():
    dates = dates_list(); n = len(dates)
    anchor = {h[0]: h[4] for h in HOLDINGS}
    sector = {h[0]: h[2] for h in HOLDINGS}

    # ---------- holdings: quantity in board lots of 100 sized to the target weight of a THB 1bn fund ----------
    holding_rows = []
    for code, name, sec, w, px in HOLDINGS:
        qty = max(100, round(w / 100 * NAV_TARGET / px / 100) * 100)
        rng = random.Random(zlib.crc32(("C:" + code).encode()))
        avg = px * rng.uniform(0.75, 1.10)               # simulated average cost
        mv = qty * px
        holding_rows.append(dict(code=code, name=name, sector=sec, ccy=BASE, qty=qty, price=px,
                                 book=round(qty * avg, 2), mv=round(mv, 2)))
    nav = sum(r["mv"] for r in holding_rows)

    # ---------- benchmark constituents: SET TRI top-10, rescaled to 100% ----------
    bm = [dict(ticker=t[0], name=t[1], country=t[2], currency=t[3], sector=t[4], idx_w=t[5],
               weight=t[5] / INDEX_TOTAL, anchor=anchor[t[0]]) for t in TOP10]
    assert abs(sum(b["weight"] for b in bm) - 1) < 1e-9

    # ---------- price history ----------
    series = {}
    for code in anchor:
        series[code] = simulate_bounded(code, anchor[code], sector[code], dates)
    bm_series = {}
    for b in bm:
        key = "BM:" + b["ticker"]
        bm_series[key] = simulate_drift(key, b["anchor"], sector[b["ticker"]], n, BENCH_DRIFT)
        b["key"] = key
    index = [0.0] * n
    for b in bm:
        p = bm_series[b["key"]]
        for i in range(n): index[i] += b["weight"] * p[i] / p[0]
    series.update(bm_series)
    series["SETTRI"] = [round(100 * x, 6) for x in index]

    OUT_JSON.write_text(json.dumps({
        "source": "Simulated: no holding statement or market data used. Holdings history is simulated within +/-10% of valuation prices.",
        "base": BASE, "valuationDate": VAL_DATE.isoformat(), "reportStart": REPORT_START, "fx": {BASE: 1.0},
        "dates": dates, "series": series,
        "benchmarkAssumptions": {"annualDrift": BENCH_DRIFT, "pricesSimulated": True,
                                 "note": "Benchmark constituent prices and weights are simulated approximations of the SET index top 10"},
        "benchmark": {"id": "SETTRI", "name": "SET Total Return Index (THB), top-10 constituents",
                      "source": "Simulated approximation of the SET Total Return Index top 10 (not a factsheet)", "priceHistory": True,
                      "constituents": [{"ticker": b["ticker"], "name": b["name"], "sector": sector[b["ticker"]],
                                        "country": b["country"], "currency": b["currency"], "weight": round(b["weight"], 8),
                                        "factsheetWeight": b["idx_w"], "anchorLocal": b["anchor"], "priceIsSimulated": True,
                                        "floatCapUsdBn": None,
                                        "priceStatus": "Simulated: valuation-price anchor, %d%% p.a. drift assumption" % round(BENCH_DRIFT * 100),
                                        "yahoo": b["key"]} for b in bm]},
    }, separators=(",", ":")))
    write_benchmark_xlsx(bm, sector, dates, bm_series, series["SETTRI"])

    # ---------- holdings workbook (mPower position-report layout; no cash line) ----------
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Holdings"
    hdr = ["Security", "Security Name", "Book Cost in Transaction Currency", "Market Value in Transaction Currency",
           "Portfolio", "Transaction Currency", "Quantity", "Market Price", "Sector", "Portfolio Currency",
           "Book Cost in Portfolio Currency", "Market Value in Portfolio Currency"]
    ws.append(hdr)
    for c in ws[1]: c.fill = HDR_FILL; c.font = HDR_FONT; c.alignment = Alignment(wrap_text=True)
    ws.append(["Asset Class:ORD - Ordinary Shares"]); ws.cell(row=2, column=1).font = Font(bold=True, color="19395C")
    for r in holding_rows:
        ws.append([r["code"], r["name"], r["book"], r["mv"], PF_LABEL, r["ccy"], r["qty"], r["price"], r["sector"], BASE, r["book"], r["mv"]])
    for row in ws.iter_rows(min_row=3, min_col=3, max_col=4):
        for c in row: c.number_format = "#,##0.00"
    for i, w in enumerate([12, 36, 26, 30, 14, 14, 16, 12, 24, 16, 26, 30], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    wb.save(OUT_XLSX)
    print(f"wrote {OUT_XLSX} ({len(holding_rows)} holdings, NAV THB {nav:,.0f}), {OUT_JSON}, {OUT_BM}")
    print("benchmark:", [(b["ticker"], round(b["weight"] * 100, 2)) for b in bm])


def write_benchmark_xlsx(bm, sector, dates, bm_series, index_series):
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Benchmark_Constituents"
    hdr = ["Ticker", "Security Name", "Country", "Currency", "Sector", "Index Weight, Approx. (%)",
           "Benchmark Weight, Rescaled to 100% (%)", "Valuation Price (THB)", "Price Data Status", "Held in THBFUND"]
    ws.append(hdr)
    for c in ws[1]: c.fill = HDR_FILL; c.font = HDR_FONT; c.alignment = Alignment(wrap_text=True)
    first = 2
    for b in bm:
        ws.append([b["ticker"], b["name"], b["country"], b["currency"], sector[b["ticker"]], b["idx_w"], None, b["anchor"],
                   "Simulated, %d%% p.a. drift assumption" % round(BENCH_DRIFT * 100), "Yes"])
    last = ws.max_row
    for r in range(first, last + 1):
        ws.cell(row=r, column=7, value=f"=F{r}/SUM($F${first}:$F${last})*100")
    ws.append(["TOTAL", "", "", "", "", f"=SUM(F{first}:F{last})", f"=SUM(G{first}:G{last})"])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    for row in ws.iter_rows(min_row=first, max_row=ws.max_row, min_col=6, max_col=7):
        for c in row: c.number_format = "0.00"
    for i, w in enumerate([12, 36, 14, 12, 24, 22, 30, 22, 40, 14], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"

    ts = wb.create_sheet("Benchmark_Daily_THB")
    ts.append(["Date", "Index (rebased 100)"] + [b["ticker"] + " (THB)" for b in bm])
    for c in ts[1]: c.fill = HDR_FILL; c.font = HDR_FONT
    for i, d in enumerate(dates):
        ts.append([d, index_series[i]] + [round(bm_series[b["key"]][i], 6) for b in bm])
    ts.freeze_panes = "B2"
    ts.column_dimensions["A"].width = 12
    last_r = ts.max_row
    ts.cell(row=last_r + 2, column=1, value="Index return over the period").font = Font(bold=True)
    start_row = 2 + dates.index(REPORT_START)
    ts.cell(row=last_r + 2, column=2, value=f"=B{last_r}/B{start_row}-1").number_format = "0.00%"
    ts.cell(row=last_r + 3, column=1, value=f"Report period from {REPORT_START}; earlier rows are simulated history for VaR and backtest.")

    sec = wb.create_sheet("Sector_Weights")
    sec.append(["Sector", "Benchmark Weight (%)"])
    for c in sec[1]: c.fill = HDR_FILL; c.font = HDR_FONT
    for s_ in sorted({sector[b["ticker"]] for b in bm}):
        r = sec.max_row + 1
        sec.append([s_, f"=SUMIF(Benchmark_Constituents!$E${first}:$E${last},A{r},Benchmark_Constituents!$G${first}:$G${last})"])
    sec.column_dimensions["A"].width = 26; sec.column_dimensions["B"].width = 22

    nt = wb.create_sheet("Notes")
    for line in [
        "Everything in this workbook is SIMULATED. No market data or statement was used.",
        "Benchmark: SET Total Return Index (THB) approximated by its top 10 names, with approximate index weights.",
        "Index weights total %.1f%%; each weight is divided by that total so the benchmark sums to 100%%." % INDEX_TOTAL,
        "Benchmark prices: random walk with a %d%% a year drift assumption. The realised return is not targeted." % round(BENCH_DRIFT * 100),
        "Benchmark_Daily_THB holds the daily index. Sector and currency attribution use this series.",
    ]: nt.append([line])
    nt.column_dimensions["A"].width = 140
    wb.save(OUT_BM)


if __name__ == "__main__":
    main()
