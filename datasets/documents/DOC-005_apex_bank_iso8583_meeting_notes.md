# Meeting Notes: Apex Merchant Bank ISO-8583 Acquirer Bridge

**Document ID:** DOC-005  
**Author:** Priya Nair (EMP-002)  
**Client:** Apex Merchant Bank (CLI-002)  
**Project:** Apex Bank ISO-8583 Acquirer Bridge (PRJ-005)

## Key Decisions & Action Items
- Apex Merchant Bank requires ISO-8583 bitmap field 48 custom TLV encoding for EMV fallback transactions.
- Core Payment Gateway (SYS-001) handles bitmap translation; Vikram Patel (EMP-003) and Priya Nair (EMP-002) are shadowing Rajesh Sharma on acquirer certification testing.
- Next milestone: load test 3,500 TPS with k6 before production cutover.
