# Data shared between phases

[Build guide](BUILD.md) · [Media](phases/01-media.md) · [Studio](phases/02-studio.md) · [Distribution](phases/03-distribution.md) · [Optimisation](phases/04-optimisation.md)

**Scout, the local editor through editorial approval, and the publisher are implemented.** Production renders from the studio, analytics and production events remain proposed. Use the same field names in test fixtures and adapters. If an interface changes, update both consumers, their examples and this document together.

## Existing interface · Scout to studio

[The pilot](../examples/pilot.json) is a valid input. [The engine](../scout/engine.py) validates it and [the CLI](../scout/__main__.py) writes a new snapshot. Use `report.json` programmatically. The HTML report is a viewer.

| Location | Meaning |
| --- | --- |
| Report root | `generated_at`, `offline`, `destinations`, `downloaded_bytes`, ranked `topics[]` |
| Topic | `id`, `title`, `work`, `status`, `reason`, counts `covered` and `required`, `needs[]`, `errors[]` |
| Need | `label`, `kind` (scene or context), booleans `required` and `covered`, `sources[]`, `errors[]` |
| Source | `provider`, `title`, `page_url`, `media_url`, `rights`, `license`, `license_url`, `credit`, `note`, `retrieved_at`, `cost_usd`, `status`, `eligible`, `issue`, `start`, `end`, `duration` |
| Imported source | Also carries `original_path`, `local_path`, `size_bytes`, `sha256` and `imported_at`. Both paths are relative to the report directory. |
| Receipt | `receipts/<media URL digest>.json` contains the source URL, original and preview paths, rights evidence and separate `sha256` and `preview_sha256` checksums. See [storage](../scout/storage.py). |

Import an episode from a `ready` topic. Require an eligible `imported` source for each mandatory shot. Check both files against the receipt. Keep paths inside the selected library. Copy the evidence and retain stable access to selected files before another run replaces the report. Show reference, request and review results separately. An unknown price is `null`.

**Unit boundary.** Scout times are seconds relative to the source. Convert them to integer milliseconds once on import, rounding to the nearest millisecond. A missing start means zero and a missing end means the source duration. Source trim boundaries and final video timings are different fields.

## Cloud source lookup

[On-demand footage](phases/01-media.md#on-demand-footage) uses private records under `.studio/b2/`. Each `verified/*.json` identifies a title and code, display label, original file and optional subtitle, size, hashes, ordered part checksums, bucket, object name and immutable version. The pilot records retain their earlier verification evidence. New transfers also record the original filesystem identity and full `readback_sha256`. Keep the plan, version markers and verified receipts for recovery.

The picker merges the catalogue into its existing private lists. Only names and codes reach the creative briefs. A managed media list resolves by title, code and source path. An ambiguous, changed or unverified source blocks the edit. A restored file is checked before use and never substitutes for a different edition. The archive is separate from shot coverage and usage decisions. A third-party excerpt still needs its own identity, timing and permission.

`move.json` pins a single inventory. `move-status.json` reports the plan digest, worker PID, item number, phase, counts, bytes and any holds. The mover acquires the transfer lock and rechecks version, local identity and usage before removal. The temporary cache belongs to the source resolver. Scheduled cleanup continues to handle only render caches.

The [B2 pilot](phases/01-media.md#backblaze-pilot) keeps a private transfer record for each verified file. It ties the source path, byte length, SHA-256 and ordered part checksums to the bucket, object name and file version ID. The copy-only extension keeps separate receipts under the same private directory. Resume only a matching unfinished version with verified part hashes. A completed copy never authorises local deletion. This is separate from shot coverage, usage decisions and the picker lookup.

## Studio records

Use UTC timestamps with a zone, such as `2026-12-27T15:00:00Z`. Use stable opaque IDs and increasing integer revisions. New drafts use `youtube` and `tiktok`. Existing revisions and receipts can retain `instagram`. Map them from Scout’s display labels. Keep account credentials outside every record and fixture.

| Record | Required contents |
| --- | --- |
| Episode | `episode_id`, `topic_id`, `revision`, `title`, `work`, `state`, ordered `scenes[]` and a snapshot of the chosen Scout topic |
| Scene | Stable `scene_id`, `narration`, `claims[]`, `visual`, `source_in_ms`, `source_out_ms`, `usage_decision_id` for third-party material |
| Claim | `text`, `kind` (theory, interpretation, observation or fact), `sources[]` with optional inspiration for creative lines, and `review_status` |
| Visual | `kind` (source or original), `asset_id`, `sha256`, `private_ref` and the source receipt or original graphic specification. Trim fields may be null for graphics. |
| Usage decision | `usage_decision_id`, asset digest, documented basis, supporting evidence, intended purpose, allowed destinations, any expiry, credits, edit or storage constraints and reviewer. Hold unresolved uses. |
| Render | `render_id`, `render_sha256`, `episode_id`, `revision`, `private_ref`, measured `duration_ms`, and `scenes[]` with `scene_id`, `start_ms`, `end_ms` relative to the export |
| Approval | `approval_id`, `stage` (editorial or final), `episode_id`, `revision`, `subject_sha256`, authenticated `reviewer_id`, `approved_at`, optional `revoked_at` |

Use half-open playback intervals. A cut at 12,000 ms belongs to the next scene. No scene may extend beyond the measured export. Retain the original timing map for every published version.

**Editorial approval** covers the ordered narration, evidence, visual selections, trims and usage decisions. **Final approval** covers the exact release manifest below. The approval record lives separately from the data it approves. Never trust a client-supplied approval flag.

### Local implementation

[Store](../studio/store.py) saves append-only JSON revisions in SQLite. Each episode has a `topic` snapshot and mapped `destinations`. A scene uses `need_index` to identify the shot in that snapshot. Its `alternatives` include the selected visual. Both `private_ref` and `preview_ref` point inside the private studio directory. Each visual includes the original `source` and `receipt`. An uncovered optional need remains in the topic snapshot.

The [local episode cutter](phases/02-studio.md#local-episode-cuts) creates separate episodes for each platform. It uses private footage receipts with `origin=episode`, `episode_sha256`, `in_ms` on the original timeline, `lift` for how far a dark shot was brightened (1 for none), and the selected clip’s `duration_ms`. Each stored trim starts at zero relative to the selected clip. These receipts have `confirmed=false`, no reviewer and no authorized destinations. They never fill a missing shortlist shot. The episode’s own pending usage decisions still require creator review. An on-disk path or fingerprint identifies the source and cannot establish license terms.

An `origin=episode` receipt can also carry `sound_sha256` and `gain_db` for up to 25 seconds of the show’s own audio. The cutter allows more than six only for dialogue. The visual then has a `sound_ref` to a private 24 kHz mono PCM file covering the same clip. The sound plays only while the scene’s `narration` is empty, and such a scene has no `claims`. No other receipt may supply sound.

A [spotter](phases/02-studio.md#spotter) run is a private folder in `.studio/spotter-runs/` with `run.json` (`idea`, `work`, `episode`, `media`, `episode_sha256`, `study`, `near[]`, `sound` of `dialogue` or `narration`, or null in older runs, `source` for the name of the film, `asked_for_more` once a small first choice or too little dialogue was turned down, and `status` of `find`, `describe`, `check` or `done`), `script.json` when the film's own subtitles replaced the transcript, one folder per step holding `prompt.md`, its images and `answer.md`, and at the end `report.md` and `shots.json`. An answer Codex had to give again is kept as `answer-1.md`, with the next brief in `prompt-2.md`. That list has `work` and `shots[]`, ordered by time. Each shot has `id`, `episode`, `start` in seconds, `available_ms` and `description`, plus `pan` when a crop holds everything the description names, with `square: true` when that crop is a square, and `original_ms` with `gain_db` when the show's own sound carries the moment. `start` to `start + available_ms` never crosses a measured cut. An exchange is an entry in the same list with `says`, every word spoken, and `parts[]`, one per camera shot. It has `original_ms`, `gain_db` and a numbered `description`. Each part has `start`, `original_ms`, `description`, `words`, `captions[]` on its own clock, `pan` and `square` on the same terms, and `position` of `top` when subtitles at the bottom would cover a mouth. Parts follow on without a gap, so one take of sound covers them all. The list also has `source` when the media list names the film. The prompts leave out paths, episode codes and clock times. An episode's measurements stay in `.studio/episodes/<sha256>-v<version>/index.json`, with `cuts[]`, `lines[]` and `hits[]` in milliseconds on the cutter's clock.

A [Crafter](phases/02-studio.md#crafter) run is a private folder with `run.json` (`mode` of `tv`, `animation` or `pitch`, `prompt_sha256`, `status` of `waiting`, `failed`, `draft` or `rendered`, `duration_ms` after a TV render, and `kind` and `sound` when they were given), `prompt.md`, `input.json`, `answer.md` and a checked `script.json`. Earlier goes through Codex stay as `answer-1.md` and `prompt-2.md`, and so on. `material.json` keeps the shot list or sources as they were when the brief was written, including the episode positions the brief leaves out. A run that answers a review names the earlier run in `revises`, keeps its `kind` and `sound`, and may carry a corrected shot list. With several shot lists, each id gains the number of its list, such as `2-door-slams`, and each entry a `source`.

A private media list is `.studio/library/<title>.json` with `title`, `files` from an episode code to an absolute path, and optional `subtitles` and `names` with the same codes. Films in a collection are `S00E01` onwards, in year order. `series.locate` accepts a list, a show folder or several of them.

A prefilled scene uses `kind=theory`, `review_status=creative` and an empty `sources` array. Theories and interpretations accept optional inspiration. Observations and facts require a checked HTTPS source and note for `verified` status. Accepting a generated alternative creates a theory and clears old citations. An untouched blank first revision can be filled once via `prefill`. Existing edits and approvals are preserved.

A pending `usage` record carries proposed terms with no decision ID. The view returns `pending_rights` separately from blocking `problems`. The `approve_with_rights` action requires the exact ordered list of pending scene IDs in `confirmed_scenes`. It records the creator’s decisions, new revision and approval in one transaction after rechecking coverage and media. Ordinary `approve` still requires existing decisions. Only uses covering all episode destinations without expiry are supported. The reviewer is the local account running the server, with access controlled by its private link.

Episode views include the server-supplied `draft_voice` display name, currently Kokoro Heart. This is preview metadata outside the stored revision and approval subject. Changing the draft voice does not change the script, rights or approvals.

An episode may carry `tone` (`storyteller`, `playful` or `genz`). A missing value means `storyteller`. It sets the reading pace, so it is part of the editorial subject when present. The view also returns `tones`, a map of keys to display names. The `tone` action takes `fields` of `{"tone": key}` and no `scene_id`.

Authenticated `POST /api/narrated` accepts `episode_id` and `revision`. It verifies media and returns a private review MP4 for the current saved lines, including before editorial approval. The cache key includes the worker version, model and voice file hashes, voice ID, the tone’s speed, language, pause length, episode ID, ordered preview hashes, trims and text. This keeps existing Samantha previews separate. A failed build leaves earlier files intact. A stale revision returns HTTP 409. Preview files under `reviews/` carry no release authority or production render ID.

A scene may carry `vertical` settings with `framing` (`fit`, `square` or `fill`), `pan_x` and `pan_y`, `position` (`top` or `bottom`), `captions`, `marks[]`, `diagram` and `label`, which is null or up to 24 characters shown at the top while the subtitles are at the bottom. Pan and mark positions are integers from 0 to 1000 across the canvas or crop range. `captions=null` means automatic. Otherwise it is an ordered list of `start_ms`, `end_ms` and `text`. Each mark has `kind` (`ring` or `arrow`), `start_ms`, `end_ms`, `x`, `y`, `to_x` and `to_y`. All cue times are relative to the scene. Captions fit within the scene’s `duration_ms` and marks within `shot_ms`. The `compose` action replaces one scene’s settings. They are part of the editorial subject when present, so older approvals are unaffected.

`diagram` is null or an object with `kind` (`map` or `timeline`), `title`, `span_ms`, `start_ms`, `end_ms` and `items[]`. `span_ms` is the scene length the times were set against and must equal the current `duration_ms` when saving. Every item has `label`, `accent` and `at_ms`. A map item adds `shape` (`person`, `object` or `place`), `done_ms`, `x`, `y`, `to_x` and `to_y`, with positions from 0 to 1000 across the plan. Settings saved without `diagram` read as null. [The module](../studio/diagram.py) holds the limits.

Authenticated `POST /api/vertical` accepts `episode_id`, `revision` and `file`. `timeline` returns `duration_ms`, `srt` and `scenes[]` with `scene_id`, `start_ms`, `end_ms`, `duration_ms`, `shot_ms`, `frames`, `auto_captions`, `captions` and `diagram`, which is already stretched to the current length or null if it no longer fits. `start_ms` and `end_ms` sit on the episode clock. Use `duration_ms` as the limit for cues, since it does not depend on earlier scenes. `video` returns the private 1080 × 1920 MP4. A stale revision returns HTTP 409. Files under `reviews/vertical/` carry no release authority.

Edits supply the expected revision and current approval ID or null. A mismatch returns HTTP 409. The server accepts only editable fields and a verified asset ID for the selected scene. [Editorial validation](../studio/editor.py) rechecks media bytes and computes the subject digest over the ordered decisions and source evidence digests. [The server](../studio/__main__.py) returns `state` as `editorial_approved` only while the saved approval matches the current revision and all checks pass. Other revisions remain `draft`. No approval carries forward in this milestone.

An animated story is a separate JSON file, outside the episode store. It has `title`, `tone`, `sources[]` with HTTPS URLs and `scenes[]`. A scene has `id`, `lines` keyed by `youtube` and `tiktok`, which are the same in a story with one shared cut, `basis`, `stage` and `items[]`. Item times are a phrase from the line or a share from 0 to 1, and positions run from 0 to 1000 across the canvas. [The animator](../studio/animate.py) holds the full list and validates it. Its cuts have no revision, approval or release record when made from the command line.

A story in the studio lives in `library/stories/<story>/`. `sources.json` holds `topic` and `sources[]` with `title`, `url`, `first` and `sentences[]`. If the optional Wikipedia lookup fails and supplied links succeed, `warnings[]` records the omission. Only actual evidence receives numbers. Sentence numbers run on across sources, and added sources go last so earlier numbers hold. `script.json` is the writer's description, with one `line` per scene. Older ones have `youtube` and `tiktok` lines instead. `story.json` is the staged story, with `uses[]` for cited sentence numbers and an optional `note`. The version is a digest of `story.json`. `check.json`, `approval.json` and `cuts.json` each name the version they belong to and count only while it matches.

Authenticated `GET /api/stories` lists stories and `GET /api/stories/<story>` returns one with evidence and points to check. `POST /api/story` takes an `action`. `new` needs `topic` and `links[]`. The rest need `story` and `version`: `line` with `scene_id`, `cut` and `text`, `still` with `scene_id`, `cut` and `share`, `cut` with `cut`, plus `render` and `approve` with nothing more. A stale version returns HTTP 409. The server records who approved. An approval carries no release authority.

### Private shot receipts and completed ratings

The authenticated local studio adds a private view over the original report. It leaves the files in the Scout library unchanged.

- `GET /api` returns `favourites[]` from a completed rating round only. Both groups contribute items rated `make`, excluding ideas already listed. `POST /api/choose` accepts `evaluation_id`, `item_id` and `shot`. It builds a reference-only topic from the saved question and stores the result in SQLite. These topics have `chosen=true` and stay outside the picker ranking. `POST /api/unchoose` returns a selection without an attached clip to the list.
- The studio supplies `shot_key` on each missing required need. It binds the topic ID, work, title, zero-based need index, kind and label. Submit `topic_id`, `need_index` and `shot_key` for each clip action and for unchoose. A stale target fails.
- `POST /api/excerpt` also takes `file` (base64, 40 MB decoded limit), `title`, `page_url`, `basis`, `credit`, `constraints`, `cost_usd` (decimal text, blank for unknown) and `confirmed=true`. [Private receipts](../studio/excerpts.py) bind those terms to the reviewer, timestamp, destinations, no expiry, duration, size, asset ID and original and preview hashes. The studio stores the receipt and checksum in SQLite and the files under private `assets/`. Only the studio receipt can supply a `private` source. A report claiming one is insufficient.
- The shortlist recalculates coverage and the best ready picker choice. A draft snapshots the receipt and starts with pending rights. `POST /api/detach` also requires the current `asset_id`. It removes the shortlist association. Existing drafts retain their own evidence and files.

### Planned render and release behavior

For the [vertical composition pilot](phases/02-studio.md#proposed-pilot--vertical-composition), keep the current Scout report unchanged. Verify creator-supplied excerpts against a separate private receipt and usage evidence. Record framing against the original asset. For any richer original animation store the versioned graphic specification, input digests, layout and timing cues. Include those choices in the editorial subject so a changed crop or graphic requires review. Only a verified matching source can satisfy a mandatory footage need. An original scene contributes no source coverage. Editable framing, maps and timelines work locally as described above. Other graphics remain proposed.

When the creator changes an approved version, create a new revision. Reuse the editorial decision by recording its lineage only if its entire subject is unchanged. For a metadata-only edit, create a new render record with a new `render_id` for the new revision. It can reference the same file digest and timing map. Any changed export, caption, destination, account or scheduled time needs fresh final approval. Reconcile existing schedules before sending a replacement.

## Ideas picker records

**Implemented** in [the ideas picker](../studio/ideas.py). Everything here is private and local.

- `.studio/library.json` holds the footage `folders`. `.studio/library/<title>.json` is a [media list](#local-implementation) for each title found there, rewritten when the files change. A film keeps its code once it has one, because shot lists refer to it.
- A run in `.studio/ideas/<run>/` has `run.json` (`status` of `waiting` or `done`, `at`, `animated`, `handoff` and `places[]` with `title` and `why`), `prompt.md`, `overview.md`, `answer.md`, then `ideas.json` and `report.md`.
- `ideas.json` has `ideas[]`, best first within each place, and `dropped[]` with a reason. An idea has `place`, `library` for the title its place follows, `title`, `work`, `kind`, `sound` (`dialogue`, or null for animation. Older ones may say `narration`), `hook`, `angle`, `why_now`, `footage` (`ready`, `missing` or `none needed`), `sources[]` with `code`, `name`, `quote` and `moment`, and `check[]` for anything to confirm first.
- `kind` and `sound` go with the idea into the [Crafter](#local-implementation) run, so later results can be read by kind of video.
- `.studio/analytics/trends.json` holds the last answer from Wikipedia and from YouTube's lists, each with its time in `at`.
- Files that show YouTube's numbers are deleted after 30 days. The ideas stay.

## Topic picker records

An empty shortlist returns an error with aggregate skip reasons and public feed failures. It writes no new picker record or report. Never treat a prior result as the current run.

**Implemented.** [The picker](../studio/picker.py) writes `picker.json` beside the Scout `report.json` from the same run, plus a copy under `runs/`. The Scout brief and report formats are unchanged.

| Field | Meaning |
| --- | --- |
| Run | `schema_version`, `run_id`, `as_of`, `mode` (`on_device` or `fixture`), `created_at`, `errors[]` and `usage` |
| `report_sha256` | Digest of the matching `report.json`. The studio ignores a picker record if the digest or topic IDs differ. |
| `leading_topic_id`, `ready_topic_id` | The top editorial pick, and the highest-ranked pick with all required footage. The second may be null. |
| `pitches[]` | `topic_id`, `source` (`creator` or `question`), `editorial_rank`, `work`, `title`, `shot`, `hook`, `rationale`, `inspiration_urls[]`, `timely`, `wins` and `compared_with` |
| `skipped[]` | `topic_id`, `title`, `url` and `reason` for every idea left out |

Editorial rank never changes Scout coverage. `GET /api` returns the matching record as `picker`, or null. Only the creator can confirm the intended uses.

[The rating round](../studio/evaluate.py) is `evaluation.json` in the same directory, with `days[]` (`picks` and `random` IDs), `items`, a shuffled `order` and `ratings` of `make`, `maybe` or `skip`. `GET /api/evaluation` and `POST /api/rate` never reveal the groups until every idea is rated. A finished round rejects changes.

## QA report

**Implemented** in [the QA reviewer](../studio/qa.py). `report.json` in a private run folder has `schema_version`, `run_id`, `episode_id`, `revision`, `render_id`, `render_sha256`, `platform`, `status`, `checks`, `findings[]`, `limitations[]`, `first_notice` and `reviewed_at`. The Scout report and the release manifest are unchanged.

| Field | Meaning |
| --- | --- |
| `status` | `pass`, `revise` or `incomplete` |
| `checks` | `file`, `narration`, `subtitles`, `picture` and `story`, each `pass`, `fix` or `missing` |
| `findings[]` | `check`, `severity` (`fix` or `note`), export-relative `start_ms` and `end_ms`, `problem`, `fix`, and `scene_id` or null. A file-wide issue covers the full interval. |

Only a complete pass for the current file can advance to final review, unless the creator [accepts an open picture or story fix](#studio-to-distribution) while approving. Any `fix` means `revise`. A missing check, an unavailable model or a changed file means `incomplete`. Earlier reports stay for comparison. A pass grants neither creator approval.

A cut made with Crafter's private `--under` trial has `music` null, `voice_db` for Heart beside the actors and `under_db` for the show's sound beside Heart, each null if there was nothing to set. `studio.series` and `studio.animate` save a render record beside each cut as `youtube.json` and `tiktok.json`, with `render_id`, `render_sha256`, `episode_id`, `revision`, `title`, `duration_ms` and `scenes[]`. Each scene has `scene_id`, `start_ms`, `end_ms`, `line`, `original`, `shot` and `marks[]`. A TV scene adds `says` for the show's own words, `joined` when it carries on the sound of the scene before, and `label` or null. Both add `music`, the mood of the tune, and `music_db`, its level against the narration on a phone speaker, or null if original sound left it no room. TV cuts made before the afternoon of 29 December 2026 have neither, and earlier animated cuts have only `music_db`. An animated story has a null `episode_id` and `revision`. A record whose digest doesn't match the file is ignored. An animated story with one shared cut has identical files and records under both names, so they share a `render_id` and digest, and a QA report on it has `platform` of `tiktok`. A row in a shot list may carry `shot`, a description of what is visible, which goes into this record.

## Studio to distribution

**Implemented** in [the publisher](../distribution/post.py), one manifest per destination because each has its own file. The studio doesn't create one yet. Approval happens in a terminal, or on the creator's [standing permission](phases/03-distribution.md#standing-permission).

A run in `.studio/publisher/runs/<run>/` holds `run.json` (`cuts` by destination and `prompt_sha256`), `prompt.md`, `answer.md`, an editable `post.json` and `<destination>.approved.json` with `manifest` and `approval`. `review/` holds the post check: `prompt.md`, `answer.md` and `report.json`, with a digest of each checked post in `posts`, a `pass` or `fix` for each part in `checks`, `findings[]` with `platform`, `check`, `problem` and `fix`, `prompt_sha256` and `reviewed_at`.

```json
{
  "schema_version": 2,
  "story": "Illustrative story · YouTube Shorts",
  "episode_id": "ep-orbit",
  "revision": 3,
  "render_id": "cut-3",
  "render_sha256": "<file digest>",
  "private_ref": "<path to the MP4>",
  "duration_ms": 52000,
  "destination": "youtube",
  "account": {"id": "fixture-channel", "name": "Illustrative channel"},
  "post": {
    "title": "Illustrative title",
    "category": "24",
    "text": "Illustrative caption\n\n#one #two #three",
    "hashtags": ["one", "two", "three"],
    "translations": {"hi": {"title": "<Hindi title>", "text": "<Hindi caption>\n\n#one #two #three"}},
    "ai_label": false
  },
  "release": {"mode": "at", "at": "2027-01-15T14:00:00Z"}
}
```

- A TikTok `post` has `cover_ms` in place of `title`, `category` and `translations`. A new YouTube post has a translation for each language in `LANGUAGES`. Older ones have no `translations`. Its `account` also has `organization_id`. `release.mode` is `draft`, `at` or `now`, and only `at` carries a time.
- `episode_id` and `revision` are null for an animated story. The manifest comes from the [render record](#qa-report) beside the cut, whose digest must match the file.
- The approval has `approval_id`, `stage` of `final`, `episode_id`, `revision`, `subject_sha256`, `reviewer_id`, `approved_at`, `revoked_at`, the `confirmed` statements, `accepted`, which is null after a QA pass, and `standing`, which holds the creator's standing permission when that was used and is null otherwise. A standing approval has no confirmed statements and needs a full QA pass, plus a post check that passed on the same words. The digest covers the whole manifest as UTF-8 JSON with sorted keys, no spare whitespace and no floats.
- Command-line cuts have no saved editorial approval or usage decisions. The first confirmed statement covers the script, footage and music. When the studio creates manifests, add `editorial_approval_id` and `usage_decision_ids` and recheck them at delivery.
- Approval needs a QA `pass` for the same digest, or a `revise` whose only open fixes are `picture` or `story` ones the creator accepts one by one. `accepted` then holds that review's `qa_run_id` and its `fixes`. A newer review that isn't a pass holds the post again. The QA report never changes. Changing a file, word, label, account or time needs a new approval. Never change the post to make an upload pass.

### Scheduled batches

[The local guard](../distribution/batch.py) claims one private `.studio/publisher/batches/<YYYY-MM-DD-HH>/batch.json` per London slot with `slot`, `started_at` and `jobs[]`. Reserve the normalised story and exact publisher run before approving. Update each platform result after delivery. Results are delivery states, plus `held` for a cut refused because its platform takes no more for now. That is YouTube's daily cap or Buffer's request allowance. `published`, `queued`, `sending` and `held` let the batch carry on. An empty result or any other state blocks the remaining work in that batch, and so does a last job held on both platforms. Each finished job also has `late[]`, the held cuts offered after it, with `platform`, `story`, `state`, `note` and `link`. Sending one updates the result in its original batch. Cuts from outside a batch can wait in the same way, in a `batches/<name>/batch.json` whose jobs have `story`, `publisher_run` and a result of `held`. Provider delivery records remain authoritative. A TikTok cut held before Buffer answered at all has none yet.

`schedule.json` under the private publisher folder holds the start date, permission date and words, batch and daily limits, and snapshots of the original standing permission and connected accounts. A scheduled approval adds `slot` to its standing record. The publisher rechecks the date, time window, grant, original permission and accounts, even for a later manual send. Missing or changed permission holds the post. No configuration or account snapshots belong in Git.

### Cleanup receipts

If either final MP4 is absent, the pair is ineligible for cache removal. Preview and apply both skip it without an error or a cleanup receipt. This includes files the creator removed after publication.

[Cleanup](../distribution/cleanup.py) reads delivery records under the delivery lock. Require both destinations for the same story and export directory, published status with provider ID and time and no outstanding note. The delivery manifest digest, each render ID, file size and SHA-256 must still match. Buffer polling updates the durable delivery record. A batch result alone cannot authorize removal.

A private `.studio/publisher/cleanup/<digest>.json` receipt uses a digest of the ordered YouTube and TikTok render hashes. It records the time, delivery IDs, render hashes and each removed cache path relative to the cut directory and its byte count. An existing receipt skips repeat work. Cleanup never changes approvals, QA evidence or release files. A cleanup error never causes an upload retry.

## Distribution to analytics

**Implemented** in [the delivery records](../distribution/deliver.py), one file per story and destination in `.studio/publisher/deliveries/`. The name comes from the story title without its platform, so a later version finds the earlier post.

- Fields are `delivery_id`, `story`, `destination`, `account_id`, `route` (`youtube-api` or `buffer`), `episode_id`, `revision`, `render_id`, `render_sha256`, `size_bytes`, `subject_sha256`, `final_approval_id`, `scheduled_at`, `state`, `note`, `attempts[]`, `provider_post_id`, `platform_post_id`, `permalink`, `published_at` and the approved `manifest`. Each attempt has `attempt_id`, `started_at`, `ended_at` and `result`.
- `state` is `draft`, `queued`, `sending`, `uncertain`, `manual_required`, `failed`, `published` or `cancelled`. The [recovery rules](phases/03-distribution.md#when-something-goes-wrong) govern retries.
- A TikTok record keeps Buffer's `asset_id` and `asset_at`, which identify a post whose reply was lost. A YouTube record keeps the upload `session` until the result is known. Treat that address as private.
- Only a `published` record with a `platform_post_id`, `permalink` and `published_at` enters live analytics. Join it by `render_id` to the scene timings. Never attach an earlier post's metrics to a later edit.

## Analytics to the next draft

**Implemented for post totals** in [the results reader](../analytics/results.py). `.studio/analytics/results.sqlite3` has one `observations` row for each `destination + platform_post_id + checkpoint + source + metric`, where `checkpoint` is the post's age in whole days. Each row has `value`, `unit`, `status` (`ok`, `pending`, `unavailable`, `permission_denied` or `request_failed`) and `observed_at`. A failed or empty answer never replaces a real count. The [ideas picker](#ideas-picker-records) reads the newest count for each post and only puts YouTube's in order.

**Proposed.** Manual entries, `period_start`, `period_end` and retention curves. Use `null` with an explicit reason when missing.

Which titles and kinds of video to try next follows the results without an approval. For any other change, return a suggestion with `suggestion_id`, `destination`, `evidence`, `proposed_change` and `status` (proposed, accepted or rejected). Only accepted ones may influence a **future** draft. Send them to the Phase 2 picker. Scout still ranks the resulting candidates by usable footage. Suggestions cannot change approved content or automatically authorize a post.

## Proposed interface · Production events and costs

The editor logs topic screening and missing required shots at startup, review starts and ends, and editorial approvals. The browser samples focused interaction time, stopping after ten seconds without input. It checkpoints cumulative activity every 15 seconds. A session interrupted before the end event may be incomplete. Local usage records count the media bytes referenced by each new draft and characters per suggestion and draft voice build, all at zero provider cost. Multiple snapshots can share the same files on disk. Future providers and downstream components will extend these records.

Each component owns the facts about work it performs. The Phase 2 runner records Scout results and studio events. Phase 3 records delivery attempts. Phase 4 records collection work and summarises all three. This avoids requiring the existing Scout report to contain fields it does not collect.

| Record | Required fields and rules |
| --- | --- |
| Event | `event_id`, `producer` (studio, distribution or analytics), `event_type`, `occurred_at`, `run_id` and relevant IDs. Use `topic_id` before an episode exists. Include `episode_id`, `revision`, `delivery_id` and `attempt_id` where applicable. |
| Event detail | Use `topic_screened`, `shot_missing`, `review_started`, `review_ended`, `approved`, `attempt_finished`, `published` or `release_skipped`. Record `reason` on failures and skips. For reviews, include `stage`, `session_id` and measured `active_ms` at session end. Never infer active editing time from elapsed wait time. |
| Usage | Key by `attempt_id` and `unit`. Record `provider`, `operation`, `occurred_at`, `quantity`, `unit`, `estimated_usd` and `billed_usd`. Express charges as decimal strings or null if unknown. Record separate units for search calls, input tokens, output tokens, characters, compute and storage where available. |

Replaying a log entry preserves its ID. A genuine new attempt receives a new ID, even after a failure. Reconcile estimates with actual charges on the same usage row. Never add both together. Count an export reused for three posts once.
