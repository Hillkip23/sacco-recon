# SACCO payments and check-off reconciliation (Tokim Analytics demo)

Synthetic-data demo for a fictional SACCO (Kerio Highlands SACCO). Every member, employer and
figure is invented. Problems are planted on purpose; the Board summary tab shows the answer key.

What it checks for one month:
- **Check-off:** the deduction list the SACCO sent each employer, against the employer's schedule,
  against the bank credit. Flags members not deducted, short deductions, people on a schedule who are
  not members, and employers who paid late, short or not at all.
- **Paybill:** member and loan numbers checked together with the payer's name and phone. Mistyped
  numbers are corrected (marked "verify"); payments no rule can place are held in suspense.
- **Arrears that aren't:** loans that will show a missed instalment only because money was not posted
  to them, and the SASRA provision that adds; and loans in arrears because an employer did not remit.

## Run (VS Code terminal)
    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    streamlit run sacco_recon.py

There is no upload box: this is a demo. Real SACCO data is run only on Tokim's own machine, never on a
hosted app.

© 2026 Tokim Ltd. Copying, modification, redistribution or resale of this code is prohibited.
