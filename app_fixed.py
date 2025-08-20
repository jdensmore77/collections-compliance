# Collections Compliance & Prospect Qualification – Streamlit MVP
# (includes licensing override with ALL states + DC)

import io
from datetime import datetime
import pandas as pd
import streamlit as st
from dateutil.relativedelta import relativedelta

# ---------------- Page setup ----------------
st.set_page_config(page_title="Collections Compliance – MVP", layout="wide")
st.title("Collections Compliance & Prospect Qualification – MVP")

st.markdown(
    "Upload a **placement file** (CSV/XLSX, standard layout) and a **rules workbook** "
    "(Excel with sheets: `Licensing`, `FeesInterest`, `Disclosures`, `SOL`). "
    "Use the **Licensing override** checkboxes to mark the states you're licensed in **for this run**."
)

# ---------------- Helpers ----------------
def parse_date(v):
    """Robustly parse dates. Empty/NaT => None."""
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return None
    if isinstance(v, datetime):
        return v
    try:
        dt = pd.to_datetime(v, errors="coerce")
        if pd.isna(dt):
            return None
        return dt.to_pydatetime() if hasattr(dt, "to_pydatetime") else dt
    except Exception:
        return None

@st.cache_data(show_spinner=False)
def load_rules(xlsx_bytes: bytes):
    rules = pd.read_excel(io.BytesIO(xlsx_bytes), sheet_name=None)
    need = ["Licensing", "FeesInterest", "Disclosures", "SOL"]
    missing = [s for s in need if s not in rules]
    if missing:
        raise ValueError(f"Rules workbook missing sheets: {', '.join(missing)}")
    for s in need:
        df = rules[s].copy()
        if "StateCode" in df.columns:
            df["StateCode"] = df["StateCode"].astype(str).str.upper().str.strip()
        rules[s] = df
    return rules

def licensing_ok(state, lic_df, licensed_states):
    """Pass licensing if user checked this state; else use rules."""
    if state in licensed_states:
        return True, "Licensed in this state"
    rec = lic_df[lic_df["StateCode"] == state]
    if rec.empty:
        return False, "No licensing record"
    required = str(rec.iloc[0].get("LicenseRequired", "No")).strip().lower() in {"yes", "y", "true", "1"}
    return (not required, "License required" if required else "No license required")

def interest_ok(row, fees_df):
    rec = fees_df[fees_df["StateCode"] == row["consumer_state"]]
    if rec.empty:
        return False, "No interest rule for state"
    max_apr = rec.iloc[0].get("MaxInterestAllowed")
    req = row.get("interest_rate_requested")
    if pd.isna(req) or req == "":
        return True, "No interest requested"
    try:
        req = float(req)
    except Exception:
        return False, "Invalid requested APR"
    try:
        max_apr = float(max_apr)
    except Exception:
        return False, "Interest not allowed/unspecified"
    return (req <= max_apr, f"Requested {req}% vs max {max_apr}%")

def fees_ok(row, fees_df):
    rec = fees_df[fees_df["StateCode"] == row["consumer_state"]]
    if rec.empty:
        return False, "No fee rule for state"
    allowed = str(rec.iloc[0].get("ClientAddedFeesAllowed", "No")).strip().lower() in {"yes", "y", "true", "1"}
    raw = row.get("client_fees_requested", "")
    requested = "" if pd.isna(raw) else str(raw).strip()
    if requested == "":
        return True, "No client-added fees requested"
    return (allowed, "Allowed" if allowed else "Client-added fees not allowed")

def disclosures_for(state, disc_df):
    rec = disc_df[disc_df["StateCode"] == state]
    if rec.empty:
        return "", ""
    return rec.iloc[0].get("RequiredDisclaimers", ""), rec.iloc[0].get("ValidationNoticeVersion", "")

def sol_status(row, sol_df):
    state = row["consumer_state"]
    product = (row.get("portfolio_type") or "").strip().lower()
    col = "SOL_OpenAccount" if product == "open" else "SOL_Contract"

    rec = sol_df[sol_df["StateCode"] == state]
    if rec.empty or col not in rec.columns:
        return "unknown", "No SOL record"

    raw_years = rec.iloc[0][col]
    try:
        years = float(raw_years)
        if pd.isna(years):
            return "unknown", "Missing/invalid SOL years"
    except Exception:
        return "unknown", "Invalid SOL years"

    basis = row.get("last_payment_date") or row.get("chargeoff_date") or row.get("contract_open_date")
    if basis is None:
        return "unknown", "No basis date"

    try:
        expire = basis + relativedelta(years=int(years))
    except Exception:
        return "unknown", "Could not compute expiration"

    return ("outside_SOL", f"Expired {expire.date()} (years={years})") if datetime.utcnow() > expire \
           else ("within_SOL", f"Expires {expire.date()} (years={years})")

# ---------------- Sidebar: Uploads ----------------
with st.sidebar:
    st.header("Upload")
    placement = st.file_uploader("Placement file (CSV/XLSX)", type=["csv", "xlsx", "xls"])
    rules_file = st.file_uploader("Rules workbook (XLSX)", type=["xlsx", "xls"])
    run_checks = st.checkbox("Run checks", value=True)

if not placement or not rules_file:
    st.info("Upload both files to continue.")
    st.stop()

# ---------------- Load inputs ----------------
try:
    rules = load_rules(rules_file.read())
except Exception as e:
    st.error(f"Rules workbook error: {e}")
    st.stop()

lic_df = rules["Licensing"]; fees_df = rules["FeesInterest"]
disc_df = rules["Disclosures"]; sol_df = rules["SOL"]

try:
    df = pd.read_csv(placement) if placement.name.lower().endswith(".csv") else pd.read_excel(placement)
except Exception as e:
    st.error(f"Placement file error: {e}")
    st.stop()

required_cols = [
    "account_id","consumer_state","portfolio_type","principal_amount",
    "interest_rate_requested","client_fees_requested",
    "contract_open_date","chargeoff_date","last_payment_date",
    "medical_flag","litigation_intent"
]
missing = [c for c in required_cols if c not in df.columns]
if missing:
    st.error("Placement file missing columns: " + ", ".join(missing))
    st.stop()

work = df.copy()
work["consumer_state"] = work["consumer_state"].astype(str).str.upper().str.strip()
for c in ["contract_open_date","chargeoff_date","last_payment_date"]:
    work[c] = work[c].apply(parse_date)

# ---------------- Sidebar: Licensing override (ALL states + DC) ----------------
FULL_STATES = [
    "AL","AK","AZ","AR","CA","CO","CT","DE","DC","FL","GA","HI","ID","IL","IN","IA","KS","KY","LA","ME",
    "MD","MA","MI","MN","MS","MO","MT","NE","NV","NH","NJ","NM","NY","NC","ND","OH","OK","OR","PA","RI",
    "SC","SD","TN","TX","UT","VT","VA","WA","WV","WI","WY"
]
with st.sidebar:
    st.header("Licensing override")
    # union of full list + whatever is in the rules sheet
    codes_from_rules = lic_df["StateCode"].dropna().astype(str).str.upper().unique().tolist()
    all_codes = sorted(set(FULL_STATES) | set(codes_from_rules))

    st.caption("Check the states you are licensed in **for this run** (overrides workbook).")
    cols = st.columns(5)  # 5 columns = compact grid for 51 codes
    licensed_states = []
    for i, s in enumerate(all_codes):
        if cols[i % 5].checkbox(s, value=False, key=f"lic_{s}"):
            licensed_states.append(s)

# ---------------- Checks & Output ----------------
if run_checks:
    rows = []
    for _, r in work.iterrows():
        st_code = r["consumer_state"]
        licOK, licMsg = licensing_ok(st_code, lic_df, licensed_states)
        intOK, intMsg = interest_ok(r, fees_df)
        feeOK, feeMsg = fees_ok(r, fees_df)
        solStat, solMsg = sol_status(r, sol_df)
        discText, vn = disclosures_for(st_code, disc_df)

        reasons = []
        passed = True
        if not licOK: passed=False; reasons.append(f"Licensing: {licMsg}")
        if not intOK: passed=False; reasons.append(f"Interest: {intMsg}")
        if not feeOK: passed=False; reasons.append(f"Fees: {feeMsg}")
        if str(r.get("litigation_intent","No")).lower() in {"yes","y","true","1"} and solStat != "within_SOL":
            passed=False; reasons.append(f"Litigation blocked: SOL {solStat} – {solMsg}")

        rows.append({
            "account_id": r["account_id"],
            "consumer_state": st_code,
            "portfolio_type": r.get("portfolio_type"),
            "principal_amount": r.get("principal_amount"),
            "pass": passed,
            "reasons": "; ".join(reasons) if reasons else "OK",
            "sol_status": solStat,
            "sol_basis": solMsg,
            "interest_check": intMsg,
            "fees_check": feeMsg,
            "disclosures": discText,
            "validation_notice_version": vn
        })

    out = pd.DataFrame(rows)

    st.subheader("Summary")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Accounts", len(out))
    c2.metric("Pass", int((out["pass"] == True).sum()))
    c3.metric("Fail", int((out["pass"] == False).sum()))
    c4.metric("Outside SOL", int((out["sol_status"] == "outside_SOL").sum()))

    st.subheader("Results")
    col1, col2, col3 = st.columns(3)
    states = col1.multiselect("State", sorted(out["consumer_state"].dropna().unique().tolist()))
    ptypes = col2.multiselect("Portfolio type", sorted(out["portfolio_type"].dropna().unique().tolist()))
    pf = col3.selectbox("Pass/Fail", ["All","Pass","Fail"], index=0)

    filt = out.copy()
    if states: filt = filt[filt["consumer_state"].isin(states)]
    if ptypes: filt = filt[filt["portfolio_type"].isin(ptypes)]
    if pf != "All": filt = filt[filt["pass"] == (pf=="Pass")]
    st.dataframe(filt, use_container_width=True, height=420)

    st.download_button(
        "Download filtered results (CSV)",
        data=filt.to_csv(index=False).encode("utf-8"),
        file_name="compliance_results.csv",
        mime="text/csv"
    )

    st.subheader("Per-State Disclosures (from rules)")
    disc_view = rules["Disclosures"][["StateCode","RequiredDisclaimers","ValidationNoticeVersion","MedicalDebtRestrictions"]].copy()
    st.dataframe(disc_view, use_container_width=True, height=300)
else:
    st.warning("Checks are disabled. Enable 'Run checks' in the sidebar.")
