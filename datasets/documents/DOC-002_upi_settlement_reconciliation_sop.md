# UPI Settlement Engine (SYS-002) Reconciliation SOP

**Document ID:** DOC-002  
**Author:** Rajesh Sharma (EMP-001)  
**Project:** UPI 2.0 Instant Settlement Migration (PRJ-001)  
**System:** UPI Settlement Engine (SYS-002)

## 1. Daily T+0 Settlement Cycle
The UPI Settlement Engine (SYS-002) processes NPCI clearing files every 2 hours. All batch checksums must match Enterprise Ledger Core (SYS-006) before releasing merchant payouts.

## 2. Mismatch Triage Procedure
1. Pull the NPCI UPI Switch Reconciliation diff report from Kafka Event Backbone topic `upi.recon.dlq`.
2. Verify idempotency keys (ADR-002) to separate delayed callbacks from genuine double-postings.
3. Replay unresolved items via the Settlement Batch Processing worker; escalate unrecovered NPCI cycles above INR 500,000 to Payments & Core Banking lead.
