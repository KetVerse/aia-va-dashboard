"""Monthly incentive report (GM + CSM) for leadership.

Standalone script, same pattern as monthly_renewals_report.py: it imports main.py
so it reads the exact same data frames the dashboard uses, and it is meant to be
run by an n8n Schedule Trigger + SSH "Execute a command" node on the 1st of each
month:  docker exec aia-dashboard python3 /app/monthly_incentive_report.py

Run on the 1st of month M it covers month M-1 (payments received in that month).
It writes a workbook (Summary, GM deals, CSM deals) and prints exactly one line
to stdout:
  REPORT_JSON={"file_path": "...", "host_file_path": "...", "filename": "...",
               "subject": "...", "body_html": "...", "gm_total": 0,
               "csm_total": 0, "grand_total": 0, "flags_count": 0}
so the downstream n8n Code node can extract it with /REPORT_JSON=(.+)/.
main.py's own load prints go to stderr so they never land on that stdout line.

GM rules mirror the Incentive Tracker in main.py (payout = New-line MRR x base
rate x step-up; base rate annual 1.0 / quarterly 0.5 / other 0.3; step-up 2 above
130% achievement, 1 from 70%, else 0). If the tracker logic changes, change it
here too (check: the GM total here must equal the dashboard's Total row).

CSM rules (AIA deals only, approved by Rohan on 31 Dec 2026): a CSM is paid on a
customer's 1st renewal at the plan rate on MRR (monthly 0.3, quarterly 0.5,
half-yearly 0.3, annual 1.0). A later renewal pays only when the plan moves to a
longer plan: monthly to quarterly 0.5, quarterly to half-yearly 0.3, any move to
annual 1.0. Other moves to a longer plan are paid at the new plan's rate and
flagged in the email, because the agreed text does not name them.

Options (for testing; the scheduled run uses none of them):
  --month YYYY-MM   report this month instead of the previous month
  --asof YYYY-MM-DD cap the month at this day (month-to-date check)
  --out DIR         write the workbook here instead of ./exports
"""
import sys, os, io, json, argparse, contextlib
from datetime import datetime, timedelta, timezone
from html import escape as esc

_HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(_HERE)                 # so main.py's load_dotenv()/relative imports resolve
sys.path.insert(0, _HERE)

_ap = argparse.ArgumentParser()
_ap.add_argument("--month", default="")
_ap.add_argument("--asof", default="")
_ap.add_argument("--out", default="")
ARGS = _ap.parse_args()

_argv = sys.argv[:]
sys.argv = [sys.argv[0]]        # main.py must not see our flags
_buf = io.StringIO()
with contextlib.redirect_stdout(_buf):
    import main as m
sys.argv = _argv
for _line in _buf.getvalue().splitlines():
    print(f"[main] {_line}", file=sys.stderr)

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

IST = timezone(timedelta(hours=5, minutes=30))
RUPEE = "₹"
PLAN = {"monthly": "Monthly", "bi_monthly": "Bi-monthly", "quarterly": "Quarterly",
        "per_six_months": "Half-yearly", "annually": "Annual"}
DIV = {"monthly": 1, "bi_monthly": 2, "quarterly": 3, "per_six_months": 6, "annually": 12}
CSM_RATE = {"monthly": 0.3, "bi_monthly": 0.3, "quarterly": 0.5, "per_six_months": 0.3, "annually": 1.0}
GAP_GRACE_DAYS = 31      # a renewal paid later than this after the old period ended is flagged

NAVY = PatternFill("solid", fgColor="1A3A6B"); HF = Font(bold=True, color="FFFFFF", size=10)
TOT = PatternFill("solid", fgColor="E8EEF5")
_thin = Side(style="thin", color="D9D9D9"); BD = Border(_thin, _thin, _thin, _thin)
CTR = Alignment(horizontal="center", vertical="center", wrap_text=True)


def plan(f):
    f = str(f or "").strip().lower()
    return PLAN.get(f, f.title() if f else "-")


def money(v):
    return f"{RUPEE}{v:,.0f}"


def num(v):
    try:
        x = float(v)
        return 0.0 if x != x else x
    except (TypeError, ValueError):
        return 0.0


def fdate(v):
    return v.strftime("%d-%b-%y") if pd.notna(v) else ""


# ───────────────────────────── GM (mirrors main.py Incentive Tracker) ─────────────────────────────
def gm_block(ms, me):
    """Returns (gm_rows, gm_lines, flags). gm_rows = one dict per GM with a target row for
    the month; gm_lines = one dict per New line item that earns (or would earn) payout."""
    T = m._INCENTIVE_TARGETS
    if T is None or len(T) == 0 or "month" not in T.columns:
        return [], [], ["No incentive targets could be loaded, so the GM section is empty."]
    curr_t = T[T["month"] == ms]
    if len(curr_t) == 0:
        return [], [], [f"No GM targets are set for {ms:%B %Y}, so the GM section is empty."]
    pms = ms - pd.DateOffset(months=1)
    pme = ms - pd.Timedelta(days=1)
    prev_t = T[T["month"] == pms]
    AIA, VA, ALI, VLI = m._AIA, m._VA, m._AIA_LI, m._VA_LI
    aia_c = m._rng(AIA, "payment_date", ms, me)
    va_c = m._rng(VA, "payment_date", ms, me)
    aia_p = m._rng(AIA, "payment_date", pms, pme)
    va_p = m._rng(VA, "payment_date", pms, pme)
    cust_c = (aia_c.groupby("deal_owner")["record_id"].nunique()
              .add(va_c.groupby("deal_owner")["record_id"].nunique(), fill_value=0).astype(int))
    has_rt = "recurring_type" in ALI.columns
    name_of, paid_on, deal_paid = {}, {}, {}
    for df in (aia_c, va_c):
        for r in df.itertuples():
            name_of[r.record_id] = str(getattr(r, "deal_name", "") or "")
            pd_ = getattr(r, "payment_date", None)
            if pd.notna(pd_):
                paid_on[r.record_id] = max(paid_on.get(r.record_id, pd_), pd_)
    for r in aia_c.itertuples():                      # AIA/GST: highest amount per deal
        deal_paid[r.record_id] = max(deal_paid.get(r.record_id, 0), num(getattr(r, "amount_paid", 0)))
    for r in va_c.itertuples():                       # VA: amount + one-time amount
        deal_paid[r.record_id] = deal_paid.get(r.record_id, 0) + num(getattr(r, "amount_paid", 0)) \
            + num(getattr(r, "ot_amount_paid", 0))
    seen_deals = set()

    rows, lines, flags = [], [], []
    for _, tr in curr_t.iterrows():
        gm = tr["gm_combined"]
        base_tgt = int(tr["monthly_mrr_target"])
        carry_fwd = bool(tr["is_gap_carry_forwarded"])
        itype = str(tr.get("incentive_type", "Revenue") or "Revenue")
        is_cust = itype.strip().lower().startswith("cust")
        cust_n = int(cust_c.get(gm, 0))
        prev_tr = prev_t[prev_t["gm_combined"] == gm]
        prev_tgt = int(prev_tr["monthly_mrr_target"].iloc[0]) if len(prev_tr) else 0
        aia_pg = aia_p[aia_p["deal_owner"] == gm]
        va_pg = va_p[va_p["deal_owner"] == gm]
        prev_rev = (aia_pg.groupby("record_id")["amount_paid"].max().sum() + va_pg["amount_paid"].sum()
                    + (va_pg["ot_amount_paid"].sum() if "ot_amount_paid" in va_pg.columns else 0))
        gap = (max(0, prev_tgt * 0.70 - prev_rev)
               if (not is_cust) and carry_fwd and prev_tgt > 0 and prev_rev < prev_tgt * 0.70 else 0)
        adj_tgt = base_tgt + gap
        aia_cg = aia_c[aia_c["deal_owner"] == gm]
        va_cg = va_c[va_c["deal_owner"] == gm]
        aia_rev = aia_cg.groupby("record_id")["amount_paid"].max().sum() if len(aia_cg) else 0
        va_rev = (va_cg["amount_paid"].sum()
                  + (va_cg["ot_amount_paid"].sum() if "ot_amount_paid" in va_cg.columns else 0))
        total_rev = aia_rev + va_rev
        aia_ids = aia_cg[aia_cg["module_type"] == "AIA Paid"]["record_id"].unique()
        gst_ids = aia_cg[aia_cg["module_type"] == "GST Paid"]["record_id"].unique()
        va_ids = va_cg["record_id"].unique()
        aia_li_n = ALI[ALI["record_id"].isin(aia_ids) & (ALI["recurring_type"] == "New")] if has_rt else ALI.iloc[0:0]
        gst_li_n = ALI[ALI["record_id"].isin(gst_ids) & (ALI["recurring_type"] == "New")] if has_rt else ALI.iloc[0:0]
        va_li_n = (VLI[VLI["record_id"].isin(va_ids) & (VLI["recurring_type"] == "New")]
                   if "recurring_type" in VLI.columns else VLI.iloc[0:0])
        ach = (((cust_n / adj_tgt) if is_cust else (total_rev / adj_tgt)) if adj_tgt > 0 else 0)
        if base_tgt == 0:
            tier = "No Target Set"
        elif is_cust and cust_n == 0:
            tier = "No Customers"
        elif (not is_cust) and total_rev == 0:
            tier = "No Revenue"
        elif ach < 0.70:
            tier = "Under (<70%)"
        elif ach <= 1.30:
            tier = "Base (70-130%)"
        else:
            tier = "Accelerated (>130%)"
        step = 2.0 if ach > 1.30 else (1.0 if ach >= 0.70 else 0.0)

        def add(prod, rid, li_row, mrr_v, base, freq_txt, term_v, price_v):
            first = (gm, rid) not in seen_deals
            seen_deals.add((gm, rid))
            lines.append({"GM": gm, "Product": prod, "Deal": name_of.get(rid, ""), "_rid": rid,
                          "Paid on": paid_on.get(rid), "Deal paid": (deal_paid.get(rid, 0) if first else None),
                          "Deal count": (1 if first else None), "Plan": freq_txt, "Term": term_v,
                          "Line price": price_v, "MRR": mrr_v, "Base rate": base, "Step-up": step,
                          "Payout": mrr_v * base * step})
        for _, r in aia_li_n.iterrows():
            f = str(r.get("billing_frequency") or "").strip().lower()
            base = 1.0 if f == "annually" else (0.5 if f == "quarterly" else 0.3)
            add("AIA", r["record_id"], r, num(r.get("mrr")), base, plan(f),
                (int(r["term"]) if pd.notna(r.get("term")) else ""), num(r.get("unit_price")))
        for _, r in gst_li_n.iterrows():
            f = str(r.get("billing_frequency") or "").strip().lower()
            add("GST", r["record_id"], r, num(r.get("mrr")), 1.0, plan(f),
                (int(r["term"]) if pd.notna(r.get("term")) else ""), num(r.get("unit_price")))
        for _, r in va_li_n.iterrows():
            t = num(r.get("term")) or 1.0
            base = 1.0 if t == 12 else (0.5 if t == 3 else 0.3)
            add("VA", r["record_id"], r, num(r.get("unit_price")) / max(t, 1.0), base, f"{int(t)}-month term",
                int(t), num(r.get("unit_price")))
        mine = [x for x in lines if x["GM"] == gm]
        payout = int(round(sum(x["Payout"] for x in mine)))
        comb_mrr = sum(x["MRR"] for x in mine)
        # sanity: paid deals that have no New line item earn nothing, say so
        have = set(aia_li_n["record_id"]) | set(gst_li_n["record_id"]) | set(va_li_n["record_id"])
        for rid in list(aia_ids) + list(gst_ids) + list(va_ids):
            if rid not in have:
                flags.append(f"{name_of.get(rid, rid)} ({gm}): paid in the month but has no New line item, "
                             f"so no MRR payout was counted.")
        rows.append({"GM": gm, "Customers": cust_n, "Revenue": total_rev, "MRR": comb_mrr,
                     "Target": adj_tgt, "Base target": base_tgt, "Gap": gap, "Is customers": is_cust,
                     "Achievement": ach, "Tier": tier, "Step-up": step, "Payout": payout})
    rows.sort(key=lambda x: (-x["Customers"], -x["Revenue"]))
    # paid deals whose owner has no target row this month
    owners = set(aia_c["deal_owner"].dropna()) | set(va_c["deal_owner"].dropna())
    missing = sorted(o for o in owners if o not in set(curr_t["gm_combined"]))
    if missing:
        flags.append("Deals were paid for owners with no target row this month, so they earn nothing: "
                     + ", ".join(str(x) for x in missing) + ".")
    return rows, lines, flags


# ───────────────────────────── CSM ─────────────────────────────
def csm_block(ms, me):
    """Returns (csm_lines, flags): one line per Renewal paid in [ms, me] on an AIA deal."""
    li = m._AIA_LI.copy()
    li["_dp"] = pd.to_datetime(li["date_paid"], errors="coerce")
    li["_bs"] = pd.to_datetime(li["billing_start_date"], errors="coerce")
    li["_do"] = pd.to_datetime(li["due_on"], errors="coerce")
    li["_rt"] = li["recurring_type"].astype(str).str.strip().str.lower()
    li["_f"] = li["billing_frequency"].astype(str).str.strip().str.lower()
    li = li[li["_dp"].notna()]
    A = m._AIA.dropna(subset=["record_id"]).drop_duplicates("record_id").set_index("record_id")
    me_ex = me + pd.Timedelta(days=1)
    out, flags = [], []
    for rid, g in li.groupby("record_id"):
        if rid not in A.index:
            continue
        g = g.sort_values(["_dp", "_bs"], kind="mergesort").reset_index(drop=True)
        for i in range(len(g)):
            r = g.iloc[i]
            if r["_rt"] != "renewal" or not (ms <= r["_dp"] < me_ex):
                continue
            prior_ren = int((g.iloc[:i]["_rt"] == "renewal").sum())
            prev = g.iloc[i - 1] if i > 0 else None
            f = r["_f"]
            pf = prev["_f"] if prev is not None else ""
            mrr = num(r.get("mrr"))
            deal = str(A["deal_name"].get(rid, "") or r.get("deal_name", "") or rid)
            csm = str(A["cs_owner"].get(rid, "") or "").strip() or "Unassigned"
            if prior_ren == 0:
                rate = CSM_RATE.get(f, 0.3)
                why = f"1st renewal, {plan(f)}: {rate:g}x of MRR"
            else:
                n = prior_ren + 1
                if pf and DIV.get(f, 0) > DIV.get(pf, 99):          # moved to a longer plan
                    rate = CSM_RATE.get(f, 0.3)
                    why = f"Renewal {n}, moved {plan(pf)} to {plan(f)}: {rate:g}x of MRR"
                    named = (f == "annually") or (pf == "monthly" and f == "quarterly") \
                        or (pf == "quarterly" and f == "per_six_months")
                    if not named:
                        flags.append(f"{deal} ({csm}): moved {plan(pf)} to {plan(f)} after the 1st renewal, paid at "
                                     f"the new plan rate ({rate:g}x). The agreed rule does not name this move.")
                else:
                    rate, why = 0.0, f"Renewal {n}: not the 1st renewal and no move to a longer plan, not paid"
            payout = mrr * rate
            if csm == "Unassigned" and payout > 0:
                flags.append(f"{deal}: no CSM is set on the deal, so {money(payout)} is not assigned to anyone.")
            if num(r.get("unit_price")) <= 0 or mrr <= 0:
                flags.append(f"{deal} ({csm}): the renewal line has a missing or zero price, so MRR is 0.")
            if payout > 0:
                if prev is None:
                    flags.append(f"{deal} ({csm}): counted as a renewal but there is no earlier payment on record.")
                elif (r["_dp"] - prev["_dp"]).days <= 3:
                    flags.append(f"{deal} ({csm}): the renewal was paid within 3 days of the previous payment. "
                                 f"Check it is a real renewal and not a duplicate entry.")
                else:
                    pdue = prev["_do"]
                    if pd.isna(pdue) and pd.notna(prev["_bs"]):
                        pdue = prev["_bs"] + pd.DateOffset(months=DIV.get(pf, 1))
                    if pd.notna(pdue) and r["_dp"] > pdue + pd.Timedelta(days=GAP_GRACE_DAYS):
                        late = int((r["_dp"] - pdue).days)
                        flags.append(f"{deal} ({csm}): the previous period ended {fdate(pdue)} but this renewal was "
                                     f"paid {late} days later. Possible lapse, churned account or missing payments.")
            out.append({"CSM": csm, "Deal": deal, "_rid": rid, "Paid on": r["_dp"], "Renewal no": prior_ren + 1,
                        "Plan": plan(f), "Previous plan": plan(pf) if pf else "",
                        "Previous paid on": (prev["_dp"] if prev is not None else pd.NaT), "Term": (int(r["term"]) if pd.notna(r.get("term")) else ""),
                        "Revenue": num(r.get("total_price")) or num(r.get("unit_price")), "MRR": mrr,
                        "Rate": rate, "Payout": payout, "Why": why})
    out.sort(key=lambda x: (x["CSM"], x["Paid on"], x["Deal"]))
    return out, flags


# ───────────────────────────── workbook ─────────────────────────────
HS = "https://app-na2.hubspot.com/contacts/39668252/record/0-3/"
LINK = Font(color="1155CC", underline="single")


def _hdr(ws, row, cols, widths):
    for c, t in enumerate(cols, 1):
        x = ws.cell(row, c, t); x.fill = NAVY; x.font = HF; x.border = BD; x.alignment = CTR
        ws.column_dimensions[get_column_letter(c)].width = widths[c - 1]
    ws.row_dimensions[row].height = 30


def _put(ws, row, vals, money_cols=(), ctr_cols=(), bold=False, fill=None, fmt=None):
    for c, v in enumerate(vals, 1):
        x = ws.cell(row, c, v); x.border = BD
        if bold: x.font = Font(bold=True)
        if fill: x.fill = fill
        if c in money_cols: x.number_format = "#,##0"
        if c in ctr_cols: x.alignment = Alignment(horizontal="center")
        if fmt and c in fmt: x.number_format = fmt[c]


def write_workbook(path, ms, me, gm_rows, gm_lines, csm_lines, flags, totals):
    """Same layout as the Incentive_December_2026_MTD.xlsx that Rohan reviewed (values, no formulas)."""
    wb = Workbook()
    ws = wb.active; ws.title = "Summary"
    gd = wb.create_sheet("GM deals")
    cd = wb.create_sheet("CSM deals")

    ws["A1"] = f"Incentive summary, {ms:%B %Y}"
    ws["A1"].font = Font(size=16, bold=True, color="1A3A6B")
    ws["A2"] = (f"Payments received {ms.day} to {me.day} {ms:%B %Y}. "
                f"Same rules as the Incentive Tracker on the dashboard.")
    ws["A2"].font = Font(size=10, italic=True, color="555555")
    ws["A3"] = "Growth managers"; ws["A3"].font = Font(size=12, bold=True, color="1A3A6B")
    _hdr(ws, 4, ["GM", "Gap (Prev Month)", "AIA+VA Revenue", "Combined MRR", "Customers", "Base Target",
                 "Adjusted Target", "Achievement %", "Incentive Tier", "Payout multiplier (x)", "Incentive Payout"],
         [26, 17, 18, 16, 14, 13, 16, 16, 22, 24, 18])
    r = 5
    for g in gm_rows:
        _put(ws, r, [g["GM"], int(g["Gap"]), round(g["Revenue"]), round(g["MRR"]), g["Customers"],
                     int(g["Base target"]), int(g["Target"]), g["Achievement"], g["Tier"], g["Step-up"], g["Payout"]],
             money_cols=(2, 3, 4, 11), ctr_cols=(5, 6, 7, 8, 9, 10), fmt={8: "0.0%", 10: "0.0"})
        r += 1
    _put(ws, r, ["Total", int(sum(g["Gap"] for g in gm_rows)), round(sum(g["Revenue"] for g in gm_rows)),
                 round(sum(g["MRR"] for g in gm_rows)), sum(g["Customers"] for g in gm_rows),
                 int(sum(g["Base target"] for g in gm_rows)), int(sum(g["Target"] for g in gm_rows)),
                 "", "", "", totals["gm"]],
         money_cols=(2, 3, 4, 11), ctr_cols=(5, 6, 7), bold=True, fill=TOT)
    r += 2
    ws.cell(r, 1, "Customer success managers (AIA only)").font = Font(size=12, bold=True, color="1A3A6B")
    r += 1
    _hdr(ws, r, ["CSM", "Customers", "Renewal Revenue", "Renewal MRR", "Incentive Payout"], [26, 17, 18, 16, 14])
    r += 1
    by = {}
    for c in csm_lines:
        d = by.setdefault(c["CSM"], {"deals": set(), "rev": 0.0, "mrr": 0.0, "pay": 0.0})
        d["deals"].add(c["_rid"]); d["rev"] += c["Revenue"]; d["mrr"] += c["MRR"]; d["pay"] += c["Payout"]
    for name in sorted(by):
        d = by[name]
        _put(ws, r, [name, len(d["deals"]), round(d["rev"]), round(d["mrr"]), int(round(d["pay"]))],
             money_cols=(3, 4, 5), ctr_cols=(2,))
        r += 1
    _put(ws, r, ["Total", sum(len(d["deals"]) for d in by.values()), round(sum(d["rev"] for d in by.values())),
                 round(sum(d["mrr"] for d in by.values())), totals["csm"]],
         money_cols=(3, 4, 5), ctr_cols=(2,), bold=True, fill=TOT)
    r += 2
    ws.cell(r, 1, "Grand total payout").font = Font(size=12, bold=True, color="1A3A6B")
    c = ws.cell(r, 5, totals["grand"]); c.font = Font(size=12, bold=True, color="1A3A6B"); c.number_format = "#,##0"
    r += 2
    ws.cell(r, 1, "CSM rule (AIA deals only): paid on a customer's 1st renewal at the plan rate on MRR (Monthly 0.3x, "
                  "Quarterly 0.5x, Half-yearly 0.3x, Annual 1x). A later move from Monthly to Quarterly pays 0.5x, "
                  "Quarterly to Half-yearly 0.3x, and a move to Annual 1x.").font = Font(size=10, italic=True, color="555555")
    r += 2
    ws.cell(r, 1, "Please check these before paying").font = Font(size=12, bold=True, color="1A3A6B")
    r += 1
    for t in (flags or ["Nothing to flag this month."]):
        ws.cell(r, 1, t); r += 1
    ws.freeze_panes = "B5"
    ws.sheet_view.showGridLines = False

    _hdr(gd, 1, ["GM", "Product", "Deal", "Paid on", "Deal paid (₹)", "Deal count", "Plan", "Term (months)",
                 "Line price (₹)", "MRR (₹)", "Base rate", "Payout multiplier (x)", "Payout (₹)"],
         [22, 10, 52, 13, 15, 12, 14, 15, 16, 13, 13, 24, 14])
    rank = {g["GM"]: i for i, g in enumerate(gm_rows)}
    srt = sorted(gm_lines, key=lambda z: (rank.get(z["GM"], 99), str(z["Paid on"]), z["Deal"]))
    for i, x in enumerate(srt, 2):
        _put(gd, i, [x["GM"], x["Product"], x["Deal"], fdate(x["Paid on"]),
                     (round(x["Deal paid"]) if x["Deal paid"] is not None else None), x["Deal count"], x["Plan"],
                     x["Term"], round(x["Line price"]), round(x["MRR"]), x["Base rate"], x["Step-up"],
                     round(x["Payout"])],
             money_cols=(5, 9, 10, 13), ctr_cols=(2, 4, 6, 7, 8, 11, 12), fmt={11: "0.0", 12: "0.0"})
        dc = gd.cell(i, 3); dc.hyperlink = HS + str(x["_rid"]); dc.font = LINK
    n = gd.max_row + 1
    _put(gd, n, ["Total", "", "", "", round(sum((x["Deal paid"] or 0) for x in gm_lines)),
                 sum((x["Deal count"] or 0) for x in gm_lines), "", "", "",
                 round(sum(x["MRR"] for x in gm_lines)), "", "", round(sum(x["Payout"] for x in gm_lines))],
         money_cols=(5, 10, 13), ctr_cols=(6,), bold=True, fill=TOT)
    gd.freeze_panes = "A2"
    if srt:
        gd.auto_filter.ref = f"A1:M{len(srt) + 1}"

    _hdr(cd, 1, ["CSM", "Deal", "Previous plan", "Previous plan paid on", "Renewal plan", "Renewal paid on",
                 "Renewal price (₹)", "Renewal MRR (₹)", "Rate", "Payout (₹)", "Why it pays"],
         [22, 46, 13, 16, 13, 14, 16, 14, 8, 13, 64])
    for i, x in enumerate(csm_lines, 2):
        _put(cd, i, [x["CSM"], x["Deal"], x["Previous plan"], fdate(x["Previous paid on"]), x["Plan"],
                     fdate(x["Paid on"]), round(x["Revenue"]), round(x["MRR"]), x["Rate"], round(x["Payout"]),
                     x["Why"]],
             money_cols=(7, 8, 10), ctr_cols=(3, 4, 5, 6, 9), fmt={9: "0.0"})
        dc = cd.cell(i, 2); dc.hyperlink = HS + str(x["_rid"]); dc.font = LINK
    n = cd.max_row + 1
    _put(cd, n, ["Total", "", "", "", "", "", round(sum(x["Revenue"] for x in csm_lines)),
                 round(sum(x["MRR"] for x in csm_lines)), "", round(sum(x["Payout"] for x in csm_lines)), ""],
         money_cols=(7, 8, 10), bold=True, fill=TOT)
    cd.freeze_panes = "A2"
    wb.save(path)


# ───────────────────────────── email body ─────────────────────────────
FONT = "font-family:'Helvetica Neue',Segoe UI,Arial,sans-serif;"


def _tbl(headers, rows, aligns, total=None):
    th = "".join(f'<th style="padding:6px 10px;background:#1A3A6B;color:#ffffff;text-align:{a};font-size:13px">{esc(h)}</th>'
                 for h, a in zip(headers, aligns))
    body = ""
    for row in rows:
        body += "<tr>" + "".join(f'<td style="padding:6px 10px;border:1px solid #e0e0e0;text-align:{a};font-size:13px">{esc(str(v))}</td>'
                                 for v, a in zip(row, aligns)) + "</tr>"
    if total:
        body += "<tr>" + "".join(f'<td style="padding:6px 10px;border:1px solid #e0e0e0;background:#E8EEF5;font-weight:700;text-align:{a};font-size:13px">{esc(str(v))}</td>'
                                 for v, a in zip(total, aligns)) + "</tr>"
    return (f'<table style="border-collapse:collapse;{FONT}width:100%;max-width:680px"><tr>{th}</tr>{body}</table>')


def _h(t):
    return f'<p style="font-weight:700;margin:20px 0 6px;font-size:14px">{esc(t)}</p>'


def build_body(ms, me, gm_rows, csm_lines, flags, totals, now, filename):
    n_gm = sum(1 for g in gm_rows if g["Payout"] > 0)
    by = {}
    for c in csm_lines:
        d = by.setdefault(c["CSM"], {"n": 0, "rev": 0.0, "mrr": 0.0, "pay": 0.0})
        d["n"] += 1; d["rev"] += c["Revenue"]; d["mrr"] += c["MRR"]; d["pay"] += c["Payout"]
    n_csm = sum(1 for d in by.values() if round(d["pay"]) > 0)

    def tv(g, key):
        v = g[key]
        return f"{v:,.0f}" if g["Is customers"] else money(v)
    gm_tbl_rows = [[g["GM"], tv(g, "Target"), (f"{g['Customers']}" if g["Is customers"] else money(g["Revenue"])),
                    f"{g['Achievement'] * 100:.0f}%", f"{g['Step-up']:g}x", money(g["Payout"])] for g in gm_rows]
    csm_tbl_rows = [[k, d["n"], money(d["rev"]), money(d["mrr"]), money(round(d["pay"]))]
                    for k, d in sorted(by.items())]
    parts = [
        f'<p style="margin:0 0 14px;font-size:14px"><b>This is an automated report. Please sanity check the numbers before processing any payouts.</b></p>',
        '<p style="font-size:14px">Hi all,</p>',
        f'<p style="font-size:14px">Here is the incentive summary for <b>{esc(ms.strftime("%B %Y"))}</b>, based on payments received '
        f'from {ms.day} to {me.day} {esc(ms.strftime("%B"))}. Deal-level detail is in the attached workbook.</p>',
        _h("Summary"),
        _tbl(["Team", "People paid", "Total payout"],
             [["GMs", n_gm, money(totals["gm"])], ["CSMs", n_csm, money(totals["csm"])]],
             ["left", "right", "right"], total=["Total", "", money(totals["grand"])]),
        _h("GM incentive"),
        (_tbl(["GM", "Target", "Achieved", "Achievement", "Multiplier", "Payout"], gm_tbl_rows,
              ["left", "right", "right", "right", "right", "right"],
              total=["Total", "", "", "", "", money(totals["gm"])])
         if gm_rows else '<p style="font-size:13px">No GM targets were available for this month.</p>'),
        _h("CSM incentive (renewals)"),
        (_tbl(["CSM", "Renewals", "Revenue", "MRR", "Payout"], csm_tbl_rows,
              ["left", "right", "right", "right", "right"],
              total=["Total", sum(d["n"] for d in by.values()), money(sum(d["rev"] for d in by.values())),
                     money(sum(d["mrr"] for d in by.values())), money(totals["csm"])])
         if csm_tbl_rows else '<p style="font-size:13px">No CSM renewals were paid this month.</p>'),
        _h("Please check these before paying"),
    ]
    if flags:
        parts.append('<ul style="font-size:13px;margin:0;padding-left:20px">'
                     + "".join(f'<li style="margin:3px 0">{esc(t)}</li>' for t in flags) + "</ul>")
    else:
        parts.append('<p style="font-size:13px;margin:0">Nothing to flag this month.</p>')
    parts.append(f'<p style="color:#666666;font-size:12px;margin-top:24px">Data as of {now.day} {now.strftime("%b %Y, %H:%M")} IST. '
                 f'Attached: {esc(filename)}</p>')
    return (f'<div style="{FONT}max-width:720px;margin:0 auto;padding:24px;color:#000">' + "".join(parts) + "</div>")


# ───────────────────────────── run ─────────────────────────────
def main_run():
    now = datetime.now(IST)
    if ARGS.month:
        y, mo = map(int, ARGS.month.split("-"))
        ms = pd.Timestamp(y, mo, 1)
    else:
        ms = pd.Timestamp(now.year, now.month, 1) - pd.DateOffset(months=1)
    me = ms + pd.offsets.MonthEnd(0)
    if ARGS.asof:
        me = min(me, pd.Timestamp(ARGS.asof))

    gm_rows, gm_lines, gm_flags = gm_block(ms, me)
    csm_lines, csm_flags = csm_block(ms, me)
    flags = csm_flags + gm_flags
    totals = {"gm": int(sum(g["Payout"] for g in gm_rows)),
              "csm": int(round(sum(c["Payout"] for c in csm_lines)))}
    totals["grand"] = totals["gm"] + totals["csm"]

    filename = f"Incentive_{ms.strftime('%B_%Y')}.xlsx"
    out_dir = ARGS.out or os.path.join(_HERE, "exports")
    os.makedirs(out_dir, exist_ok=True)
    file_path = os.path.join(out_dir, filename)
    write_workbook(file_path, ms, me, gm_rows, gm_lines, csm_lines, flags, totals)

    host_dir = os.environ.get("HOST_EXPORT_DIR", "/opt/taipy-dashboard/exports")
    result = {
        "file_path": file_path,
        "host_file_path": f"{host_dir.rstrip('/')}/{filename}",
        "filename": filename,
        "subject": f"Incentive report, {ms.strftime('%B %Y')} (GM and CSM)",
        "body_html": build_body(ms, me, gm_rows, csm_lines, flags, totals, now, filename),
        "gm_total": totals["gm"], "csm_total": totals["csm"], "grand_total": totals["grand"],
        "flags_count": len(flags),
    }
    print(f"[incentive] {ms:%b %Y} to {me:%d-%b}: GM {totals['gm']:,} CSM {totals['csm']:,} "
          f"grand {totals['grand']:,} flags {len(flags)}", file=sys.stderr)
    print("REPORT_JSON=" + json.dumps(result))


if __name__ == "__main__":
    main_run()
