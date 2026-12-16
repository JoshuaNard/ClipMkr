# Platform integrations

Exports are still local MP4 downloads. Accounts are destination records without credentials, and nothing is uploaded or scheduled on a platform. Review source rights and soundtrack rights before any manual distribution. Importing a file conveys no permission to publish it.

Phase 3 stores attribution, per-platform and per-account rights, claims, destinations and a human approval bound to the exact export hash, metadata and account ([Release controls](RELEASE.md)). Rights changes, claims and newer project versions invalidate an approval. Unknown, expired or restricted rights block approval. Phase 5 must re-run the same checks immediately before each upload. Phase 4 can introduce authorized stream sources. Media and chat content must stay separate from permission decisions.

Phase 5 will start with YouTube, using official OAuth and encrypted tokens. Other platforms require their own eligibility review. Keep manual export for unsupported cases. Before enabling uploads, test that unapproved and changed content is rejected, and that concurrent or retried jobs cannot duplicate a post. Use account-specific idempotency keys, remote status reconciliation and bounded retries for transient failures only. Use mocked platform responses and no live credentials in tests.
