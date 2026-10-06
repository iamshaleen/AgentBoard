// @ts-check
// Console feature switches. EMAIL: email verification and reset-by-email (UI_SPEC 10.10, 10.12). Off for the
// MVP: the code stays, nothing email-related is rendered or requested. To turn it on, set `email` to true here
// AND run the server with EMAIL_FEATURES_ENABLED=true (docs/UI.md). Tests flip it on explicitly.
export const FEATURES = { email: false };
