#!/usr/bin/env python3
"""public_brief.py, version 1.2 (Dec 8 2026; 1.1 leaves vacant lots out of homes for sale;
1.2 adds the count of active Compass private exclusives, kept out of homes for sale).

Builds the public Daily Market Brief data file for jorgeguanche.com from the
files the morning sync has already made and checked. Counts and medians only.
It never reads activity.csv, so no address can reach the public file.

Usage:
  python3 -I public_brief.py <dash_dir> <rates.json|none> <previous brief.json|none> <out.json> [YYYY-MM-DD]

  dash_dir   folder holding snapshot.csv and trend.csv (that morning's files)
  rates      the saved brief/rates record (any JSON holding the "week,rate30" csv), or "none"
  previous   yesterday's public brief.json (for the label hold and the change guard), or "none"
  date       the date the snapshot must carry (default: today in Miami)

Prints one JSON line: {"ok": true|false, "errors": [...], "warnings": [...], "summary": {...}}.
Writes <out.json> only when ok is true. Exit code 0 when ok, 1 when not.

Rules (Jorge, Dec 2026):
  - Single-family homes, eight neighborhoods, placed by the site's map boundaries.
  - Vacant lots are not homes for sale: the public count is the snapshot's active
    minus active_land, today and in the month in progress. Months of supply in the
    snapshot is already homes only. Jorge's own dashboard keeps showing lots; this
    script changes nothing there.
  - Months of supply: under 4 seller's, 4 to 6 balanced, over 6 buyer's.
  - A market label needs 30 or more sales in the six months behind it; otherwise "few".
  - A label changes only after the new reading has held three mornings in a row.
  - A price figure built on fewer than 20 sales is flagged small; a price direction
    needs 20 or more sales in both periods and a range that stays on one side of zero.
  - No median is published on fewer than 5 sales. No pooled price for all eight.
"""
import csv, datetime, json, os, re, sys

VERSION = 1
AREAS = [("GH", "Glenvar Heights", "glenvar-heights"), ("CG", "Coral Gables", "coral-gables"),
         ("CO", "Coconut Grove", "coconut-grove"), ("HP", "High Pines + Ponce-Davis", "high-pines-ponce-davis"),
         ("KD", "Kendall", "kendall"), ("PB", "Palmetto Bay", "palmetto-bay"),
         ("PC", "Pinecrest", "pinecrest"), ("SM", "South Miami", "south-miami")]
CODES = [a[0] for a in AREAS] + ["ALL"]
LABEL_MIN_SALES, SMALL_N, MEDIAN_MIN_N, HOLD_DAYS = 30, 20, 5, 3
SOURCE = "MLS data through the Compass app"
RATE_SOURCE = "Freddie Mac Primary Mortgage Market Survey, U.S. weekly average"
SCOPE = "Single-family homes in eight southwest Miami-Dade neighborhoods"


def num(v, kind=float):
    if v is None or str(v).strip() == "":
        return None
    x = float(v)
    return int(round(x)) if kind is int else x


def raw_label(ms, n6):
    if ms is None or n6 is None or n6 < LABEL_MIN_SALES:
        return "few"
    return "seller" if ms < 4 else ("buyer" if ms > 6 else "balanced")


def find_rates_csv(obj):
    if isinstance(obj, str):
        return obj if obj.lstrip().startswith("week,rate30") else None
    if isinstance(obj, dict):
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            r = find_rates_csv(v)
            if r:
                return r
    return None


def main(argv):
    errors, warnings = [], []
    if len(argv) < 5:
        print(json.dumps({"ok": False, "errors": ["usage: dash_dir rates previous out [date]"]}))
        return 1
    dash, rates_path, prev_path, out_path = argv[1:5]
    if len(argv) > 5:
        today = argv[5]
    else:
        try:
            from zoneinfo import ZoneInfo
            today = datetime.datetime.now(ZoneInfo("America/New_York")).date().isoformat()
        except Exception:
            today = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5)).date().isoformat()
    d_today = datetime.date.fromisoformat(today)

    # ---- read ----
    snap = {r["area"]: r for r in csv.DictReader(open(os.path.join(dash, "snapshot.csv"), newline=""))}
    trend = list(csv.DictReader(open(os.path.join(dash, "trend.csv"), newline="")))
    prev = None
    if prev_path != "none" and os.path.exists(prev_path):
        try:
            prev = json.load(open(prev_path))
            if prev.get("v") != VERSION or "areas" not in prev:
                prev = None
        except Exception:
            prev = None
            warnings.append("previous public file could not be read; labels start fresh")

    # ---- checks on the inputs ----
    missing = [c for c in CODES if c not in snap]
    if missing:
        errors.append("snapshot is missing areas: " + ", ".join(missing))
    else:
        dates = {snap[c]["as_of"] for c in CODES}
        if dates != {today}:
            errors.append("snapshot date is %s, expected %s" % (sorted(dates), today))
        if "active_land" not in snap["ALL"]:
            errors.append("snapshot has no active_land column, so lots cannot be left out")
        else:
            lt = sum(num(snap[c[0]]["active_land"], int) or 0 for c in AREAS)
            if lt != (num(snap["ALL"]["active_land"], int) or 0):
                errors.append("the eight areas add to %d lots for sale but ALL says %s" % (lt, snap["ALL"]["active_land"]))
            for c in CODES:
                ld, ac = num(snap[c]["active_land"], int) or 0, num(snap[c]["active"], int) or 0
                if ld < 0 or ld > ac:
                    errors.append("%s lot count out of range: %s of %s" % (c, snap[c]["active_land"], snap[c]["active"]))
        if "private_excl" in snap["ALL"]:
            pt = sum(num(snap[c[0]]["private_excl"], int) or 0 for c in AREAS)
            if pt != (num(snap["ALL"]["private_excl"], int) or 0):
                errors.append("the eight areas add to %d private exclusives but ALL says %s" % (pt, snap["ALL"]["private_excl"]))
            for c in CODES:
                pe = num(snap[c]["private_excl"], int) or 0
                if pe < 0 or pe > 500:
                    errors.append("%s private exclusive count out of range: %s" % (c, snap[c]["private_excl"]))
        tot = sum(num(snap[c[0]]["active"], int) for c in AREAS)
        if tot != num(snap["ALL"]["active"], int):
            errors.append("the eight areas add to %d homes for sale but ALL says %s" % (tot, snap["ALL"]["active"]))
        for c in CODES:
            a, ms = num(snap[c]["active"], int), num(snap[c]["months_supply"])
            if a is None or a < 0 or a > 5000:
                errors.append("%s active count out of range: %s" % (c, snap[c]["active"]))
            if ms is None or ms <= 0 or ms > 60:
                errors.append("%s months of supply out of range: %s" % (c, snap[c]["months_supply"]))
    if errors:
        print(json.dumps({"ok": False, "errors": errors, "warnings": warnings}))
        return 1

    # ---- areas ----
    areas = {}
    for code, name, slug in AREAS + [("ALL", "All eight neighborhoods", "")]:
        s = snap[code]
        # homes only: lots for sale are inside the snapshot's active and are taken out here
        active, ms = num(s["active"], int) - (num(s["active_land"], int) or 0), num(s["months_supply"])
        n6 = int(round(active / ms * 6)) if ms else None
        raw = raw_label(ms, n6)
        # label hold: a new reading must repeat HOLD_DAYS mornings before the label changes
        label, pending = raw, None
        pa = (prev or {}).get("areas", {}).get(code)
        if pa and pa.get("label") and (prev.get("date") or "") < today:
            if raw == pa["label"]:
                label = raw
            else:
                pp = pa.get("pending") or {}
                days = (pp.get("days", 0) + 1) if pp.get("label") == raw else 1
                if days >= HOLD_DAYS:
                    label = raw
                else:
                    label, pending = pa["label"], {"label": raw, "days": days}
        elif pa and prev.get("date") == today:      # rebuilt the same morning: keep what was published
            label, pending = pa.get("label", raw), pa.get("pending")
        a = {
            "name": name, "slug": slug,
            "active": active, "active_90d_ago": num(s["inv_90d_ago"], int), "active_yr_ago": num(s["inv_365d_ago"], int),
            "coming_soon": num(s["coming_soon"], int), "under_contract": num(s["under_contract"], int),
            "private_excl": (num(s.get("private_excl"), int) or 0) if "private_excl" in s else None,
            "months_supply": ms, "months_supply_90d_ago": num(s["months_supply_90d_ago"]),
            "months_supply_yr_ago": num(s["months_supply_365d_ago"]),
            "sales_6mo": n6, "label": label, "label_today": raw,
            "week": {"new": num(s["new_7d"], int), "contracts": num(s["contract_7d"], int), "sold": num(s["sold_7d"], int),
                     "price_cuts": num(s["price_cuts_7d"], int), "off_market": num(s["off_market_7d"], int),
                     "typical_new": num(s["new_prior4w_avg"]), "typical_contracts": num(s["contract_prior4w_avg"]),
                     "typical_sold": num(s["sold_prior4w_avg"])},
        }
        if pending:
            a["pending"] = pending
        if a["active_yr_ago"]:
            a["active_vs_yr"] = round(active / a["active_yr_ago"] - 1, 3)
        if code != "ALL":       # no pooled price or pace medians for all eight
            n, npv, nly = num(s["sold_90d"], int), num(s["sold_prev90"], int), num(s["sold_ly90"], int)
            def med(col, cnt):
                return num(s[col], int) if (cnt or 0) >= MEDIAN_MIN_N else None
            lo, hi = num(s.get("sold_ly_lo")), num(s.get("sold_ly_hi"))
            direction = "small"
            if (n or 0) >= SMALL_N and (nly or 0) >= SMALL_N:
                direction = "up" if (lo is not None and lo > 0) else ("down" if (hi is not None and hi < 0) else "unclear")
            a["sold_ppsf"] = {"now": med("median_sold_ppsf_90d", n), "n": n, "small": (n or 0) < SMALL_N,
                              "prev": med("sold_ppsf_prev90", npv), "prev_n": npv,
                              "yr_ago": med("sold_ppsf_ly90", nly), "yr_ago_n": nly, "vs_yr": direction}
            dn, dly = num(s.get("dom_n_90d"), int), num(s.get("dom_n_ly90"), int)
            dn, dly = (dn if dn is not None else n), (dly if dly is not None else nly)
            a["days_to_contract"] = {"now": med("median_dom_90d", dn), "n": dn, "small": (dn or 0) < SMALL_N,
                                     "yr_ago": med("dom_ly90", dly), "yr_ago_n": dly}
            a["sale_to_list"] = num(s["sale_to_list_90d"]) if (n or 0) >= SMALL_N else None
            a["list_price_median"] = num(s["median_list_price"], int) if active >= MEDIAN_MIN_N else None
            a["list_ppsf_median"] = num(s["median_list_ppsf"], int) if active >= MEDIAN_MIN_N else None
        areas[code] = a

    # order for lists: Glenvar first, then tightest first, areas without a label last
    rest = [c[0] for c in AREAS if c[0] != "GH"]
    rest.sort(key=lambda c: (areas[c]["label"] == "few", areas[c]["months_supply"], areas[c]["name"]))
    order = ["GH"] + rest

    # ---- history ----
    def rows(grain, code):
        r = [x for x in trend if x["grain"] == grain and x["area"] == code]
        r.sort(key=lambda x: x["period"])
        return r
    months = [x["period"][:7] for x in rows("m", "ALL")]
    quarters = [x["period"][:7] for x in rows("q", "ALL")]
    hist = {"months": months, "quarters": quarters, "areas": {}}
    for code in CODES:
        m, q = rows("m", code), rows("q", code)
        if [x["period"][:7] for x in m] != months or [x["period"][:7] for x in q] != quarters:
            errors.append("trend periods for %s do not line up with ALL" % code)
            continue
        inv = [num(x["inventory"], int) for x in m]
        if m and m[-1]["partial"] == "1" and inv[-1] is not None:      # the month in progress carries the live count
            inv[-1] = max(0, inv[-1] - (num(snap[code]["active_land"], int) or 0))
        sold = [num(x["sold"], int) for x in m]
        ms_hist = []
        for i in range(len(m)):
            if i < 5 or m[i]["partial"] == "1":
                ms_hist.append(None)
                continue
            six = sum(sold[i - 5:i + 1])
            ms_hist.append(round(inv[i] / (six / 6.0), 1) if six >= LABEL_MIN_SALES else None)
        h = {"for_sale": inv, "sold": sold, "new": [num(x["new_listings"], int) for x in m],
             "contracts": [num(x["under_contract"], int) for x in m], "months_supply": ms_hist,
             "month_partial": [1 if x["partial"] == "1" else 0 for x in m],
             "q_sold": [num(x["sold"], int) for x in q], "q_partial": [1 if x["partial"] == "1" else 0 for x in q]}
        if code != "ALL":
            h["q_ppsf"] = [num(x["median_ppsf"], int) if (num(x["priced_n"], int) or 0) >= MEDIAN_MIN_N else None for x in q]
            h["q_ppsf_n"] = [num(x["priced_n"], int) for x in q]
            h["q_days"] = [num(x["median_dom"], int) if (num(x["dom_n"], int) or 0) >= MEDIAN_MIN_N else None for x in q]
            h["q_days_n"] = [num(x["dom_n"], int) for x in q]
        hist["areas"][code] = h
    w = rows("w", "ALL")[-13:]
    hist["weeks"] = {"start": [x["period"] for x in w], "new": [num(x["new_listings"], int) for x in w],
                     "contracts": [num(x["under_contract"], int) for x in w], "sold": [num(x["sold"], int) for x in w],
                     "partial": [1 if x["partial"] == "1" else 0 for x in w]}

    # ---- mortgage rate ----
    rate = None
    if rates_path != "none" and os.path.exists(rates_path):
        try:
            text = open(rates_path).read()
            rc = find_rates_csv(json.loads(text)) if text.lstrip().startswith(("{", "[")) else text
            rr = [(a, float(b)) for a, b in (l.split(",")[:2] for l in rc.strip().splitlines()[1:])]
            rr.sort()
            last_d = datetime.date.fromisoformat(rr[-1][0])
            target = last_d - datetime.timedelta(days=364)
            ya = min(rr, key=lambda r: abs((datetime.date.fromisoformat(r[0]) - target).days))
            if not (2 <= rr[-1][1] <= 12):
                raise ValueError("rate out of range")
            rate = {"week": rr[-1][0], "rate": rr[-1][1], "week_before": rr[-2][1],
                    "yr_ago": {"week": ya[0], "rate": ya[1]}, "source": RATE_SOURCE,
                    "weeks": [r[0] for r in rr[-104:]], "rates": [r[1] for r in rr[-104:]]}
            if (d_today - last_d).days > 10:
                warnings.append("mortgage rate is from %s, more than 10 days old" % rr[-1][0])
        except Exception as e:
            warnings.append("mortgage rate left out: %s" % e)
    else:
        warnings.append("mortgage rate file not given; rate left out")

    # ---- change guard against yesterday's public file ----
    if prev and prev.get("date", "") < today:
        pall = prev["areas"].get("ALL", {})
        gap = (d_today - datetime.date.fromisoformat(prev["date"])).days
        if gap <= 3 and pall.get("active"):
            ch = areas["ALL"]["active"] / pall["active"] - 1
            if abs(ch) > 0.10:
                errors.append("homes for sale across all eight moved %+.0f%% since %s (%d to %d)"
                              % (ch * 100, prev["date"], pall["active"], areas["ALL"]["active"]))
            if pall.get("months_supply") and abs(areas["ALL"]["months_supply"] - pall["months_supply"]) > 1.0:
                errors.append("months of supply across all eight moved from %s to %s since %s"
                              % (pall["months_supply"], areas["ALL"]["months_supply"], prev["date"]))
        for c in CODES:
            if prev["areas"].get(c, {}).get("label") != areas[c]["label"]:
                warnings.append("label changed for %s: %s to %s" % (c, prev["areas"].get(c, {}).get("label"), areas[c]["label"]))

    out = {"v": VERSION, "date": today,
           "week": {"start": (d_today - datetime.timedelta(days=7)).isoformat(),
                    "end": (d_today - datetime.timedelta(days=1)).isoformat()},
           "built": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0, tzinfo=None).isoformat() + "Z",
           "source": SOURCE, "scope": SCOPE, "order": order, "areas": areas, "rate": rate, "history": hist}

    # ---- privacy and shape checks on the output ----
    allowed = {SOURCE, SCOPE, RATE_SOURCE, "seller", "balanced", "buyer", "few", "up", "down", "unclear", "small", ""}
    allowed |= {a[1] for a in AREAS} | {a[2] for a in AREAS} | {"All eight neighborhoods"} | set(CODES)
    datelike = re.compile(r"^\d{4}-\d{2}(-\d{2})?(T\d{2}:\d{2}:\d{2}Z)?$")
    def walk(o, path="$"):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, path + "." + k)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, path + "[%d]" % i)
        elif isinstance(o, str):
            if o not in allowed and not datelike.match(o):
                errors.append("unexpected text in the public file at %s" % path)
    walk(out)
    body = json.dumps(out, separators=(",", ":"), sort_keys=False)
    if len(body) > 200000:
        errors.append("public file is %d bytes, larger than expected" % len(body))
    if errors:
        print(json.dumps({"ok": False, "errors": errors, "warnings": warnings}))
        return 1
    with open(out_path, "w") as f:
        f.write(body + "\n")
    al = areas["ALL"]
    print(json.dumps({"ok": True, "errors": [], "warnings": warnings, "summary": {
        "date": today, "bytes": len(body) + 1, "for_sale": al["active"], "months_supply": al["months_supply"],
        "label": al["label"], "rate": (rate or {}).get("rate"), "rate_week": (rate or {}).get("week"),
        "labels": {c: areas[c]["label"] for c in order},
        "pending": {c: areas[c]["pending"] for c in CODES if areas[c].get("pending")}}}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
