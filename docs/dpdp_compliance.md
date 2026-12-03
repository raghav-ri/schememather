# DPDP Act 2023 Compliance Notes

1. **Explicit Consent**: Registration and profile creation record `consent_at` timestamps; unconsented registration is rejected (`422`).
2. **Data Minimisation & Encryption at Rest**: Only attributes required for scheme eligibility and matching are collected; `encrypted_sensitive_notes` are encrypted using Fernet (`FIELD_ENCRYPTION_KEY`).
3. **PII-Free Logging**: [logging.py](file:///C:/Users/RAMAN/.gemini/antigravity/scratch/schemematch/backend/app/core/logging.py) masks email addresses and Indian phone numbers across log records; `audit_log` stores entity IDs and action metadata without PII.
4. **Right to Access & Erasure**: `GET /api/v1/me/export` returns a full JSON bundle of user data; `DELETE /api/v1/me` performs cascade deletion across profiles, refresh tokens, saved schemes, recommendations, feedback, and notifications.
