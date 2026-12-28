# Phase 3 · Distribute one approved video to three channels

**Status — planned.** No connected accounts, live uploads or publishing integrations have been tested. Read the [build guide](../BUILD.md), [shared contracts](../CONTRACTS.md) and [Phase 2 handoff](02-studio.md) first.

**Changed on 28 December 2026.** Each topic has two cuts, one for YouTube and one for TikTok, and Instagram waits for a later phase. Give each destination its own file and approval. The details below predate this.

The creator should approve one cut, see what will appear on each account and track each result independently. A TikTok failure must leave successful YouTube and Instagram posts alone.

## What to build

Own the proposed `distribution/` package and its tests. Keep script generation, rendering and approval creation in Phase 2. Hand published identifiers to [Phase 4](04-optimisation.md).

| Component | Responsibility |
|---|---|
| `distribution/preflight.py` | Validate the exact release package, check account capabilities and explain holds. |
| `distribution/deliveries.py` | Persist state transitions, prevent duplicate attempts and reconcile remote results. |
| `distribution/providers/` | Supply an offline fake, a Buffer adapter and a manual export route. Add a private YouTube upload route only if needed. |
| `distribution/worker.py` | Process due deliveries and poll pending outcomes with a bounded retry budget. |
| Studio release panel | Show account, proposed time, status, reason and next action for each destination. Coordinate UI changes with the studio owner. |

These filenames are suggestions. Preserve the shared field names even if the folder layout changes.

## Inputs and approval checks

Accept an immutable release manifest from the studio keyed by `episode_id` and `revision`. The final approval must cover the digest of the entire manifest, including the selected destinations and their post metadata.

- `episode_id`, `revision`, `render_id` and `render_sha256`. Pass `final_approval_id` alongside the manifest so the approval can reference the completed digest.
- A private reference to the 65–90 second vertical MP4, its measured duration and the source-use decisions for the cut.
- For each selected destination, the intended account, title or caption, cover choice, visibility, required credits and disclosures, and release time in UTC. Display the local time to the creator.

Resolve the approval from the trusted store. Verify it binds the exact file, revision, metadata and selected accounts. Check the actual file digest, permissions for each destination, expiry at release time and any provider storage restrictions.

Repeat these checks before queueing and before any app-controlled send. Hold a changed package for fresh approval. An unavailable account, unresolved claim or missing permission blocks the affected route. Never substitute another account.

## Build in this order

1. **Start offline.** Validate a fixture from Phase 2 and produce three local previews. Default to simulation with no external writes, even if credentials are present.
2. **Persist deliveries.** Use the shared record below. Show the three records in the studio and test partial success using the fake provider.
3. **Check real capabilities.** With authorized account access, map one account to each destination. Inspect supported publishing modes and remaining queue space. Store provider credentials server-side and redact tokens and signed URLs from logs.
4. **Test unpublished drafts.** Only with authorization for the external test, upload the approved MP4 and request explicit drafts. Read each draft back and check the account, content, visibility and unscheduled state. Fall back to a local preview if safe drafting cannot be verified.
5. **Enable release separately.** Require a creator-approved release for the exact version and destinations before scheduling or publishing. Keep live delivery disabled during ordinary tests.
6. **Reconcile.** Record the platform post ID, permalink and actual publication time after confirming publication. Surface any outstanding manual work and pass verified results to analytics.

## Provider choices to verify before connecting accounts

**Buffer Free is the proposed first adapter.** [Plan limits](https://buffer.com/pricing) include three channels and ten queued posts per channel at a time. Recheck [API limits](https://developers.buffer.com/guides/api-limits.html) and available slots before scheduling. Keep excess approved work in the local queue. Do not upgrade a plan automatically.

Use [Buffer media uploads](https://developers.buffer.com/guides/hosting-media.html) to send one approved file, wait for processing and reuse its asset ID for all eligible destinations. Keep original source files private. Buffer says it retains media attached to sent and failed posts for two years. Check that this fits the intended use.

For a draft, use the current [Buffer API](https://developers.buffer.com/reference.html) with `saveToDraft: true` and confirm the returned status. A [notification](https://developers.buffer.com/guides/posts-and-scheduling.html) asks the creator to finish a post manually. A scheduled automatic post can go live without another app action.

| Destination | First route and fallback |
|---|---|
| `youtube` | Use the Shorts route. If a clip needs a claim check, explicitly select [private upload](https://developers.google.com/youtube/v3/docs/videos/insert) and review in Studio. An [active claim](https://support.google.com/youtube/answer/15424877?hl=en) blocks Shorts longer than one minute worldwide. If cleared, release that same upload and skip Buffer for this destination. |
| `instagram` | Verify the intended [professional account and publishing permission](https://developers.facebook.com/documentation/instagram-platform/content-publishing). Select Reel as the format. For personal profiles, use a reminder or manual export. |
| `tiktok` | Test Buffer automatic publishing with the chosen account and disclosures. Otherwise use a reminder or manual export. [Direct Post rules](https://developers.tiktok.com/docs/en/content-sharing-guidelines) exclude a private uploader for the creator’s own accounts. A [native draft](https://developers.tiktok.com/docs/en/content-posting-api-get-started-upload-content) needs app approval and the creator finishes in TikTok. |

For manual delivery, supply the approved file, account, caption, credits and disclosure choices. Record completion only after confirmation of the live post. Never run two publishing routes for the same destination.

## Recovery and duplicate prevention

Assign one stable `delivery_id` to each combination of `episode_id`, `revision` and `destination`. Retain the render and approval identifiers, account, route, requested time, attempt history, last safe error, `provider_post_id` and `platform_post_id`. A scheduler ID alone cannot prove publication.

| State | Meaning and next action |
|---|---|
| `draft` | A local preview or verified unpublished provider draft. Keep on hold until the checks pass. |
| `queued` | Approved and waiting locally or scheduled remotely. Record which system is responsible. Poll remote schedules without submitting again. |
| `sending` | One worker has claimed the attempt. Save the attempt ID before calling the provider outside the database transaction. |
| `uncertain` | A timeout or crash left the result unknown. Reconcile by provider ID or request history. Hold for human review if there is no unique match. |
| `manual_required` | The creator must complete or verify the post. Exclude it from automatic retry. |
| `failed` | Confirmed failure. Retry only a recoverable error on this destination after rechecking approval. Respect provider backoff. |
| `published` | Confirmed public release. Save the platform post ID, URL and time. Stop sending. |
| `cancelled` | The local queue entry was withdrawn or the remote cancellation was confirmed. Stop sending. |

Claim work atomically. A repeated approval, duplicated scheduler event or worker restart must find the existing record. Treat an expired `sending` attempt as uncertain until reconciled. Emit [production events and costs](../CONTRACTS.md#proposed-interface--production-events-and-costs) for each attempt and confirmed outcome.

When a revision changes, stop local release and verify cancellation of any older remote schedule before queueing its replacement. Flag an already published post for the creator. Do not automatically delete or repost it.

## Acceptance checks

Add tests in `tests/test_distribution*.py` using synthetic files and a fake transport. Keep live credentials out of the fixtures. Run the existing suite from the repository root with `.venv/bin/python -m unittest discover -v`.

| Scenario | Required observation |
|---|---|
| Missing approval, stale revision, changed caption or mismatched file | The affected send never reaches the provider. |
| Two workers, repeated approval or duplicate trigger | At most one remote post exists for the same approved destination. |
| Provider accepts a request but the reply is lost | Reconciliation finds the original or asks for review. No blind resend occurs. |
| Two posts succeed and one fails | Recovery touches only the failed destination. |
| Queue full, personal Instagram or unavailable TikTok automation | The UI shows an actionable hold or manual route. No silent upgrade occurs. |
| A YouTube claim appears on a 75-second private upload | The upload stays private and Buffer cannot send a duplicate. |
| An older scheduled cut is revised | The replacement waits for confirmed cancellation and new approval. |

Record which routes passed offline tests, which returned verified drafts and which remain untested. For an authorized live release, give Phase 4 the episode, revision, destination, account, platform post ID, permalink and actual time. Keep unavailable results explicit.
