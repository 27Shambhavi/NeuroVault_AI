# Automated Merchant Payout Reconciliation (PROC-005)

**Document ID:** DOC-013  
**Process:** PROC-005  
**Backup Owner:** Priya Nair (EMP-002)

## Procedure
Runs nightly at 23:30 IST against Enterprise Ledger Core (SYS-006) and UPI Settlement Engine (SYS-002). Discrepancies over 0.01% pause batch release and alert the on-call payment architect.
