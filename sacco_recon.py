"""SACCO payments and check-off reconciliation: Tokim Analytics demo.

All data is synthetic, for a fictional SACCO (Kerio Highlands SACCO). Every
member, employer and figure is invented. Problems are planted on purpose and
each payment carries its true owner ("truth") so the matching can be scored.

Run:  streamlit run sacco_recon.py
"""
import difflib
import random
import re
from datetime import date, timedelta

import pandas as pd

MONTH = date(2026, 11, 1)          # reconciliation month
DUE_DAY = 10                       # check-off due by the 10th of the next month
EMPLOYERS = ["Highland County Government", "Valley Water Company", "Ridge Teachers Board", "Kerio Agro Processors"]
SASRA = [(0, "Performing", .01), (1, "Watch", .05), (6, "Substandard", .25), (12, "Doubtful", .50), (999, "Loss", 1.0)]


# ------------------------------------------------------------------ synthetic data
def generate_data(seed=1, n=600):
    rnd = random.Random(seed)
    first = ["James", "Mary", "Peter", "Grace", "John", "Faith", "Samuel", "Esther", "Daniel", "Lucy", "Kiprop", "Chebet",
             "Wilson", "Sharon", "Collins", "Caroline", "Philip", "Nancy", "Isaac", "Beatrice", "Moses", "Lilian", "Joyce", "Victor"]
    last = ["Kamau", "Rotich", "Cheruiyot", "Koech", "Mutai", "Ochieng", "Wafula", "Barasa", "Kiplagat", "Sang", "Tanui",
            "Maina", "Langat", "Kimani", "Bett", "Jepkosgei", "Kibet", "Kosgei", "Biwott", "Kirui", "Ngetich", "Jeptoo",
            "Chepkoech", "Kiprono", "Rono", "Too", "Kiptoo", "Kemboi", "Yego", "Ruto", "Korir", "Chirchir", "Keter", "Tum"]
    assert len(first) * len(last) > n * 1.3, "not enough name combinations"
    names, seen = [], set()
    while len(names) < n:
        nm = f"{rnd.choice(first)} {rnd.choice(last)}"
        if nm not in seen:
            seen.add(nm)
            names.append(nm)
    mem = pd.DataFrame({
        "member_no": [f"M{i+1:05d}" for i in range(n)], "name": names,
        "phone": [f"2547{rnd.randint(10, 99)}{rnd.randint(100000, 999999)}" for _ in range(n)],
        "employer": [rnd.choices(EMPLOYERS + ["Self-employed"], [.34, .14, .26, .10, .16])[0] for _ in range(n)],
        "monthly_deposit": [rnd.choice([1000, 2000, 3000, 5000, 10000]) for _ in range(n)]})
    loans, ln = [], 0
    for _, m in mem.iterrows():
        if rnd.random() < .7:
            ln += 1
            principal = rnd.choice([50, 100, 200, 300, 500, 800, 1200]) * 1000
            inst = int(round(principal / rnd.choice([12, 24, 36, 48]) * 1.12, -2))
            loans.append({"loan_no": f"L{ln:06d}", "member_no": m.member_no, "balance": principal * rnd.uniform(.3, .95),
                          "installment": inst, "months_in_arrears": 0})
    loans = pd.DataFrame(loans)
    loans["balance"] = loans.balance.round(-2)
    # some loans are genuinely in arrears already
    real_bad = loans.sample(frac=.04, random_state=seed).index
    loans.loc[real_bad, "months_in_arrears"] = [rnd.choice([2, 3, 5, 8, 14]) for _ in real_bad]

    mname = dict(zip(mem.member_no, mem.name))
    mloan = loans.groupby("member_no").loan_no.first().to_dict()
    inst = dict(zip(loans.loan_no, loans.installment))
    planted = []

    # ---------------- check-off: SACCO's demand list, employer's returned schedule, bank credit
    demand, sched, credits = [], [], []
    for emp in EMPLOYERS:
        staff = mem[mem.employer == emp]
        for _, m in staff.iterrows():
            lno = mloan.get(m.member_no, "")
            rep = inst.get(lno, 0)
            demand.append({"employer": emp, "member_no": m.member_no, "name": m["name"], "deposit": m.monthly_deposit,
                           "loan_no": lno, "repayment": rep})
            r = rnd.random()
            if emp == "Highland County Government" and r < .07:      # deducted? not on schedule (left payroll / not deducted)
                planted.append(("Check-off", "Missing from employer schedule", m.member_no, emp))
                continue
            dep, rp = m.monthly_deposit, rep
            if r > .96 and rep:                                       # partial deduction
                rp = int(rep * .5)
                planted.append(("Check-off", "Short deduction", m.member_no, emp))
            sched.append({"employer": emp, "staff_no": f"S{rnd.randint(10000, 99999)}", "member_no": m.member_no,
                          "name": m["name"].upper(), "deposit": dep, "repayment": rp})
        if emp == "Valley Water Company":                              # a name not in the SACCO at all
            sched.append({"employer": emp, "staff_no": "S55555", "member_no": "", "name": "BRIAN OTIENO",
                          "deposit": 2000, "repayment": 0})
            planted.append(("Check-off", "Unknown person on schedule", "BRIAN OTIENO", emp))
        tot = sum(s["deposit"] + s["repayment"] for s in sched if s["employer"] == emp)
        paid, when = tot, date(2026, 12, rnd.randint(3, 9))
        if emp == "Highland County Government":                        # remits late and short
            paid, when = int(tot * .82), date(2026, 12, 23)
            planted.append(("Check-off", "Bank credit short of schedule and late", "", emp))
        if emp == "Kerio Agro Processors":
            paid, when = 0, None
            planted.append(("Check-off", "No remittance received", "", emp))
        if paid:
            credits.append({"employer": emp, "value_date": when, "amount": paid, "narrative": f"{emp.upper()} NOV CHECKOFF"})

    # ---------------- paybill: self-employed + top-ups; account = member no or loan no
    pays, k = [], 0
    for _, m in mem.iterrows():
        if m.employer != "Self-employed" and rnd.random() > .15:
            continue
        lno = mloan.get(m.member_no)
        targets = [("deposit", m.member_no, m.monthly_deposit)]
        if lno and m.employer == "Self-employed":
            targets.append(("loan", lno, inst[lno]))
        for kind, acct, amt in targets:
            if rnd.random() < .1:
                continue
            k += 1
            ref, roll = acct, rnd.random()
            if roll < .07:
                ref = ""
            elif roll < .12:
                ref = acct[:-1] + str((int(acct[-1]) + rnd.randint(1, 8)) % 10)
            elif roll < .15:
                ref = rnd.choice(["DEPOSIT", "LOAN", "SAVINGS", m["name"].split()[1].upper()])
            payer, phone = m["name"].upper(), m.phone
            if rnd.random() < .25:                       # paid from a phone not on the member record
                phone = f"2547{rnd.randint(10, 99)}{rnd.randint(100000, 999999)}"
            if ref == acct and rnd.random() < .06:       # someone else pays, with the member's correct number
                if rnd.random() < .5:
                    o = mem.sample(1, random_state=rnd.randint(0, 10**6)).iloc[0]
                    payer, phone = o["name"].upper(), o.phone
                else:
                    payer = f"{rnd.choice(first)} {rnd.choice(['Jelagat', 'Cherotich', 'Kiptanui', 'Jerop'])}".upper()
                    phone = f"2547{rnd.randint(10, 99)}{rnd.randint(100000, 999999)}"
            if ref != acct and rnd.random() < .35:       # paid by a relative: name and phone both unknown
                payer = f"{rnd.choice(first)} {rnd.choice(['Jelagat', 'Cherotich', 'Kiptanui', 'Jerop'])}".upper()
                phone = f"2547{rnd.randint(10, 99)}{rnd.randint(100000, 999999)}"
            pays.append({"receipt_no": f"RL{k:07d}X", "date": MONTH + timedelta(days=rnd.randint(0, 29)), "amount": amt,
                         "account_ref": ref, "payer": payer, "phone": phone,
                         "truth_member": m.member_no, "truth_kind": kind})
    return (mem, loans, pd.DataFrame(demand), pd.DataFrame(sched), pd.DataFrame(credits),
            pd.DataFrame(pays), pd.DataFrame(planted, columns=["area", "issue", "who", "employer"]))


# ------------------------------------------------------------------ check-off reconciliation
def checkoff(mem, demand, sched, credits):
    d = demand.copy()
    d["demanded"] = d.deposit + d.repayment
    s = sched.copy()
    s["scheduled"] = s.deposit + s.repayment
    m = d.merge(s[["employer", "member_no", "scheduled"]], on=["employer", "member_no"], how="left")
    m["scheduled"] = m.scheduled.fillna(0)
    m["status"] = "OK"
    m.loc[m.scheduled == 0, "status"] = "Not on employer schedule"
    m.loc[(m.scheduled > 0) & (m.scheduled < m.demanded), "status"] = "Short deduction"
    unknown = s[~s.member_no.isin(mem.member_no)].assign(status="Not a SACCO member")
    by = []
    for emp, g in m.groupby("employer"):
        sc = s[s.employer == emp].scheduled.sum()
        cr = credits[credits.employer == emp]
        paid = cr.amount.sum()
        vd = cr.value_date.max() if len(cr) else None
        late = vd is not None and vd > date(MONTH.year + (MONTH.month == 12), MONTH.month % 12 + 1, DUE_DAY)
        by.append({"employer": emp, "members": len(g), "demanded": g.demanded.sum(), "on_schedule": sc, "bank_credit": paid,
                   "shortfall_vs_demand": g.demanded.sum() - paid, "schedule_vs_bank": sc - paid,
                   "received": vd.strftime("%d %b") if vd else "Not received",
                   "flag": ("Not received" if not paid else "Late and short" if late and paid < sc else
                            "Late" if late else "Short" if paid < sc else
                            "Schedule short of deduction list" if sc < g.demanded.sum() else "OK")})
    return pd.DataFrame(by), m[m.status != "OK"], unknown


# ------------------------------------------------------------------ paybill allocation
def _sim(a, b):
    return difflib.SequenceMatcher(None, str(a).title(), str(b).title()).ratio()


def _one_off(a, b):
    """True if b is a's number with one digit mistyped or two neighbours swapped."""
    a, b = str(a), str(b)
    if len(a) != len(b) or a == b:
        return False
    diff = [i for i in range(len(a)) if a[i] != b[i]]
    return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])


def _same_person(a, b):
    """Full names close AND surnames match, so a shared first name is not enough."""
    pa, pb = str(a).title().split(), str(b).title().split()
    return bool(pa and pb) and _sim(a, b) >= .75 and _sim(pa[-1], pb[-1]) >= .85


def _name_match(payer, names):
    """Closest member name, accepted only if the surname matches too, so a
    relative who shares a first name is not mistaken for the member."""
    hit = difflib.get_close_matches(str(payer).title(), names, n=3, cutoff=.85)
    p = str(payer).title().split()
    for h in hit:
        hp = h.split()
        if p and hp and _sim(p[-1], hp[-1]) >= .85:
            return h
    return None


def allocate(mem, loans, pays):
    by_no = dict(zip(mem.member_no, mem.name))
    by_phone = dict(zip(mem.phone, mem.member_no))
    loan_owner = dict(zip(loans.loan_no, loans.member_no))
    member_loan = loans.groupby("member_no").loan_no.first().to_dict()
    inst = dict(zip(loans.loan_no, loans.installment))
    dep = dict(zip(mem.member_no, mem.monthly_deposit))
    names = mem.name.tolist()
    out = []
    for _, r in pays.iterrows():
        ref = str(r.account_ref).strip().upper()
        payer = str(r.payer)
        owner, kind = None, None
        if re.fullmatch(r"M\d{5}", ref) and ref in by_no:
            owner, kind = ref, "deposit"
        elif re.fullmatch(r"L\d{6}", ref) and ref in loan_owner:
            owner, kind = loan_owner[ref], "loan"
        name_ok = owner is not None and _same_person(payer, by_no[owner])
        phone_m = by_phone.get(str(r.phone))
        if owner and name_ok:
            mid, basis, flag = owner, "reference + name agree", "Allocated"
        else:
            cand = phone_m
            basis = "payer phone on member record" if cand else ""
            if not cand:
                hit = _name_match(payer, names)
                if hit:
                    cand = mem.loc[mem.name == hit, "member_no"].iloc[0]
                    basis = "payer name"
            own_ref = (cand if kind == "deposit" else member_loan.get(cand, "")) if cand else ""
            expected = {dep.get(owner, -1), inst.get(member_loan.get(owner, ""), -1)} if owner else set()
            if owner and cand and cand != owner and _one_off(ref, own_ref):
                mid, flag = cand, "Mistyped number: corrected to the payer, verify"
            elif owner and cand and cand != owner:
                mid, basis, flag = owner, "valid reference; payer is another member", "Allocated: paid by another member"
            elif owner and r.amount in expected:
                mid, basis, flag = owner, "valid reference; amount fits", "Paid by someone else: allocated by reference, verify"
            elif owner:
                mid, basis, flag = None, "valid reference, but payer and amount don't fit", "Held: confirm with payer before posting"
            elif cand:
                mid, flag = cand, "No valid reference: allocated by " + basis + ", verify"
            else:
                mid, basis, flag = None, "no match", "Unallocated: hold in suspense, call payer"
        if mid and (kind is None or not flag.startswith("Allocated")):
            lno = member_loan.get(mid)
            if re.fullmatch(r"L\d{6}", ref) or "LOAN" in ref:
                kind = "loan" if lno else "deposit"
            elif re.fullmatch(r"M\d{5}", ref) or "DEPOSIT" in ref or "SAVING" in ref:
                kind = "deposit"
            elif lno and abs(r.amount - inst[lno]) < 1:
                kind = "loan"
            else:
                kind = "deposit"
        out.append({**r.to_dict(), "member_no": mid, "posted_to": kind if mid else "suspense",
                    "loan_no": member_loan.get(mid) if mid and kind == "loan" else "", "basis": basis, "flag": flag})
    return pd.DataFrame(out)


# ------------------------------------------------------------------ arrears that aren't
def sasra_class(months):
    for lim, cls, rate in SASRA:
        if months <= lim:
            return cls, rate
    return "Loss", 1.0


def false_arrears(loans, alloc, checkoff_exc, mem, sched, credits):
    """Loans the ledger will show as missing November's instalment, and which of
    those are only reconciliation gaps (money paid but not posted to the loan)."""
    l = loans.merge(mem[["member_no", "employer"]], on="member_no")
    ok = alloc.flag.str.startswith("Allocated")
    paid_loan = alloc[(alloc.posted_to == "loan") & ok].groupby("member_no").amount.sum()
    fixable = alloc[(alloc.posted_to == "loan") & ~ok & alloc.member_no.notna()].groupby("member_no").amount.sum()
    suspense_truth = set(alloc[alloc.member_no.isna()].truth_member) if "truth_member" in alloc else set()
    paid_emp = set(credits.employer)
    sched_members = set(sched.member_no)
    rows = []
    for _, r in l.iterrows():
        if r.employer != "Self-employed":
            on_ledger = r.employer in paid_emp and r.member_no in sched_members
            missing_reason = "" if on_ledger else ("Employer did not remit" if r.employer not in paid_emp else "Not on employer schedule")
            recon_gap = False
        else:
            on_ledger = r.member_no in paid_loan.index
            recon_gap = (not on_ledger) and r.member_no in fixable.index
            missing_reason = "" if on_ledger else ("Paid but not posted to the loan" if recon_gap else
                                                   "Possibly paid: money in suspense" if r.member_no in suspense_truth else "No payment found")
        if on_ledger:
            continue
        new_m = r.months_in_arrears + 1
        c0, p0 = sasra_class(r.months_in_arrears)
        c1, p1 = sasra_class(new_m)
        rows.append({"loan_no": r.loan_no, "member_no": r.member_no, "employer": r.employer, "balance": r.balance,
                     "reason": missing_reason, "class_if_unposted": c1, "class_if_fixed": c0,
                     "extra_provision": r.balance * (p1 - p0) if missing_reason == "Paid but not posted to the loan" else 0,
                     "provision_at_risk": r.balance * (p1 - p0)})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ app
def main():
    from pathlib import Path
    import streamlit as st
    ver = tuple(int(x) for x in st.__version__.split(".")[:2])
    full = {"width": "stretch"} if ver >= (1, 50) else {"use_container_width": True}

    st.set_page_config(page_title="SACCO reconciliation | Tokim", layout="wide")
    st.sidebar.markdown("### Tokim · SACCO reconciliation")
    st.sidebar.info("Demo with invented data for a fictional SACCO. On your own data, Tokim runs this on our machine, "
                    "so member data never goes online.")
    seed = st.sidebar.number_input("Sample (seed)", 1, 999, 1)
    mem, loans, demand, sched, credits, pays, planted = generate_data(int(seed))
    by_emp, co_exc, unknown = checkoff(mem, demand, sched, credits)
    al = allocate(mem, loans, pays)
    fa = false_arrears(loans, al, co_exc, mem, sched, credits)

    def m(v):
        return f"KSh {v/1e6:,.2f}m" if abs(v) >= 1e6 else f"KSh {v/1e3:,.0f}k"

    st.title("SACCO payments and check-off reconciliation")
    st.caption(f"Kerio Highlands SACCO (fictional) · November {MONTH.year} · {len(mem)} members, {len(loans)} loans · prepared by Tokim Analytics")
    short = by_emp.shortfall_vs_demand.clip(lower=0).sum()
    unalloc = al[al.member_no.isna()]
    review = al[~al.flag.str.startswith("Allocated")]
    gap = fa[fa.reason == "Paid but not posted to the loan"]
    import inspect
    mk = {"delta_color": "off"}
    if "delta_arrow" in inspect.signature(st.metric).parameters:
        mk["delta_arrow"] = "off"
    c = st.columns(4)
    c[0].metric("Check-off shortfall", m(short), f"{int((by_emp.flag != 'OK').sum())} of {len(by_emp)} employers flagged", **mk)
    c[1].metric("Paybill to review", f"{len(review)}", m(review.amount.sum()), **mk)
    c[2].metric("Held in suspense", f"{len(unalloc)}", m(unalloc.amount.sum()), **mk)
    c[3].metric("Loans falsely in arrears", f"{len(gap)}", f"{m(gap.extra_provision.sum())} extra provision", **mk)
    outright = al[al.flag.str.startswith("Allocated")]
    rev_alloc = al[al.member_no.notna() & ~al.flag.str.startswith("Allocated")]
    st.caption(f"Check against the synthetic answer key: {len(outright)} paybill receipts allocated without review, "
               f"{int((outright.member_no != outright.truth_member).sum())} to the wrong member; "
               f"{len(rev_alloc)} suggested for review, {int((rev_alloc.member_no != rev_alloc.truth_member).sum())} of those suggestions wrong.")

    t1, t2, t3, t4 = st.tabs(["Check-off by employer", "Paybill allocation", "Arrears that aren't", "Board summary"])
    with t1:
        st.subheader("What each employer should have remitted, scheduled and paid")
        st.dataframe(by_emp.style.format({c: "{:,.0f}" for c in ["demanded", "on_schedule", "bank_credit", "shortfall_vs_demand", "schedule_vs_bank"]}), **full)
        st.caption(f"Check-off is due by the {DUE_DAY}th of the following month. Demanded = the deduction list the SACCO sent the employer.")
        st.markdown("**Members not deducted or short-deducted**")
        st.dataframe(co_exc[["employer", "member_no", "name", "demanded", "scheduled", "status"]], **full, height=300)
        if len(unknown):
            st.markdown("**On the employer's schedule but not SACCO members**")
            st.dataframe(unknown[["employer", "staff_no", "name", "deposit", "repayment", "status"]], **full)
        st.download_button("Download check-off exceptions", co_exc.to_csv(index=False), "checkoff_exceptions.csv")
    with t2:
        st.subheader("Paybill receipts: member number, loan number, name and phone checked together")
        st.dataframe(al.groupby("flag").amount.agg(["count", "sum"]).reset_index().rename(columns={"count": "receipts", "sum": "KSh"}), **full)
        show = review[["receipt_no", "date", "amount", "account_ref", "payer", "member_no", "posted_to", "basis", "flag"]]
        st.dataframe(show, **full, height=360)
        st.download_button("Download paybill exceptions", show.to_csv(index=False), "paybill_exceptions.csv")
    with t3:
        st.subheader("Loans that will show a missed November instalment")
        st.caption("Some are real arrears. Others are reconciliation gaps: the member paid, but the money never reached the loan. "
                   "Left unfixed, they push loans into a worse SASRA class and raise the provision.")
        st.dataframe(fa.groupby("reason").agg(loans=("loan_no", "count"), balance=("balance", "sum"),
                                              provision_at_risk=("provision_at_risk", "sum")).reset_index()
                     .style.format({"balance": "{:,.0f}", "provision_at_risk": "{:,.0f}"}), **full)
        st.dataframe(fa.sort_values("provision_at_risk", ascending=False)
                     .style.format({"balance": "{:,.0f}", "extra_provision": "{:,.0f}", "provision_at_risk": "{:,.0f}"}), **full, height=360)
    with t4:
        st.subheader("For the board and finance committee")
        worst = by_emp.sort_values("shortfall_vs_demand", ascending=False).iloc[0]
        lines = [f"- **Check-off: {m(short)} of November deductions has not reached the SACCO.** "
                 f"{worst.employer} is the largest gap ({m(worst.shortfall_vs_demand)}, {worst.flag.lower()}).",
                 f"- **{len(co_exc)} members were not deducted or were short-deducted** by their employers; "
                 f"{len(unknown)} person on a schedule is not a member.",
                 f"- **{len(review)} paybill receipts ({m(review.amount.sum())}) need checking**; "
                 f"{len(unalloc)} ({m(unalloc.amount.sum())}) are held in suspense.",
                 f"- **{len(gap)} loans look overdue only because payments were not posted to them.** Fixing this avoids "
                 f"{m(gap.extra_provision.sum())} of unnecessary SASRA provision."]
        emp_gap = fa[fa.reason == "Employer did not remit"]
        if len(emp_gap):
            lines.append(f"- **{len(emp_gap)} loans ({m(emp_gap.balance.sum())}) fall into arrears because an employer did not remit.** "
                         f"The members were deducted; recover the money from the employer before the year-end provision "
                         f"({m(emp_gap.provision_at_risk.sum())} of provision depends on it).")
        st.markdown("\n".join(lines))
        st.markdown("**Next steps:** demand the shortfall and schedules from late employers in writing; post corrected paybill "
                    "receipts after member confirmation; clear suspense older than 30 days; re-run arrears before the year-end provision.")
        st.caption("Indicative analysis by Tokim Analytics. Findings are exceptions to investigate, not conclusions about any member, employer or staff.")
        with st.expander("Answer key: problems planted in this sample"):
            st.dataframe(planted, **full)


if __name__ == "__main__":
    main()
