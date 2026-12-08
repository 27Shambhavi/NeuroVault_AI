# Fraud & Chargeback Pipeline (SYS-004) Escalation Playbook

**Document ID:** DOC-007  
**System:** Fraud & Chargeback Pipeline (SYS-004)  
**Backup Owner:** Priya Nair (EMP-002)

## Chargeback Dispute Workflow
When card network chargeback alerts arrive via webhook, SYS-004 enriches the transaction with 3DS2 Authentication logs from Core Payment Gateway (SYS-001) and stores evidence in Dispute Evidence Store.
If webhook delivery fails 5 times, run the manual replay CLI `dispute-replay --since 24h`.
