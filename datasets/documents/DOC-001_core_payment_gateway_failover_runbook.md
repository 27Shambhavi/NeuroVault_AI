# Core Payment Gateway (SYS-001) Failover Runbook

**Document ID:** DOC-001  
**Author:** Rajesh Sharma (EMP-001)  
**Primary System:** Core Payment Gateway (SYS-001)  
**Dependent Systems:** PCI-DSS Token Vault (SYS-003), Enterprise Ledger Core (SYS-006)

## 1. Failover Trigger Conditions
Initiate active-passive regional failover for Core Payment Gateway (SYS-001) when p99 authorization latency exceeds 1,800 ms for 3 consecutive minutes OR ISO-8583 acquirer socket error rate exceeds 2.5%.

## 2. Step-by-Step Failover Procedure
1. Verify HSM Key Ceremony Management status on PCI-DSS Token Vault (SYS-003) before draining primary ingress.
2. Switch DNS weighted routing in Kubernetes Ingress Mesh from ap-south-1a to ap-south-1b (100% standby).
3. Run `reconcile_inflight_auths --window 180s` against Enterprise Ledger Core (SYS-006) to prevent duplicate debits.
4. Confirm zero SEV-1 alerts in Prometheus & Grafana for 10 minutes before declaring stability.

## 3. Escalation & Historical Incidents
During Incident INC-001 (SEV-1 Latency Spike on SYS-001), Rajesh Sharma resolved connection pool exhaustion by raising PgBouncer max_client_conn to 4000 and enabling circuit breakers on ISO-8583 upstream links.
