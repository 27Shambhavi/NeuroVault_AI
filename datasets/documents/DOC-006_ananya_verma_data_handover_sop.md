# Data Pipeline Handover Notes (Customer Analytics Warehouse)

**Document ID:** DOC-006  
**Author:** Ananya Verma (EMP-150, Departed)  
**Project:** PRJ-020  
**System:** Customer Analytics Warehouse (SYS-010)

## Summary of Pipeline Jobs
Daily dbt transformations ingest settlement snapshots from Enterprise Ledger Core (SYS-006) into Customer Analytics Warehouse (SYS-010) at 02:00 IST.
Note: Apache Airflow DAG `settlement_mart_v2` requires manual backfill if upstream Kafka offsets reset. Contact Data & AI Engineering active leads for operational sign-off.
