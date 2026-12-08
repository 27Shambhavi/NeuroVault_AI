# QuickCart 3DS2 Frictionless Checkout Runbook (PRJ-006)

**Document ID:** DOC-010  
**Client:** QuickCart Retail (CLI-003)  
**Project:** QuickCart 3DS2 Frictionless Checkout (PRJ-006)

## Frictionless Challenge Tuning
If 3DS2 Authentication challenge rate exceeds 18% for QuickCart Retail, inspect issuer ACS timeout metrics in OpenTelemetry and temporarily bypass soft-decline retries for orders under INR 2,000.
