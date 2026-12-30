# Phase 4 · Run the daily pilot and improve the next script

**Status — first part working.** Scout reads how our posts did and which films and shows are popular, and the [ideas picker](02-studio.md#ideas-picker) follows them. Retention, costs and experiments below are still planned. Start with [the build guide](../BUILD.md), [shared contracts](../CONTRACTS.md) and the [Phase 3 delivery handoff](03-distribution.md).

## What works now

| File | What it does |
| --- | --- |
| [`analytics/results.py`](../../analytics/results.py) | Reads views, likes and comments for each public post from YouTube, and views and average watch time from TikTok through Buffer. Keeps one row per post for each day of its life |
| [`analytics/trends.py`](../../analytics/trends.py) | Reads Wikipedia page views for each title we have footage of, popular films and shows we don't, and the most-watched Shorts of the week. Refreshed at most every four hours |

- **Results steer the picker.** On 30 December 2026 the creator asked Scout to follow what works without a yes each time. This changes which stories get suggested. QA, posting limits and approvals are unchanged.
- **YouTube's rules.** Its [developer policy](https://developers.google.com/youtube/terms/developer-policies) (III.E.4) bars new figures made from its data, such as a score or a ratio, and combined totals across channels. Its numbers are only listed and put in order. Check that rule before building the retention work below, which would divide watch ratios among scenes.
- **A missing number is never a bad result.** A post without a count yet stays out of the order. When several older TikTok posts show no views at all, the overview says so, because that can be a problem with the account.
- **Average watch time** comes from TikTok only. YouTube's needs the separate `yt-analytics.readonly` permission and a new sign-in by the creator.

The goal is to learn whether one creator can release a reviewed 65–90 second analysis daily, what it costs and where viewers leave. Deliver a private seven-day report and propose one measurable change for future scripts.

## Implementation order

Use `analytics/` for the proposed components below. Keep the first implementation runnable with local fixtures and an injected clock. Run the same code as a short scheduled cloud job once account access is available.

1. **Join release records to final cuts.** Read Phase 3 deliveries and the exact render manifest from [Phase 2](02-studio.md). Preserve the release identity when a newer draft exists.
2. **Collect snapshots.** Give each destination its own read-only adapter. Provide a validated manual import for metrics a creator can see but an adapter cannot read.
3. **Map retention to scenes.** Use measured timing from the published cut. Keep aggregate watch time separate from the scene timeline.
4. **Report daily operations and audience response.** Show the actual numerator, denominator and missing records for each comparison.
5. **Return one experiment.** Surface the evidence and a proposed change at the next topic or script review. Keep both creator approvals intact.

## Data the job needs

| Input | Required behavior |
|---|---|
| Delivery | Read `episode_id`, `revision`, `render_id`, `destination`, `provider_post_id`, `platform_post_id`, `published_at` and `state`. Fetch audience data only for `published` deliveries. Use the native platform ID for queries. |
| Render | Match the exact episode, revision and render. Read `duration_ms` and ordered scenes with stable `scene_id`, `start_ms` and `end_ms`. Check positive duration, valid bounds and no overlapping scene intervals. |
| Production events | Capture topics screened, missing required shots, approved revisions, time spent in both reviews, retries, publication failures and skipped days. Distinguish active editing time from time waiting for review. |
| Usage | Include provider, operation, unique attempt ID, timestamp, units, estimated USD and billed USD when available. Count shared production work once across all three destinations. Include rejected ideas and paid retries. |

Keep timestamps in UTC and choose one documented day boundary for the pilot. Exclude tokens and individual viewer details from analytics storage and logs.

If a post lacks its platform ID, flag it for reconciliation in Phase 3. If a platform trims or changes the video, withhold scene mapping until its timing is verified. Keep legitimate post-level metrics visible.

## Read each platform separately

| Destination | Collection path | Useful evidence |
|---|---|---|
| `youtube` | Use the [Analytics reports API](https://developers.google.com/youtube/analytics/reference/reports/query) with `yt-analytics.readonly`. For the [retention report](https://developers.google.com/youtube/analytics/channel_reports), filter to one `video`, request `elapsedVideoTimeRatio` and `audienceWatchRatio`. | Collect the curve and retrieve view totals separately for the corresponding period. Preserve [ratios above one](https://developers.google.com/youtube/analytics/metrics), which can reflect repeated viewing. |
| `instagram` | For an authorised professional account, call [media insights](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media/insights) for the published Reel. Check account permissions and supported fields for the configured API version. | Request `ig_reels_avg_watch_time` and `reels_skip_rate` when available. The latter estimates the percentage skipped in the first three seconds. Label units and keep the estimate distinct from a retention curve. |
| `tiktok` | Use [Query Videos](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-query) with `video.list` for the creator's posts. | The [standard video object](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-object) exposes `view_count`, `like_count`, `comment_count` and `share_count`. Accept a creator-supplied retention export if available. Leave retention unavailable otherwise. |

Check live field names, units and permissions before connecting accounts. A scheduler receipt establishes delivery status only. Never infer viewing duration from likes or a drop-off timestamp from an average.

### Snapshots and gaps

- Key each record by `destination`, `platform_post_id`, `checkpoint`, `source` (`api` or `manual`) and `metric`. Upsert retries of that checkpoint.
- Store `value` as a number or an ordered curve. Include `unit`, `observed_at`, `period_start` and `period_end`. Leave unknown period bounds null. Derive post age from publication time. Never sum successive cumulative totals for the same post.
- A numeric zero has `status=ok`. Store missing values as `null` with `status` set to `pending`, `unavailable`, `permission_denied` or `request_failed`. Keep the last good observation and its age when a refresh fails.
- For manual entries, require the destination, native post ID, metric, unit, capture time and value or timestamped series. Reject unknown posts, malformed units and out-of-range times. Keep manual provenance visible.
- Back off on rate limits and transient failures. Stop retrying denied requests until access changes. One failed destination should leave the others usable.

## Attribute a drop to the correct scene

Use half-open scene intervals `[start_ms, end_ms)`. [YouTube defines its 100 positions as exclusive interval ends](https://developers.google.com/youtube/analytics/dimensions). For a ratio `r`, use the interval from `(r − 0.01) × duration_ms` to `r × duration_ms`, rounded to milliseconds. Validate bucket positions and leave any gaps unobserved.

For a 75-second cut, the 0.40 bucket covers 29,250–30,000 ms. If a cut occurs at 30,000 ms, that bucket belongs to the earlier scene. The 0.41 bucket starts in the next scene.

Weight a bucket spanning two scenes by its milliseconds of overlap with each. Show observed coverage and exclude gaps from the denominator. Compare adjacent observed buckets only. Flag large changes for review with the nearby line and visual. A drop near a cut does not establish its cause.

## Seven-day pilot

| When | What to run |
|---|---|
| Before day 1 | Replay fixtures, confirm account access, check the approved queue and record the opening budget. Use the proposed three-video reserve when available. |
| Days 1–7 | Target one approved original daily across the three destinations. Phase 3 owns posting. Log any skipped slot and reason, including unavailable footage, review delay, claim or posting failure. |
| Daily collection | Check due posts at proposed ages of 24 hours, 72 hours and seven days. Record actual capture times and provider reporting delays. Do not present a late lifetime total as a historical measurement. |
| Day 7 | Report progress against seven unique originals and 21 destination posts. Count misses per channel, costs, active review minutes, revisions and the share of topics with all required shots covered. Label results from young posts provisional. |
| After day 7 | Continue collection until the last release reaches the comparison age. List delayed or unavailable results and compare only compatible windows within each platform. |

Target $0 in a normal month with $5–10 available if needed. Report month-to-date spend and a 30-day projection from observed usage. Include search, script, voice, rendering, storage, transfer and media fees. Show unknown charges separately. Divide period cost by unique published originals, leaving cost per original undefined if none shipped.

Use the proposed $5 warning and pause optional paid work before projected monthly charges exceed $10. Report late or incomplete billing data. Keep cost controls in the shared workflow so all phases use the same allowance.

## Feedback and acceptance

Record a hypothesis, one changed variable, eligible episodes, baseline, measurement age, primary metric and decision. For example, test opening with the key visual instead of a plot recap. Compare Instagram's estimated three-second skip rate at the same post age for similar subjects and lengths. Show sample counts and flag small or incomparable groups as inconclusive.

Each suggestion has `suggestion_id`, `destination`, `evidence`, `proposed_change` and `status`. Start with `proposed` and let the creator mark it `accepted` or `rejected`. Link the evidence to its observation keys and release revisions.

Which titles and kinds of video to try next no longer needs accepting, by the creator's decision of 30 December 2026. Other suggestions do. Send accepted ones to the [Phase 2 planner](02-studio.md) as input to the next brief. [Phase 1](01-media.md) still ranks the resulting ideas by footage availability. Show an accepted opening as an editable note on a future draft. Never override footage requirements, edit an approved cut, publish automatically or change geographic targeting.

Add offline tests under `tests/test_analytics*.py` and run `.venv/bin/python -m unittest discover -v` from the project root. Demonstrate all of the following before reporting completion.

- One episode across three platforms counts as one original and three posts. Duplicate observations and retried deliveries do not inflate totals or shared costs.
- A newer draft cannot change the timeline of a published version. A missing render or mismatched duration blocks only the scene analysis.
- Test the 30-second boundary above, a bucket split across two scenes, the final 1.00 bucket, a missing interval and a replay ratio of 1.2.
- Keep a zero skip rate distinct from missing insight access. Reject invented TikTok retention, retain valid manual values and preserve prior data during an outage.
- A seven-day fixture with a missed release, a delayed metric and a failed destination produces explicit shortfalls. A zero-release fixture avoids division by zero.
- Record the report location, test results, observed spend, unresolved account limits and one proposed experiment in the build handoff. Clearly distinguish fixture evidence from a live pilot.
