# Phase 3 · Publish to YouTube and TikTok

**Status on 29 December 2026.** YouTube and TikTok are connected. The first pair went up as private drafts and the creator published both by hand, so Buffer does reach TikTok. Read the [build guide](../BUILD.md) and [shared contracts](../CONTRACTS.md) first.

The publisher has two halves. **An agent writes the post**: title, caption, hashtags, translations and TikTok cover. A second, fresh agent [checks it](#the-post-check). **Plain code uploads it**, with no model and no browser, so one approved post always makes the same request. The agent never sees a key, and the uploader never chooses a word. Between them, the creator approves the exact video and post, or has given a [standing permission](#standing-permission).

## Daily use

```sh
./publisher write .studio/crafter-runs/<run>/cuts
./publisher review
./publisher approve
./publisher send
./publisher send --live
./publisher status
```

| Step | What happens |
| --- | --- |
| `write` | One fresh agent writes both posts from the lines, shot notes and times. A second one checks them, and one round of fixes goes back to the writer. Add `--handoff` to give the brief to another agent, then `--finish <run>`. After a handoff, run `review` yourself. Edit `post.json` to change anything. |
| `review` | Runs the [post check](#the-post-check) again, which any edit needs. It takes `--handoff` and `--finish <run>` too. To have the writer fix what it found, use `write <cuts> --revise <run>`. |
| `approve` | Creator only, in a terminal, unless `--standing` is added. Shows each post and asks two questions, plus one for each fix QA left open. Posts go public as soon as they are sent, unless you add `--draft` or `--at "2027-01-15 18:00"` in local time. |
| `send` | Shows the exact request and anything holding it up. Sends nothing. |
| `send --live` | Uploads what was approved. Running it twice changes nothing. |
| `status` | Reads uploads back from their platforms, except TikTok posts already confirmed live. Add `--all` to read those too, at one Buffer request each. Says if the live words, hashtags or translations differ from the approved ones, or if any country is blocked. |

`approve` and `send` accept a run folder and `--platform`. Without a run they use the newest one.

| Timing | YouTube | TikTok |
| --- | --- | --- |
| `--draft` | Uploads as private. Publish it in YouTube Studio. | Saves a draft in Buffer. Schedule it there. |
| `--at` | Uploads as private now. YouTube makes it public at that time, which leaves time to notice a copyright claim. | Buffer holds it and posts at that time. |
| `--now` (the default) | Public straight away | Buffer shares it straight away, without its queue. TikTok had the first one within two minutes. |

## Viewers all over the world

On 29 December 2026 the creator asked for videos to reach viewers everywhere, India especially. Checked the same day.

- **Nothing limits a post to the UK.** A public post can be watched in any country where the platform works. All ten live YouTube videos had no country blocks. Neither YouTube's upload API nor Buffer has a setting that aims a post at a country.
- **TikTok can't reach India.** The government [blocked it in 2020](https://techcrunch.com/2025/08/22/tiktok-denies-india-comeback-after-reports-of-website-going-live) and no report since shows that lifted. For now India means YouTube Shorts. Instagram Reels would be the second way in, and it waits for its [later phase](#not-done-yet).
- **YouTube posts carry four more languages.** Each has a title and caption in Hindi, Spanish, Portuguese and Indonesian. YouTube [shows people the version in their language](https://support.google.com/youtube/answer/4792576), and those can appear in its search. The list is `LANGUAGES` in `distribution/post.py`. Posts also say the video is in English, which YouTube [needs before it takes translations](https://developers.google.com/youtube/v3/docs/videos).
- **The voice stays English.** YouTube can [dub English into Hindi](https://support.google.com/youtube/answer/15569972) by itself, and turns that on by default for channels it accepts. The API has no switch for it. The creator can check it in the YouTube Studio app, under **Settings**, then **Automatic dubbing**. YouTube's page doesn't say whether Shorts are included, and videos with a copyright claim aren't.
- **Hashtags don't choose a country.** They say what a video is about, and the same tag leads to the same place everywhere. YouTube [can remove a video](https://support.google.com/youtube/answer/6390658) for unrelated ones, so India is never tagged just for reach.
- **TikTok starts near home.** Its [own page](https://www.tiktok.com/transparency/recommendation-system/) lists the region a video was posted from and the author's language among its signals, and gives no way to change them. What helps is a post that people anywhere understand.

### The post check

A fresh agent follows [its instructions](../../distribution/reviewer.md) and marks the hashtags, words and translations of each post `pass` or `fix`. It looks for misspelt, misleading or misplaced hashtags, claims the video doesn't make, phrases that only work in one country and translations that sound wrong or change the meaning. It never edits. The verdict counts only for those exact words.

A post going out on the standing permission, including every scheduled one, needs a pass. The creator can approve a post without one in a terminal, because they read the words there. No person who speaks the four languages has read the translations.

## Standing permission

On 29 December 2026 the creator paused the approval step, because answering in a terminal is a chore. While `.studio/publisher/standing.json` exists, an agent can approve a post with `./publisher approve <run> --standing --now`. The creator wants posts published, not scheduled, so `--standing` refuses `--at` and `--draft`. Delete the file to go back to approving each post. Anything approved but not yet sent is then held.

```json
{"given_at": "2026-12-29", "words": "<what the creator said>", "daily_limit": 5}
```

- **A passing [post check](#the-post-check) is required** for the words, hashtags and translations.
- **A full QA pass is required.** With nobody watching the cut first, an open picture or story fix isn't enough. The creator can still accept one in a terminal.
- **`daily_limit`** counts stories per platform since midnight on this Mac.
- **The record is honest.** The approval holds the creator's words, `reviewer_id` is `standing permission` and `confirmed` is empty, because nobody confirmed anything about that cut.

### Scheduled pairs

The [local schedule](../local-schedule.md) starts on 30 December 2026. Use the batch command for these pairs. It leaves ordinary standing approvals under their existing limit. For each scheduled slot it checks both cuts before either approval, reserves up to five stories and counts all standing approvals towards 20 per platform per day. A pair must have been rendered in this slot and must have no prior delivery by story name or file digest.

The preview checks the exact publisher folder locally. With `--live`, the guard calls the same approval and upload code with public release at send time. When YouTube's [daily cap](#why-these-routes) is full, the story still goes to TikTok and the YouTube cut is recorded as `held`. When [Buffer's allowance](#when-something-goes-wrong) is used up, it is the other way round: YouTube gets the story and the TikTok cut is `held`. After each new story a platform accepts, the guard sends its oldest held cut too, on a fresh approval with every check repeated. If the last story was held on both, the batch stops. Any other YouTube failure stops the batch before TikTok. After sending to TikTok, the guard looks up to five times in three minutes for Buffer's answer. The services can succeed separately. Stop and reconcile ambiguous results, including Buffer posts still processing. Disabling the schedule permission or changing the connected accounts holds pending scheduled approvals. Pausing the automation prevents new triggers.

## Cleanup after both uploads

If a creator has removed either local export, cleanup skips the pair and leaves its caches in place. The creator requested a one-time removal of published final exports on 1 January 2027. The scheduled job continues to keep final videos.

The [cleanup agent](../../distribution/cleanup.py) runs locally without a model. The live publisher and batch commands call it after delivery. Each scheduled batch also checks pending posts before the disk check, so a slow Buffer confirmation or a later YouTube release can unlock cleanup. Standalone commands from the project root are `./cleanup` for a local preview and `./cleanup --apply` to remove eligible files. Neither command uploads or posts anything.

Both platform records must confirm publication of the same pair. A draft, queue entry, held cut or unresolved delivery keeps the files. The agent checks the private [delivery and render records](../CONTRACTS.md#cleanup-receipts) and final MP4 bytes before deleting anything. It handles Crafter cut folders and the private campaign and music trial exports. It removes generated animation segments, stills, voice and sound caches, and review videos identical to retained final exports. It skips links, newer files, unknown names and earlier draft folders.

Keep both final MP4s, subtitles, footage, studio assets, scripts, databases, reviews and all delivery evidence. Reopening an editor can rebuild its preview. Storage still grows with retained projects. The 2 GiB batch floor stays in place.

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
| **YouTube's own API** · chosen | Free, with [100 uploads a day](https://developers.google.com/youtube/v3/determine_quota_cost). Since [2 November 2026](https://developers.google.com/youtube/v3/revision_history) an unaudited project can post publicly. Before that, its uploads were locked to private. The channel has its own, lower daily cap, which YouTube doesn't publish. On 29 December 2026 it took ten uploads and refused the eleventh with "The user has exceeded the number of videos they may upload." [YouTube says](https://support.google.com/youtube/answer/10383400) to try again after 24 hours, and that the cap varies with country and channel history. A channel without advanced features [may raise it by verifying the owner's identity](https://support.google.com/youtube/answer/9890437). |
| **TikTok's own API** · ruled out | Its [rules](https://developers.tiktok.com/docs/en/content-sharing-guidelines) list a tool for uploading to your own or your team's accounts as not acceptable. An unaudited app can only make posts nobody else sees. |
| **Buffer for TikTok** · chosen | Its API is on the [free plan](https://buffer.com/pricing), with three channels and ten waiting posts per channel. It [accepts files directly](https://developers.buffer.com/guides/hosting-media.html) up to 100 MB in one request. It keeps sent media for two years. |
| **Buffer for YouTube too** · possible | It would save the Google setup. The file would only reach YouTube at posting time, so there is no private window to catch a claim, and Phase 4 needs YouTube's API anyway. |

Buffer's pages disagree about personal TikTok accounts. Its [current page](https://buffer.com/tiktok) says both personal and business accounts work. An older post asks for a business account. The creator's account connected on 29 December 2026 and its first post went live the same day.

## What stops a mistake

- **QA first.** Approval needs a full `pass` from [QA](02-studio.md#ai-quality-assurance) on that exact file. The one exception is a picture or story fix, which is a reviewer's opinion. The creator can accept it while approving, and the approval records which one. A fault this Mac measured, a missing check or a newer review that doesn't pass still holds the post.
- **Approval is exact.** It covers the file's digest, words, label, account and timing. Any change needs a fresh approval. A script without a terminal can't approve unless the standing permission is on.
- **The words are checked.** Code holds the limits, three to five hashtags, no links or @ names, and no number the video never says. The [post check](#the-post-check) reads the rest.
- **The right account.** Each upload first asks the platform which account it is signed in to.
- **One post per story and platform.** Sending is claimed on disk before any upload. A new version waits until the old post is deleted and `status --all` has seen that.
- **AI label.** On for TikTok, which [requires a label](https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content) on realistic AI audio. Off for YouTube, which [asks about realistic altered scenes and people](https://support.google.com/youtube/answer/14328491?hl=en). Neither page names an AI narrator, so this is a judgement. Change `ai_label` in `post.json` before approving.

## When something goes wrong

| State | Meaning and next step |
| --- | --- |
| `draft`, `queued`, `published` | Private, scheduled or live. |
| `failed` | The platform said no and nothing was posted. Fix the reason shown and send again. |
| `uncertain` | The connection dropped and the result is unknown. YouTube resumes the same upload, which can only make one video. For TikTok, Scout looks for a post carrying the same file. If neither settles it, check the platform by hand, then use `send --live --resend`. |
| `manual_required` | YouTube rejected or couldn't process the file. Open YouTube Studio. |
| `cancelled` | The post is gone from the platform, so a new version can go out. |

**Buffer counts every request.** Its [free plan](https://developers.buffer.com/guides/api-limits.html) allows 150 in 15 minutes, 600 in 24 hours and 1,000 per channel in 30 days, across all keys. A new TikTok post takes about four: one for the account, one for the post and one or two to see it go live. Twenty a day would need about 2,400 in 30 days, so the free plan covers about eight a day. `status` asks once for each post that isn't confirmed yet. Until 31 December 2026 it asked about every TikTok post ever sent, 25 a run, and that used up the 30-day limit. Buffer said to try again on 28 January 2027. Until then `send` can't reach TikTok and says "Buffer's limit is used up". A new version of a live TikTok post needs `status --all` first. To see whether a post went live, open the account's public TikTok page.

`status` also reports a video blocked in some countries, which usually means a copyright claim. YouTube blocks a Short over one minute [worldwide](https://support.google.com/youtube/answer/15424877?hl=en) if it has a claim. Film and TV cuts for YouTube stay under 60 seconds, so that rule doesn't reach them. An [animated story](02-studio.md#fully-animated-episodes) runs over a minute on YouTube too. If one ever gets a claim, even a mistaken one on its music, YouTube blocks it until the claim is settled. `./publisher status` shows that.

## Files

| File | Job |
| --- | --- |
| `distribution/publisher.md` | The agent's instructions. Edit these to change the style. |
| `distribution/reviewer.md`, `distribution/review.py` | The post checker's instructions, its brief and its verdict |
| `distribution/post.py` | The brief, the limits, the manifest and the approval |
| `distribution/deliver.py` | Claims, records and recovery |
| `distribution/youtube.py`, `distribution/tiktok.py` | One module per platform |
| `distribution/accounts.py`, `distribution/wire.py` | Sign-in and Keychain, and one HTTPS request |

Runs, approvals and [delivery records](../CONTRACTS.md#studio-to-distribution) are private, in `.studio/publisher/`. Run `.venv/bin/python -m unittest tests.test_distribution`.

## Not done yet

1. **A smoother manual route for TikTok.** A draft has to be opened in Buffer and added to the queue by hand. The creator wants to improve this later. Posts now skip that step by default, because Buffer shares them straight away.
2. **A deleted TikTok video.** Buffer still calls it sent after it is deleted on TikTok, so its record stays `published` and holds back a new version.
3. **A release panel in the studio**, so approving doesn't need a terminal.
4. **Instagram**, in a later phase. Buffer supports it. It would also reach India, where TikTok is blocked.
5. **Translations on the ten YouTube videos already live.** Editing a live video needs a wider YouTube permission than the sign-in has, so the creator would have to connect again.
6. **A real upload with translations.** The code follows Google's documentation and passes against a pretend YouTube. YouTube's daily cap was full when it was built.
