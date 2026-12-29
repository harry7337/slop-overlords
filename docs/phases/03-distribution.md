# Phase 3 · Publish to YouTube and TikTok

**Status on 29 December 2026.** YouTube and TikTok are connected. The first pair went up as private drafts and the creator published both by hand, so Buffer does reach TikTok. Read the [build guide](../BUILD.md) and [shared contracts](../CONTRACTS.md) first.

The publisher has two halves. **An agent writes the post**: title, caption, hashtags and TikTok cover. **Plain code uploads it**, with no model and no browser, so one approved post always makes the same request. The agent never sees a key, and the uploader never chooses a word. Between them, the creator approves the exact video and post, or has given a [standing permission](#standing-permission).

## Daily use

```sh
./publisher write .studio/crafter-runs/<run>/cuts
./publisher approve
./publisher send
./publisher send --live
./publisher status
```

| Step | What happens |
| --- | --- |
| `write` | One fresh agent writes both posts from the lines, shot notes and times. Add `--handoff` to give the brief to another agent, then `--finish <run>`. Edit `post.json` to change anything. |
| `approve` | Creator only, in a terminal, unless `--standing` is added. Shows each post and asks two questions, plus one for each fix QA left open. Posts go public as soon as they are sent, unless you add `--draft` or `--at "2027-01-15 18:00"` in local time. |
| `send` | Shows the exact request and anything holding it up. Sends nothing. |
| `send --live` | Uploads what was approved. Running it twice changes nothing. |
| `status` | Reads every upload back from its platform. |

`approve` and `send` accept a run folder and `--platform`. Without a run they use the newest one.

| Timing | YouTube | TikTok |
| --- | --- | --- |
| `--draft` | Uploads as private. Publish it in YouTube Studio. | Saves a draft in Buffer. Schedule it there. |
| `--at` | Uploads as private now. YouTube makes it public at that time, which leaves time to notice a copyright claim. | Buffer holds it and posts at that time. |
| `--now` (the default) | Public straight away | Buffer shares it straight away, without its queue. TikTok had the first one within two minutes. |

## Standing permission

On 29 December 2026 the creator paused the approval step, because answering in a terminal is a chore. While `.studio/publisher/standing.json` exists, an agent can approve a post with `./publisher approve <run> --standing --now`. The creator wants posts published, not scheduled, so `--standing` refuses `--at` and `--draft`. Delete the file to go back to approving each post. Anything approved but not yet sent is then held.

```json
{"given_at": "2026-12-29", "words": "<what the creator said>", "daily_limit": 5}
```

- **A full QA pass is required.** With nobody watching the cut first, an open picture or story fix isn't enough. The creator can still accept one in a terminal.
- **`daily_limit`** counts stories per platform since midnight on this Mac.
- **The record is honest.** The approval holds the creator's words, `reviewer_id` is `standing permission` and `confirmed` is empty, because nobody confirmed anything about that cut.

### Scheduled pairs

The [local schedule](../local-schedule.md) starts on 30 December 2026. Use the batch command for these pairs. It leaves ordinary standing approvals under their existing limit. For each scheduled slot it checks both cuts before either approval, reserves up to five stories and counts all standing approvals towards 20 per platform per day. A pair must have been rendered in this slot and must have no prior delivery by story name or file digest.

The preview checks the exact publisher folder locally. With `--live`, the guard calls the same approval and upload code with public release at send time. When YouTube's [daily cap](#why-these-routes) is full, the story still goes to TikTok and the YouTube cut is recorded as `held`. After each new story YouTube accepts, the guard sends the oldest held cut too, on a fresh approval with every check repeated. Any other YouTube failure stops the batch before TikTok. After sending to TikTok, the guard waits up to three minutes for Buffer's answer. The services can succeed separately. Stop and reconcile ambiguous results, including Buffer posts still processing. Disabling the schedule permission or changing the connected accounts holds pending scheduled approvals. Pausing the automation prevents new triggers.

## Connect the accounts once

The creator does these steps. Keys go in the macOS Keychain. `.studio/publisher/accounts.json` holds only names and IDs.

**YouTube**

1. In the [Google Cloud console](https://console.cloud.google.com/), make a project and enable **YouTube Data API v3**.
2. Set up the consent screen as **External**, then choose **Publish app** on the [Audience page](https://console.cloud.google.com/auth/audience). Left in Testing, Google blocks any account that isn't a listed test user with `Error 403: access_denied`, and [signs test users out every seven days](https://support.google.com/cloud/answer/15549945?hl=en).
3. Create an OAuth client of type **Desktop app** and download its JSON file.
4. Run `./publisher connect youtube path/to/client.json`, then delete the file. Git ignores names containing `oauth` or starting with `client_secret`. Google will warn that the app is unverified, because it is your own. Choose **Advanced**, then **Go to** the app, and tick both YouTube permissions.

**TikTok**

1. Make a free [Buffer](https://buffer.com/pricing) account and connect the TikTok account to it.
2. In Buffer, open [Settings → API](https://publish.buffer.com/settings/api) and create a key with `account:read`, `posts:read`, `posts:write`, `assets:read` and `assets:write`. Leave the rest off. A key's permissions can't be changed later.
3. Run `./publisher connect tiktok` and paste the key.

## Why these routes

Checked on 29 December 2026.

| Route | Finding |
| --- | --- |
| **YouTube's own API** · chosen | Free, with [100 uploads a day](https://developers.google.com/youtube/v3/determine_quota_cost). Since [2 November 2026](https://developers.google.com/youtube/v3/revision_history) an unaudited project can post publicly. Before that, its uploads were locked to private. The channel has its own, lower daily cap, which YouTube doesn't publish. On 29 December 2026 it took ten uploads and refused the eleventh with "The user has exceeded the number of videos they may upload." [YouTube says](https://support.google.com/youtube/answer/10383400) to try again after 24 hours. |
| **TikTok's own API** · ruled out | Its [rules](https://developers.tiktok.com/docs/en/content-sharing-guidelines) list a tool for uploading to your own or your team's accounts as not acceptable. An unaudited app can only make posts nobody else sees. |
| **Buffer for TikTok** · chosen | Its API is on the [free plan](https://buffer.com/pricing), with three channels and ten waiting posts per channel. It [accepts files directly](https://developers.buffer.com/guides/hosting-media.html) up to 100 MB in one request. It keeps sent media for two years. |
| **Buffer for YouTube too** · possible | It would save the Google setup. The file would only reach YouTube at posting time, so there is no private window to catch a claim, and Phase 4 needs YouTube's API anyway. |

Buffer's pages disagree about personal TikTok accounts. Its [current page](https://buffer.com/tiktok) says both personal and business accounts work. An older post asks for a business account. The creator's account connected on 29 December 2026 and its first post went live the same day.

## What stops a mistake

- **QA first.** Approval needs a full `pass` from [QA](02-studio.md#ai-quality-assurance) on that exact file. The one exception is a picture or story fix, which is a reviewer's opinion. The creator can accept it while approving, and the approval records which one. A fault this Mac measured, a missing check or a newer review that doesn't pass still holds the post.
- **Approval is exact.** It covers the file's digest, words, label, account and timing. Any change needs a fresh approval. A script without a terminal can't approve unless the standing permission is on.
- **The words are checked.** Limits, three to five hashtags, no links or @ names, and no number the video never says. Code can't check every claim, so read the post.
- **The right account.** Each upload first asks the platform which account it is signed in to.
- **One post per story and platform.** Sending is claimed on disk before any upload. A new version waits until the old post is deleted and `status` has seen that.
- **AI label.** On for TikTok, which [requires a label](https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content) on realistic AI audio. Off for YouTube, which [asks about realistic altered scenes and people](https://support.google.com/youtube/answer/14328491?hl=en). Neither page names an AI narrator, so this is a judgement. Change `ai_label` in `post.json` before approving.

## When something goes wrong

| State | Meaning and next step |
| --- | --- |
| `draft`, `queued`, `published` | Private, scheduled or live. |
| `failed` | The platform said no and nothing was posted. Fix the reason shown and send again. |
| `uncertain` | The connection dropped and the result is unknown. YouTube resumes the same upload, which can only make one video. For TikTok, Scout looks for a post carrying the same file. If neither settles it, check the platform by hand, then use `send --live --resend`. |
| `manual_required` | YouTube rejected or couldn't process the file. Open YouTube Studio. |
| `cancelled` | The post is gone from the platform, so a new version can go out. |

`status` also reports a video blocked in some countries, which usually means a copyright claim. YouTube blocks a Short over one minute [worldwide](https://support.google.com/youtube/answer/15424877?hl=en) if it has a claim. The YouTube cut stays under 60 seconds, so that rule doesn't reach it.

## Files

| File | Job |
| --- | --- |
| `distribution/publisher.md` | The agent's instructions. Edit these to change the style. |
| `distribution/post.py` | The brief, the checks, the manifest and the approval |
| `distribution/deliver.py` | Claims, records and recovery |
| `distribution/youtube.py`, `distribution/tiktok.py` | One module per platform |
| `distribution/accounts.py`, `distribution/wire.py` | Sign-in and Keychain, and one HTTPS request |

Runs, approvals and [delivery records](../CONTRACTS.md#studio-to-distribution) are private, in `.studio/publisher/`. Run `.venv/bin/python -m unittest tests.test_distribution`.

## Not done yet

1. **A smoother manual route for TikTok.** A draft has to be opened in Buffer and added to the queue by hand. The creator wants to improve this later. Posts now skip that step by default, because Buffer shares them straight away.
2. **A deleted TikTok video.** Buffer still calls it sent after it is deleted on TikTok, so its record stays `published` and holds back a new version.
3. **A release panel in the studio**, so approving doesn't need a terminal.
4. **Instagram**, in a later phase. Buffer supports it.
