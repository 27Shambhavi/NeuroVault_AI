# Postmortem: FinPay Real-Time Payout Rail Latency (INC-004)

**Document ID:** DOC-004  
**Author:** Rajesh Sharma (EMP-001)  
**Client:** FinPay India Ltd (CLI-001)  
**Project:** FinPay Real-Time Payout Rail (PRJ-004)  
**System:** Fraud & Chargeback Pipeline (SYS-004)

## 1. Root Cause
A consumer lag spike on Fraud & Chargeback Pipeline (SYS-004) delayed synchronous risk scoring for FinPay India Ltd payouts for 14 minutes.

## 2. Corrective Actions
- Partitioned Apache Kafka settlement topics to 24 partitions for parallel consumer throughput.
- Added fallback cached velocity rules when Fraud Scoring Models latency exceeds 120 ms.
- Priya Nair (EMP-002) added automated Prometheus alerts and acts as backup owner for SYS-004.
