# Release controls

Phase 3 prepares finished exports for publishing without uploading anything. Every check here runs again when an approval is read, and Phase 5 must run it once more right before an upload.

## Brands and routing

A brand has a name, an optional watermark (for example `@handle`) and a caption colour. Choosing a brand in the editor copies those values into the timeline, so later brand edits never change a saved version. The renderer draws the watermark in the top-right corner and uses the caption colour for captions.

Accounts are destinations: a platform, a handle and optionally the brand they post for. They hold no passwords or tokens. When approving a render, accounts routed to the render's brand are listed first.

## Rights and claims

Open a file in the media library to record its rights: the basis (owned, licensed, written permission or public domain), the holder, optional allowed platforms and an optional expiry. An empty platform list means every platform. The API also accepts a list of allowed account IDs for music licensed to specific channels. Permitted Commons and catalog downloads fall back to their source licence. Uploads with no recorded rights cannot be approved.

Record claims against a file, such as a Content ID match or a takedown notice. Open and upheld claims block every approval that uses the file; release a claim to clear it.

## Approvals

**Approve** on a finished render opens a form. Choose one account, enter the title and description, optionally pick a schedule time, and confirm that you reviewed the export and hold the rights. The approval stores the export's SHA-256 hash, the account and the text. It is refused when:

- any clip or the soundtrack lacks rights, has expired rights, isn't licensed for that platform or account, or has an open or upheld claim;
- a source download's catalog or licence is no longer permitted;
- the project has a newer version than the render;
- the same export is already approved for that account (a unique database index enforces this).

Approvals cannot be edited. Revoke and approve again to change the text, time or account.

## Calendar

**Approvals** lists sign-offs grouped by scheduled day. Each shows Ready, Needs attention (with the reasons, rechecked now) or Revoked. Scheduling records intent only; nothing is posted at that time.
