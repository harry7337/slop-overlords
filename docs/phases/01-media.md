# Phase 1 · Find and verify footage

[Build guide](../BUILD.md) · [Shared contracts](../CONTRACTS.md) · [Next phase](02-studio.md)

**Status.** The local Scout pilot works. The Cloud Run job is packaged and has offline tests. It has not been deployed. Preserve this baseline when building the studio.

**Goal.** Given candidate arguments and their required shots, rank the topics that have usable local footage first. Give the creator playable previews, source records and a specific reason for each gap. A `ready` topic still needs editorial and rights review.

## Topic picker and clip selection

**Lead with the real clip.** The [Phase 2 AI topic picker](02-studio.md#ai-topic-picker) can propose any non-adult topic, including copyrighted films, TV shows, YouTube videos and recorded theatre performances. Exclude adult content from both ideas and clip choices. Rank ideas by audience appeal and the strength of the moment. Copyright status, a possible platform claim or the absence of a public license should never disqualify an idea. Animation is optional.

For each idea, name the exact moment to show and pass searches or reference links to Scout in the existing brief. Keep the picker’s editorial ranking separate from Scout’s footage coverage. For example, a theory about Walt’s reaction to Gus can lead the shortlist while the lab shot is still missing. Keep the idea for later, show the gap and offer the next ready topic. Once the clip is available, verify it and have the creator review its intended use before production.

## On-demand footage

The picker merges the local media lists and verified private B2 records without fetching any video. Spotter and Crafter use the same list path and episode or film code. The first stage that actually needs a missing source pulls the pinned B2 version, checks the length and SHA-256, and keeps that one file across Spotter handoffs. Crafter removes the temporary source as soon as it has extracted the selected picture and audio, even if extraction fails. A correction can fetch it again. Abandoned downloads become eligible for removal on the next library refresh after four hours. The source and cache locks keep a transfer or active edit from removing a file in use. Local-only folders still work.

### Background migration

Run from the project root with the existing private B2 settings. The [Python worker](../../studio/migrate.py) and [client](../../studio/b2.py) make no model calls. A foreground spot check or an upload can incur provider charges. The move streams every uploaded version back for verification, so allow for both upload and download traffic. Never publish the private plan, receipts, object names or settings.

- `.venv/bin/python -m studio.migrate --status` shows the active item, phase, retained items and totals. Local state lives under `.studio/b2/`.
- `--import-existing` validates the earlier series receipts against the private bucket and registers those titles locally. This Mac has already done that.
- `--plan` snapshots the configured library’s complete videos, including file identities, and prints the plan SHA-256. The existing plan is immutable. Keep it for recovery.
- `.venv/bin/python -m studio.migrate --move PLAN_SHA256 --background` starts or resumes that specific authorised plan with the digest shown by the plan or status. Only one mover runs at a time. A detached process keeps the Mac awake while idle. A shutdown or loss of network may interrupt it. Check the private `move.log` and status before resuming.
- Each move checks the video and audio container, hashes the original, uploads missing parts and verifies the resulting version. A full streamed SHA-256 readback and durable receipt precede another local checksum, remote check and open-file check. Only the planned, unchanged directory entry is unlinked. Other hard links, subtitles, projects, exports and unrelated files are untouched. Retry an interrupted transfer with the same plan. Never delete a partial upload or a receipt to force a restart.
- `.venv/bin/python -m studio.migrate --release-held PLAN_SHA256` waits for the transfer lock and rechecks verified items previously held open. It makes no uploads. If another application is still using a file, the original stays. This run has one such recheck waiting in the background.

Keep an independent backup of the private catalogue and recovery records. Removing a local original can leave the private bucket as its only copy. This transfer is separate from post-publication cleanup and grants no new publishing rights.

### Backblaze pilot

The creator chose Backblaze B2 for a one-off transfer within the account's free 10 GB. The [comparison below](#which-source-to-try) predates that choice. Use the specified private bucket. A bucket-scoped key can check its versions and unfinished uploads but cannot measure other buckets on the account. Do not add billing or assume fresh space on a later run.

The initial pilot selected only complete, stable sources with no recorded production use. On 30 December the creator authorised a separate, copy-only extension to the same private bucket. Verify one additional episode before copying the rest of that series, including previously used episodes. Keep local originals and production paths unchanged. Keep the private selection, file hashes, remote version IDs and verification results under `.studio/b2/`. Check each [uploaded part](https://www.backblaze.com/docs/cloud-storage-large-files) against the local checksum before completing a file. Recheck its stored size and version and compare sample reads. A sampled read does not establish a complete restore. For recovery, retrieve the exact version and compare its full SHA-256 with the local record before use. Scheduled cleanup never removes source files.

### Which source to try

| Source | What Scout could get | Cost and limits checked 29 December 2026 |
| --- | --- | --- |
| [Hetzner Storage Box BX11](https://www.hetzner.com/storage/storage-box/bx11/) | First choice for an existing private collection. Use [SFTP with a read-only sub-account](https://docs.hetzner.com/storage/storage-box/general/) limited to the source folder. | 1 TB, unlimited traffic, ten concurrent connections. A [published estimate](https://www.whtop.com/plans/hetzner.com/128269) is €3.20 a month before VAT. Verify the local quote before choosing. |
| [Backblaze B2](https://www.backblaze.com/cloud-storage/pricing) | Alternative for S3 access with a small library or infrequent reads. | US West example rate of $6.95 per TB per 30 days. Downloads above three times average storage cost $0.01 per GB. Budget for retries and initial restores too. |
| [Find Scene](https://find-scene.com/docs) | Trial for a missing title. Search by dialogue, visual action or timestamp and request an MP4 excerpt. Verify the precise episode, edition and action. | [20 starter credits, $5 for 50 monthly](https://find-scene.com/pricing). [Terms](https://find-scene.com/terms) charge separately for standard searches and downloads, cap individual cuts at ten minutes and leave rights checks to the user. Catalogue coverage and provenance are unverified. |

At 20 stories a day, one fresh 2 GB file per story would mean 1.2 TB of downloads per 30 days. A 400 GB B2 library would just cover that traffic before retries. At one successful search and one download per story, the same workload would take 1,200 Find Scene credits. An excerpt service makes more sense for occasional gaps. No source reviewed guarantees any chosen scene with permission to publish on both platforms. [Sony's clip licensing process](https://www.sonypicturesstudios.com/filmclipandstilllicensing.php) offers a request route when needed. Scout sends no requests.

### Original pilot plan (superseded by the verified migration)

1. Test with one cleared source and a known checksum. Upload under a separate account with write access, then restore and compare the full file. Keep an independent backup. Preserve originals, including hard-linked files, during testing.
2. Keep a private catalogue on the Mac. Resolve the chosen work, year, edition and episode to one [source record](../CONTRACTS.md#cloud-source-lookup). Check permission for cloud storage, processing, scheduled review and both destinations. Hold missing or ambiguous matches and try the next ready idea.
3. Have local code fetch just that file once into a private folder. Reserve space for the file, the render and the batch's 2 GiB floor before downloading. Verify size and SHA-256 before making it visible to [Spotter](02-studio.md#spotter). Reuse it through every handoff, both cuts and corrections. A network mount can transfer the entire file repeatedly because the cutter hashes it on each lookup.
4. Test interrupted transfers, wrong editions, corrupt files, low space and reusing a cached file. Keep held work. Only a verified temporary copy could become eligible for cleanup after both posts are confirmed public and the remote original is recoverable. Existing cleanup has no such rule. Removing local originals requires a separate migration decision.
5. For a missing title, test discovery independently on known scenes. Check accuracy, credits, watermarks and evidence for the intended use. An excerpt has its own timeline and cannot silently replace a full episode. The [private importer](#private-clip-imports) accepts only documented silent excerpts within its limits. Unresolved material stays a lead.

## What exists

| Responsibility | Code to inspect |
|---|---|
| Read a brief, run one search and write reports | [CLI](../../scout/__main__.py) and [example brief](../../examples/pilot.json) |
| Validate inputs, cache searches and rank ideas | [Engine](../../scout/engine.py) and [candidate fields](../../scout/model.py) |
| Find candidates and classify the source terms | [Wikimedia Commons](../../scout/commons.py) and [NASA](../../scout/nasa.py) |
| Restrict network access, verify the file and generate a preview | [HTTPS client](../../scout/network.py) and [library](../../scout/storage.py) |
| Browse the ranked results without a server | [Report template](../../scout/web/report.html) |
| Run the same batch and retain its private files in Cloud Storage | [Cloud entry point](../../cloud_entry.py) and [deployment notes](../../CLOUD.md) |

## Reproduce the baseline

Run from the project root with Python 3.9+ and FFmpeg with `libx264`. See the [setup instructions](../../README.md) for the local environment. The offline tests need no provider credentials.

```sh
.venv/bin/python -m unittest discover -v
```

If a populated `library/` exists, replay the exact pilot in a fresh directory. The CLI replaces both reports on each run, so keep the creator's original results untouched.

```sh
check_dir="$(mktemp -d)"
cp -R library/. "$check_dir/"
.venv/bin/python -m scout run examples/pilot.json --offline --output "$check_dir"
printf '%s\n' "$check_dir/report.html"
```

For a fresh live test, the following commands contact public catalogs and download qualifying media. Run only for a sourcing task. Use a new private directory and retain it for the offline comparison.

```sh
pilot_dir="$(mktemp -d)"
.venv/bin/python -m scout run examples/pilot.json --download --max-mb 40 --output "$pilot_dir"
.venv/bin/python -m scout run examples/pilot.json --offline --output "$pilot_dir"
```

Omitting `--download` still queries providers on a cache miss. Online searches reuse results for 24 hours unless `--refresh` is set. Offline mode accepts older cache entries. Check each candidate’s `retrieved_at` before depending on its terms.

## Preserve the acquisition rules

These checks govern the current pilot. Its automatic downloads are limited to qualifying Commons files. The [private import](#private-clip-imports) gives the studio a separate route for other excerpts.

1. Validate the entire brief before making requests. Each topic has a unique `id`, `work`, `title` and a list of `needs`. At least one need is required. Each need specifies a `label`, a `kind` of `scene` or `context`, and searches or links. Optional `start` and `end` are seconds within the source.
2. Search for evidence of the argument. A free-text query returns leads. An exact Commons `File:` query or a matching `title_contains` filter narrows a candidate for import. A filename match cannot verify an actor’s behavior.
3. Process required shots across all topics before optional ones. The 40 MB default covers source transfers per run. A ten-minute source limit and an 80 MB preview limit also apply. The app does not purchase footage or send licensing requests.
4. Import only candidates with consistent public domain or CC0 metadata, verified video-only tracks and an allowed HTTPS source. Repeat host checks on redirects. Keep NASA candidates for review. A viewing reference or licensing contact never counts as a file.
5. Check size, container, duration and excerpt bounds. Save the original, decode and verify an MP4 preview, and record both checksums. Recheck the catalog classification and both local files before reuse. A broken or missing file loses coverage.
6. Count a need as covered when at least one matching source is `imported` and `eligible`. Sort by covered required shots divided by total required shots, preserving brief order for ties. Optional material cannot fill an unrelated required slot.

## What the pilot proved

The recorded pilot imported three silent originals totaling 12,856,409 bytes. The cached replay transferred zero media bytes. Match these expectations against the recorded snapshot. A changed catalog may produce different live results.

| Topic ID | Required coverage | Expected conclusion |
|---|---|---|
| `movement` | 2 of 2 | The factory and garden films support a comparison of movement. |
| `orbit` | 1 of 1 | Real ISS footage supports a companion about low Earth orbit. Identify the footage as the ISS. |
| `docking` | 0 of 1 | A viewing link and a real docking cannot establish what the actors did in the scene. |
| `gus` | 0 of 1 | The studio offers a licensing route. No quote, grant or usable shot is present. |

No mainstream film or TV scene qualified in this pilot. Some file titles and official links were curated in the example. The pilot does not establish that the app can source a modern scene every day.

## Private clip imports

**Working locally.** In the studio, choose **+ Add clip** next to a missing required shot. Use a short silent MP4, MOV, WebM or OGV up to 40 MB and ten minutes. Keep the total trims and speech within the three-minute preview limit. A copyrighted excerpt without a public license can enter through this route when the creator has a documented basis for the use. Viewing links remain references.

1. Inspect the clip. Enter the source title, HTTPS evidence link, basis, credit and editing and storage constraints. Leave an unknown cost blank. The creator confirms that the action matches, the clip excludes adult material, and the use permits private storage, trimming and both active platforms without expiry. The studio cannot independently verify these judgments.
2. [The importer](../../studio/excerpts.py) uses FFmpeg to decode the file, reject audio and create a verified MP4 preview. The studio records both file hashes and the exact shot in a private receipt. Reopening the shortlist rechecks both files. A changed target, missing file or failed check loses coverage. Keep the original Scout report and picker ranking intact.
3. Once all required shots are available, create a draft. Recheck the actual trims and intended use at editorial approval. **Shot details → Detach clip** removes a match without deleting files or changing saved drafts.

A separate [local episode cutter](02-studio.md#local-episode-cuts) reads the creator’s MKV or MP4 directly and keeps the episode audio out of the private selects. It leaves the shortlist unchanged.

**Next quality test.** Compare clean HD footage with the lower-resolution pilot originals in the [vertical composition pilot](02-studio.md#proposed-pilot--vertical-composition). Inspect sharpness, motion and framing after the proposed crop. Keep an explicit gap if the key detail disappears. Original animation cannot count as imported evidence.

## Hand off to the studio

- Read `report.json` from the chosen output directory. Use `topics[].id` for the idea and `needs[].sources[]` for candidate selections. Keep the topic’s `reason` and each need’s `errors` visible when a shot is missing.
- Let the creator select eligible files for a `ready` topic. Resolve `original_path` and `local_path` relative to that directory. Use the original for production and the MP4 for preview. Retain `start`, `end`, `duration`, `sha256`, provider, credit, source page, terms and retrieval date with each choice.
- The basename under `receipts/` is the digest of the media URL. The `sha256` field identifies the downloaded bytes. Store the selection and supporting evidence in the studio revision before another run replaces the report.
- Review the intended use, source rights and platform restrictions independently. Neither the `destinations` list nor `cost_usd` grants rights. An unknown fee stays unknown. If a required source becomes unavailable, flag the scene and offer the next supported topic.
- Start [Phase 2](02-studio.md) with `movement` or `orbit` as a private example. The studio owns script generation, scene edits, approvals and rendering. The Scout dashboard remains a read-only snapshot.

## Regression checks and future changes

- The original suite has 36 tests. Inspect [the test modules](../../tests/) for CLI replay, ranking, provider behavior, media validation and simulated cloud storage. For a new provider, test its search results, ambiguous rights, audio, redirects, timeouts and missing files before enabling acquisition.
- CLI exit `0` can include blocked topics and empty search results. Exit `1` can include partial reports after a provider or import failure. Inspect errors and reuse verified successes. Exit `2` indicates invalid input or a fatal CLI error. Avoid reading a previous report as a fresh result.
- Confirm that the dashboard plays local previews, that a missing preview removes coverage on replay and that clicking a reference never initiates a media import. Avoid saving credentials, media or generated reports in source control.
- Automatic topic generation, additional licensed feeds and cloud deployment remain separate work. Preserve the existing import checks when extending the provider list. Record actual scope, tests run and unresolved gaps in the [build guide](../BUILD.md).
