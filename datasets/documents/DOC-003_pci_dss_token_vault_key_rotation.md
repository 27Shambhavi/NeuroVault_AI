# PCI-DSS Token Vault (SYS-003) Key Rotation Guide

**Document ID:** DOC-003  
**Author:** Rajesh Sharma (EMP-001)  
**System:** PCI-DSS Token Vault (SYS-003)

## 1. Quarterly Key Rotation Overview
Card tokenization keys inside PCI-DSS Token Vault (SYS-003) rotate every 90 days using dual-custodian HSM Key Ceremony Management and HashiCorp Vault envelope encryption.

## 2. Rotation Safeguards
- Never retire the previous Key Encryption Key (KEK) until 72 hours of chargeback replay verification completes.
- Decision ADR-003 mandated dual-read token decryption during rotation windows to guarantee zero downtime for QuickCart Retail (CLI-003) and FinPay India Ltd (CLI-001).
