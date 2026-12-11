"""Build the 30-stock evaluation universe from S&P 500 membership on 2019-01-01 (decision U-1).

Rule (fixed 2026-11-27, before any signal or backtest result existed):
  1. Constituents = S&P 500 members on the last membership record on/before 2019-01-01
     (fja05680/sp500 "Historical Components & Changes", MIT licence; preserved in bronze/universe).
  2. Always include the 8-stock development subset (AAPL MSFT NVDA JPM AMZN XOM JNJ TSLA).
     Note: TSLA was NOT an S&P 500 member in 2019 (added 2020-12-21); it is retained only because
     the approved decision keeps the development subset. It is flagged in the output.
  3. Add the 22 constituents with the highest mean daily dollar volume (close x volume) in
     calendar 2018, i.e. using only information available at the start of the study.
     One share class per company (GOOG/GOOGL: keep the higher).
  4. Constituents whose 2018 prices cannot be retrieved are listed (survivorship disclosure)
     and are not silently dropped from the report.

Outputs:
  config/universe_2019_top30.csv
  bronze/universe/universe_selection.<stamp>.json   (full ranking + unavailable list)

Usage: python scripts/build_universe.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402
import yfinance as yf  # noqa: E402

from alpha_engine.config.settings import AppConfig  # noqa: E402
from alpha_engine.utils.bronze_io import write_json_snapshot  # noqa: E402

DEV = ["AAPL", "MSFT", "NVDA", "JPM", "AMZN", "XOM", "JNJ", "TSLA"]
AS_OF = "2019-01-01"
N_TOTAL = 30
# Pure symbol changes since 2019 (same legal entity, renamed) needed to fetch the same company's
# history today. ACQUIRED companies are deliberately NOT mapped to their acquirer (that would
# splice another company's prices in); they are reported as unavailable (survivorship disclosure).
RENAMES = {"FB": "META", "ANTM": "ELV", "BBT": "TFC", "CBS": "PARA", "COG": "CTRA", "HRS": "LHX",
           "KORS": "CPRI", "WLTW": "WTW", "FISV": "FI", "ABC": "COR", "RE": "EG", "PKI": "RVTY",
           "SYMC": "GEN", "DWDP": "DD", "UTX": "RTX", "HCP": "DOC", "DISCA": "WBD", "CTL": "LUMN",
           "TMK": "GL", "ARNC": "HWM", "BLL": "BALL", "JEC": "J", "LB": "BBWI"}
SHARE_CLASS_GROUPS = [{"GOOG", "GOOGL"}, {"DISCA", "DISCK"}, {"FOX", "FOXA"}, {"NWS", "NWSA"}, {"UA", "UAA"}]


def constituents_as_of(path: Path, as_of: str):
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"])
    row = df[df["date"] <= as_of].sort_values("date").iloc[-1]
    return row["date"].strftime("%Y-%m-%d"), sorted(set(str(row["tickers"]).split(",")))


def main():
    cfg = AppConfig.load()
    ubronze = cfg.storage.bronze_path / "universe"
    snap_date, members = constituents_as_of(ubronze / "SandP_500_Historical_Components_and_Changes_Updated.csv", AS_OF)
    print(f"{len(members)} constituents on membership record {snap_date}")

    data_sym = {t: RENAMES.get(t, t).replace(".", "-") for t in members}
    syms = sorted(set(data_sym.values()) | set(DEV))
    dv, unavailable = {}, []
    for i in range(0, len(syms), 50):  # chunked, sequential (CPU/network friendly)
        batch = syms[i:i + 50]
        px = yf.download(batch, start="2018-01-01", end="2019-01-01", auto_adjust=False,
                         progress=False, threads=False, group_by="ticker")
        for s in batch:
            try:
                sub = px[s] if isinstance(px.columns, pd.MultiIndex) else px
                d = (sub["Close"] * sub["Volume"]).dropna()
                if len(d) < 200:
                    raise ValueError(f"only {len(d)} days")
                dv[s] = float(d.mean())
            except Exception as e:  # noqa: BLE001
                unavailable.append({"data_symbol": s, "reason": str(e)[:120]})

    # Batch downloads fail transiently; retry each failure individually before declaring it unavailable
    import time
    still = []
    for u in unavailable:
        s = u["data_symbol"]
        time.sleep(1.0)
        try:
            sub = yf.download(s, start="2018-01-01", end="2019-01-01", auto_adjust=False,
                              progress=False, threads=False, multi_level_index=False)
            d = (sub["Close"] * sub["Volume"]).dropna()
            if len(d) < 200:
                raise ValueError(f"only {len(d)} days")
            dv[s] = float(d.mean())
        except Exception as e:  # noqa: BLE001
            still.append({"data_symbol": s, "reason": str(e)[:120]})
    unavailable = still

    rank = []
    for t in members:
        s = data_sym[t]
        rank.append({"ticker_2019": t, "data_symbol": s, "dollar_volume_2018": dv.get(s),
                     "data_available": s in dv})
    rk = pd.DataFrame(rank).sort_values("dollar_volume_2018", ascending=False, na_position="last")
    # one share class per company
    drop = set()
    for g in SHARE_CLASS_GROUPS:
        present = rk[rk.ticker_2019.isin(g) & rk.data_available]
        if len(present) > 1:
            drop |= set(present.ticker_2019.iloc[1:])
    cand = rk[rk.data_available & ~rk.ticker_2019.isin(drop) & ~rk.data_symbol.isin(DEV)]
    extra = cand.head(N_TOTAL - len(DEV))

    # Survivorship disclosure: unavailable constituents, with no 2018 dollar volume to rank them
    unavail_members = rk[~rk.data_available][["ticker_2019", "data_symbol"]].to_dict("records")

    ciks = json.loads((cfg.storage.cache_path / "sec_company_tickers.json").read_text(encoding="utf-8"))
    rows = []
    for t in DEV + list(extra.data_symbol):
        r = rk[rk.data_symbol == t]
        t19 = r.ticker_2019.iloc[0] if len(r) else t
        info = {}
        try:
            info = yf.Ticker(t).get_info()
        except Exception:  # noqa: BLE001
            pass
        rows.append({
            "ticker": t, "ticker_2019": t19,
            "company_name": info.get("longName") or info.get("shortName") or t,
            "cik": ciks.get(t.replace("-", "."), ciks.get(t, "")),
            "sector": info.get("sector") or "Unknown",
            "dev_subset": t in DEV,
            "sp500_member_2019_01_01": t19 in members,
            "dollar_volume_2018": dv.get(t),
            "selection_reason": "development subset (approved decision)" if t in DEV
            else "top-22 2018 mean daily dollar volume among 2019-01-01 constituents",
        })
    out = pd.DataFrame(rows)
    out.to_csv(ROOT / "config" / "universe_2019_top30.csv", index=False)
    write_json_snapshot(ubronze, "universe_selection", {
        "rule": __doc__, "membership_record_date": snap_date, "n_constituents": len(members),
        "selected": rows, "ranking": rk.to_dict("records"), "share_class_dropped": sorted(drop),
        "unavailable_constituents": unavail_members, "unavailable_symbols": unavailable,
        "source": "https://github.com/fja05680/sp500 (MIT)",
    })
    print(out[["ticker", "ticker_2019", "company_name", "cik", "sector", "dev_subset",
               "sp500_member_2019_01_01", "dollar_volume_2018"]].to_string())
    print(f"unavailable constituents: {len(unavail_members)}:", [u["ticker_2019"] for u in unavail_members])
    top_unavail = [u for u in unavail_members]
    print("NOTE: unavailable names cannot be ranked; see snapshot for survivorship disclosure.")


if __name__ == "__main__":
    main()
