"""Synthetic CRM source-system extracts, with deliberate mess.

Writes CSV extracts to data/raw/<batch>/ . Two batches simulate an initial
load and a later incremental delivery that contains late-arriving updates and
re-delivered rows, so ingestion must be idempotent.

Mess injected on purpose (the point of the project is cleaning it):
  * duplicate accounts with name variants ("Acme Inc." / "ACME, Inc" / "Acme")
  * inconsistent segment and stage labels, mixed date formats
  * null owners, null / mixed-case emails, duplicate contacts
  * duplicate and out-of-order stage events, re-delivered events
  * a few deals with impossible dates (closed before created)
"""

from __future__ import annotations

import argparse
import shutil
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from . import AS_OF_DATE, RAW_DIR

START = date(2025, 1, 1)

FIRST = ["Ava", "Liam", "Maya", "Noah", "Priya", "Ethan", "Sofia", "Lucas", "Zara", "Omar",
         "Chloe", "Diego", "Hana", "Marcus", "Isla", "Arjun", "Nora", "Felix", "Leila", "Owen",
         "Tessa", "Rafael", "Mei", "Jonas", "Amara", "Caleb", "Dana", "Ivan", "Rosa", "Theo"]
LAST = ["Nguyen", "Patel", "Garcia", "Kim", "Okafor", "Silva", "Hughes", "Rossi", "Haddad",
        "Larsen", "Tanaka", "Moreau", "Brooks", "Cohen", "Reyes", "Novak", "Bauer", "Khan",
        "Ortiz", "Walsh", "Fischer", "Mensah", "Costa", "Lindqvist", "Banerjee"]
ORG_A = ["Summit", "Harbor", "Blue", "Northwind", "Ironbridge", "Bright", "Cedar", "Atlas",
         "Pioneer", "Lumen", "Keystone", "Redwood", "Silverline", "Ember", "Quartz", "Vertex",
         "Meridian", "Falcon", "Orchid", "Granite", "Beacon", "Sterling", "Aurora", "Tidal"]
ORG_B = ["Dynamics", "Logistics", "Health", "Capital", "Foods", "Systems", "Labs", "Partners",
         "Energy", "Retail", "Analytics", "Works", "Group", "Networks", "Robotics", "Media"]
SUFFIX = ["Inc.", "LLC", "Corp", "Co.", "Ltd"]
INDUSTRIES = ["Software", "Healthcare", "Manufacturing", "Retail", "Financial Services", "Logistics"]
TITLES = ["VP Operations", "Director of IT", "Head of Procurement", "CFO", "COO", "Operations Manager",
          "Founder", "Data Lead"]
TEAMS = {"East": "Team East", "West": "Team West", "Central": "Team Central"}

# source -> (win-rate multiplier, monthly spend)
SOURCES = {
    "Referral": (1.35, 1500),
    "Inbound Web": (1.0, 7000),
    "Outbound": (0.75, 9000),
    "Events": (0.9, 12000),
    "Partner": (1.15, 4000),
}
SEGMENTS = {"SMB": (4000, 25000, 1.15), "Mid-Market": (20000, 90000, 1.0), "Enterprise": (80000, 400000, 0.8)}

# base stage-to-stage advance probability
ADVANCE = {"Lead": 0.62, "Qualified": 0.60, "Proposal": 0.55, "Negotiation": 0.62}
# days spent in each stage (mean)
STAGE_DAYS = {"Lead": 6, "Qualified": 11, "Proposal": 16, "Negotiation": 13}
NEXT = {"Lead": "Qualified", "Qualified": "Proposal", "Proposal": "Negotiation", "Negotiation": "Closed Won"}

SEGMENT_DIRTY = {"SMB": ["SMB", "smb", "Small Business", "S.M.B."],
                 "Mid-Market": ["Mid-Market", "mid market", "MM", "Mid Market"],
                 "Enterprise": ["Enterprise", "enterprise", "ENT", "Large"]}
STAGE_DIRTY = {"Lead": ["Lead", "lead", "New Lead"],
               "Qualified": ["Qualified", "qualified", "SQL"],
               "Proposal": ["Proposal", "proposal sent", "Proposal"],
               "Negotiation": ["Negotiation", "negotiating", "Negotiation"],
               "Closed Won": ["Closed Won", "closed-won", "Won"],
               "Closed Lost": ["Closed Lost", "closed-lost", "Lost"]}


def _dirty_name(rng: np.random.Generator, base: str) -> str:
    kind = rng.integers(0, 5)
    core = base.rsplit(" ", 1)[0] if base.split()[-1] in SUFFIX else base
    if kind == 0:
        return base.upper()
    if kind == 1:
        return core
    if kind == 2:
        return core + ", " + rng.choice(SUFFIX)
    if kind == 3:
        return "  " + base + " "
    return core.replace(" ", "") if rng.random() < 0.3 else base.lower()


def build(seed: int = 7) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    end = datetime.fromisoformat(AS_OF_DATE)

    # ---- users ----------------------------------------------------------
    users = []
    regions = list(TEAMS)
    for i in range(14):
        users.append({
            "user_id": f"U{i+1:03d}",
            "full_name": f"{FIRST[i]} {LAST[i]}",
            "region": regions[i % 3],
            "team": TEAMS[regions[i % 3]],
            "hired_on": (START - timedelta(days=int(rng.integers(30, 900)))).isoformat(),
            "skill": float(np.clip(rng.normal(1.0, 0.18), 0.6, 1.5)),  # hidden; dropped on write
        })
    users_df = pd.DataFrame(users)

    # ---- accounts (with duplicates) -------------------------------------
    n_true = 420
    seen: set[str] = set()
    true_accounts = []
    while len(true_accounts) < n_true:
        name = f"{rng.choice(ORG_A)} {rng.choice(ORG_B)} {rng.choice(SUFFIX)}"
        if name in seen:
            continue
        seen.add(name)
        seg = rng.choice(list(SEGMENTS), p=[0.5, 0.35, 0.15])
        true_accounts.append({"true_name": name, "segment": seg, "industry": str(rng.choice(INDUSTRIES))})

    accounts, acct_of_true = [], {}
    aid = 1
    for t, a in enumerate(true_accounts):
        created = START + timedelta(days=int(rng.integers(-120, 560)))
        rows = 1 + (1 if rng.random() < 0.14 else 0) + (1 if rng.random() < 0.03 else 0)
        for r in range(rows):
            owner = rng.choice(users_df["user_id"]) if rng.random() > 0.05 else None
            seg_label = str(rng.choice(SEGMENT_DIRTY[a["segment"]], p=[0.55, 0.15, 0.15, 0.15]))
            accounts.append({
                "account_id": f"A{aid:05d}",
                "account_name": a["true_name"] if r == 0 else _dirty_name(rng, a["true_name"]),
                "industry": a["industry"] if rng.random() > 0.04 else None,
                "segment": seg_label,
                "owner_id": owner,
                "created_at": (created + timedelta(days=r * int(rng.integers(1, 40)))).isoformat(),
            })
            if r == 0:
                acct_of_true[t] = f"A{aid:05d}"
            aid += 1
    accounts_df = pd.DataFrame(accounts)

    # ---- contacts ---------------------------------------------------------
    contacts, cid = [], 1
    for t, a in enumerate(true_accounts):
        for _ in range(int(rng.integers(1, 4))):
            f, l = str(rng.choice(FIRST)), str(rng.choice(LAST))
            domain = a["true_name"].split()[0].lower() + ".com"
            email = f"{f}.{l}@{domain}"
            variants = 2 if rng.random() < 0.08 else 1
            for v in range(variants):
                contacts.append({
                    "contact_id": f"C{cid:05d}",
                    "account_id": acct_of_true[t],
                    "first_name": f if v == 0 else f.lower(),
                    "last_name": l if v == 0 else l.upper(),
                    "email": (None if rng.random() < 0.05 else (email if v == 0 else email.upper())),
                    "title": str(rng.choice(TITLES)),
                    "created_at": (START + timedelta(days=int(rng.integers(0, 600)))).isoformat(),
                })
                cid += 1
    contacts_df = pd.DataFrame(contacts)

    # ---- deals + stage events ------------------------------------------------
    seg_of = {acct_of_true[t]: a["segment"] for t, a in enumerate(true_accounts)}
    skill = dict(zip(users_df["user_id"], users_df["skill"]))
    deals, events, activities = [], [], []
    did, eid, actid = 1, 1, 1
    n_deals = 1500
    for _ in range(n_deals):
        t = int(rng.integers(0, n_true))
        account_id = acct_of_true[t]
        seg = seg_of[account_id]
        lo, hi, seg_mult = SEGMENTS[seg]
        source = str(rng.choice(list(SOURCES), p=[0.14, 0.34, 0.24, 0.14, 0.14]))
        src_mult = SOURCES[source][0]
        owner = str(rng.choice(users_df["user_id"]))
        # deals created through ~ 11 months before as-of so most have time to resolve
        created = datetime.combine(START, datetime.min.time()) + timedelta(
            days=float(rng.beta(1.6, 1.25) * 690), hours=float(rng.integers(8, 18)))
        if created > end:
            created = end - timedelta(days=float(rng.integers(1, 40)))
        amount = float(round(np.exp(rng.uniform(np.log(lo), np.log(hi))), -2))
        p_mult = seg_mult * src_mult * skill[owner]

        stage, ts = "Lead", created
        path = [("Lead", ts)]
        outcome_stage, closed_at = None, None
        while stage in ADVANCE:
            ts = ts + timedelta(days=float(rng.gamma(2.0, STAGE_DAYS[stage] / 2.0)))
            if ts > end:
                break
            p = min(0.93, ADVANCE[stage] * p_mult)
            if rng.random() < p:
                stage = NEXT[stage]
                path.append((stage, ts))
            else:
                stage = "Closed Lost"
                path.append((stage, ts))
                break
        if stage in ("Closed Won", "Closed Lost"):
            closed_at = path[-1][1]
        current = path[-1][0]

        expected_close = (created + timedelta(days=float(rng.normal(52, 14)))).date().isoformat()
        deals.append({
            "deal_id": f"D{did:05d}",
            "account_id": account_id,
            "owner_id": owner if rng.random() > 0.015 else None,
            "lead_source": source if rng.random() > 0.02 else None,
            "amount": amount if rng.random() > 0.015 else None,
            "stage": str(rng.choice(STAGE_DIRTY[current], p=[0.7, 0.15, 0.15] if len(STAGE_DIRTY[current]) == 3 else None)),
            "created_at": created.isoformat(timespec="seconds"),
            "expected_close_date": expected_close,
            "closed_at": closed_at.isoformat(timespec="seconds") if closed_at else None,
            "updated_at": path[-1][1].isoformat(timespec="seconds"),
        })

        for stg, when in path:
            events.append({"event_id": f"E{eid:06d}", "deal_id": f"D{did:05d}", "stage": str(rng.choice(STAGE_DIRTY[stg], p=[0.7, 0.15, 0.15])),
                           "changed_at": when.isoformat(timespec="seconds")})
            eid += 1

        # activities between creation and last event (or as-of for open deals)
        last = closed_at if closed_at else min(end, path[-1][1] + timedelta(days=float(rng.gamma(2.0, 12.0))))
        span_days = max(1.0, (last - created).total_seconds() / 86400)
        n_act = int(np.clip(rng.poisson(1.5 + span_days / 9), 1, 40))
        deal_contacts = contacts_df.loc[contacts_df["account_id"] == account_id, "contact_id"].tolist()
        for _a in range(n_act):
            at = created + timedelta(days=float(rng.uniform(0, span_days)))
            activities.append({
                "activity_id": f"T{actid:06d}", "deal_id": f"D{did:05d}",
                "contact_id": str(rng.choice(deal_contacts)) if deal_contacts else None,
                "owner_id": owner, "activity_type": str(rng.choice(["call", "email", "meeting", "demo"], p=[0.3, 0.4, 0.2, 0.1])),
                "occurred_at": at.isoformat(timespec="seconds"),
            })
            actid += 1
        did += 1

    deals_df = pd.DataFrame(deals)
    events_df = pd.DataFrame(events)
    activities_df = pd.DataFrame(activities)

    # ---- injected anomalies -------------------------------------------------
    # impossible dates: closed before created (flag for the DQ report)
    closed_idx = deals_df.index[deals_df["closed_at"].notna()]
    for i in rng.choice(closed_idx, size=6, replace=False):
        deals_df.loc[i, "closed_at"] = (datetime.fromisoformat(deals_df.loc[i, "created_at"]) - timedelta(days=3)).isoformat(timespec="seconds")
    # duplicate event rows with new IDs (same deal/stage/time)
    dup = events_df.sample(n=60, random_state=seed).copy()
    dup["event_id"] = [f"E{900000 + i}" for i in range(len(dup))]
    events_df = pd.concat([events_df, dup], ignore_index=True)
    # a handful of mixed date formats in deals
    for i in rng.choice(deals_df.index, size=25, replace=False):
        d = datetime.fromisoformat(deals_df.loc[i, "created_at"])
        deals_df.loc[i, "created_at"] = d.strftime("%m/%d/%Y %H:%M")

    # ---- marketing spend ---------------------------------------------------
    months = pd.period_range(START, pd.Timestamp(end).to_period("M"), freq="M")
    spend = [{"month": str(m), "lead_source": s, "spend": round(base * float(rng.uniform(0.85, 1.2)), 2)}
             for m in months for s, (_, base) in SOURCES.items()]
    spend_df = pd.DataFrame(spend)

    return {"users": users_df.drop(columns=["skill"]), "accounts": accounts_df, "contacts": contacts_df,
            "deals": deals_df, "deal_stage_events": events_df, "activities": activities_df,
            "marketing_spend": spend_df}


def write_batches(out_dir=RAW_DIR, seed: int = 7) -> None:
    """Split the extract into two deliveries.

    batch_001: everything created up to the cutoff.
    batch_002: rows after the cutoff PLUS re-delivered rows from batch_001
               (overlap) PLUS corrected values for some earlier rows.
    """
    tables = build(seed)
    rng = np.random.default_rng(seed + 1)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    cutoff = pd.Timestamp("2026-04-30")

    ts_col = {"accounts": "created_at", "contacts": "created_at", "deals": "updated_at",
              "deal_stage_events": "changed_at", "activities": "occurred_at"}
    for name, df in tables.items():
        b1, b2 = out_dir / "batch_001", out_dir / "batch_002"
        b1.mkdir(parents=True, exist_ok=True)
        b2.mkdir(parents=True, exist_ok=True)
        if name in ts_col:
            ts = pd.to_datetime(df[ts_col[name]], format="mixed", errors="coerce")
            early, late = df[ts <= cutoff], df[ts > cutoff]
            overlap = early.sample(frac=0.03, random_state=seed) if len(early) else early
            df2 = pd.concat([late, overlap], ignore_index=True)
            df1 = early
        else:  # users, marketing_spend are small snapshots; send in full twice
            df1, df2 = df, df
        df1.to_csv(b1 / f"{name}.csv", index=False)
        df2.to_csv(b2 / f"{name}.csv", index=False)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    write_batches(seed=args.seed)
    print(f"wrote synthetic extracts to {RAW_DIR}")


if __name__ == "__main__":
    main()
