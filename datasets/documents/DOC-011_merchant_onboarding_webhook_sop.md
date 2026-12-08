# Merchant Onboarding Portal (SYS-005) Webhook SOP

**Document ID:** DOC-011  
**System:** Merchant Onboarding Portal (SYS-005)

## Webhook Retry Policy
Merchant Onboarding Portal (SYS-005) validates KYC documents via KYC Verification Hub and emits signed OAuth2 webhook events. Failed callbacks retry with exponential backoff over 6 hours.
