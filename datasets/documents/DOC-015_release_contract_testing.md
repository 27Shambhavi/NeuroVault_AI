# Release Pipeline & Contract Testing (Pact) Guide

**Document ID:** DOC-015  
**Department:** QA & Release Automation (DEPT-008)

## CI/CD Gate
All FastAPI microservices must pass Pact contract verification and k6 smoke load tests before Helm Charts promote images to Production.
