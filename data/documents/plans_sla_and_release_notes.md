# Product Plans, Pricing, SLA, and Security Compliance Overview

Document ID: PROD-SLA-2026-04
Owner: Solutions Advisory & Compliance

## 1. Subscription Tiers
- **Starter**: Up to 10 seats, 60 req/min API limit, email support (next-business-day response), 30-day audit log retention.
- **Growth**: Up to 100 seats, 300 req/min API limit, webhooks, priority support (4-hour business SLA), 1-year audit log retention.
- **Enterprise**: Unlimited seats, 1,200+ req/min API limit, SAML 2.0 / OIDC SSO, dedicated CSM, custom data residency, 7-year audit log retention, 99.95% uptime SLA.

## 2. Uptime SLA Commitments
Enterprise customers receive a financially backed 99.95% monthly uptime SLA covering the core web dashboard and REST API. Planned maintenance windows occur Sundays between 02:00 and 04:00 UTC with 7 days advance notice. SLA service credit claims must be submitted within 30 days of the incident month.

## 3. Security Certifications and Data Residency
CloudNova maintains SOC 2 Type II certification (renewed annually) and GDPR compliance with Standard Contractual Clauses (SCCs). Data residency is available in US-East and EU-Central regions for Enterprise workspaces. Penetration testing reports and the latest SOC 2 Type II package can be requested through our Compliance Officer after executing an NDA.

## 4. Known Release Notes and Workarounds
- Release 4.12.1 resolved an intermittent Safari 18 blank-screen glitch during bulk CSV preview. Users on older cached builds should perform a hard refresh (Cmd+Shift+R / Ctrl+F5).
- For persistent HTTP 500 errors on `/api/v2/analytics/query`, include the `X-Request-Id` response header when reporting a bug so Product Reliability can locate the server trace.
