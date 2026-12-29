# Account Access, MFA, and Enterprise SSO Guide

Document ID: DOC-IAM-2026-02
Owner: Identity & Access Engineering

## 1. Password Reset Procedure
Users can reset forgotten passwords from the sign-in screen by clicking "Forgot Password" and entering their registered corporate email. Reset links expire after 30 minutes and are single-use. If the email does not arrive within 5 minutes, check spam/quarantine folders and confirm your email gateway allowlists `no-reply@cloudnova.example`.

## 2. Multi-Factor Authentication (MFA / 2FA) Troubleshooting
CloudNova supports TOTP authenticator apps (Google Authenticator, Authy, 1Password) and hardware FIDO2 security keys.
Common causes of invalid 6-digit codes:
- Device clock drift greater than 30 seconds. Enable automatic network time synchronization on your phone.
- Scanning an outdated QR code after re-enrolling MFA.
If a user loses their MFA device, they can sign in using one of their 10 single-use recovery codes. If recovery codes are also lost, an Organization Admin must perform identity verification and trigger an MFA reset from Admin Console > Security > Users.

## 3. Account Lockout Policy
After 5 consecutive failed sign-in attempts within 15 minutes, accounts are temporarily locked for 15 minutes to prevent brute-force attacks. Organization Admins can clear lockouts early in the Security Dashboard after verifying user identity.

## 4. SAML 2.0 and OIDC Single Sign-On (SSO)
Enterprise plans support SAML 2.0 (Okta, Microsoft Entra ID, Google Workspace, Ping Identity) and OIDC.
Required SAML attributes:
- NameID formatted as emailAddress
- `email` attribute matching the provisioned user email
- `first_name` and `last_name` (optional)
If SSO returns error `INVALID_ACS_URL`, confirm the Identity Provider ACS URL exactly matches `https://app.cloudnova.example/auth/saml/acs`.
If SSO returns `CERT_EXPIRED`, upload the rotated X.509 signing certificate in Admin Console > Authentication > SAML.
