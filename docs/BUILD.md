# Scout build guide

Build a private local workflow for **up to five new stories per batch, four batches daily**. YouTube Shorts gets a cut under 60 seconds and TikTok gets 65–90 seconds, aiming around 70. Instagram Reels waits for a later phase. Manual review remains available. Scheduled releases use the creator’s [standing permission](phases/03-distribution.md#standing-permission) and require two full QA passes.

**Real clips first.** The AI topic picker can consider any non-adult subject, including copyrighted movies, TV shows, YouTube videos and recorded theatre. Look for a moment people will replay, debate or want to see explained. Give ideas equal consideration regardless of public licensing or possible copyright claims. Build around the actual excerpt when one is available. A [fully animated episode](phases/02-studio.md#fully-animated-episodes) needs no footage. Use films and shows from 1990 on. [Starter ideas](episode-ideas.md).

## Where AI fits in the daily run

1. **The [ideas picker](phases/02-studio.md#ideas-picker) finds the story.** It reads how our own posts did and which films and shows are popular, shares out the next five stories, and asks a fresh agent for different kinds of video with the exact scenes. The [local schedule](local-schedule.md) calls it once per batch, for film, TV and animated ideas. The [earlier picker](phases/02-studio.md#ai-topic-picker) is the fallback.
2. **Scout checks the footage.** Keep the most interesting pitch visible even if a shot is missing. Start the narrated draft with the highest-ranked idea that has the required footage. Use cleared footage or source a new animated story.
3. **The [spotter](phases/02-studio.md#spotter) finds the shots and the dialogue, and [Crafter](phases/02-studio.md#crafter) makes the cut.** It chooses the shots, writes the lines and decides when the original sound plays. Some film and TV videos are mostly original dialogue with subtitles, and some are narrated. The studio combines the clips, any animation, Heart narration and subtitles into a private export.
4. **The [QA reviewer](phases/02-studio.md#ai-quality-assurance) checks it.** This Mac measures, listens and reads the subtitles, then a fresh agent judges the picture and story. It flags problems with timestamps and suggests fixes. Check the corrected cut again. Hold either version if a check is missing or a fix remains open.

5. **The [publisher](phases/03-distribution.md) writes the post and uploads it.** An agent writes the title, caption, hashtags and translations for viewers all over the world, and a fresh one [checks them](phases/03-distribution.md#the-post-check). With the applicable approval, plain code uploads to YouTube, and to TikTok through Buffer.

## Current progress

**On-demand footage and Samoa on 1 January 2027.** The creator authorised moving the remaining library to the existing private B2 bucket, with each original removed after verification. The [standalone Python mover](phases/01-media.md#background-migration) started with 131 sources, 255.83 GB. Its one-time follow-up checks open files again after the transfer. The first three uploads passed complete readbacks. One original was open and stayed in place. The other two were removed. All 425 offline tests passed, including the checks that a timing failure stops an edit before any source download. The rest of the transfer is still in progress. Check the private status and any retained items before calling it complete.

All 62 existing versions were checked against their earlier receipts. A real 1.82 GB retrieval passed SHA-256 verification and the Spotter and Crafter resolver calls reused one file. The working copy disappeared on exit. The picker listed 193 sources across five titles after a local removal. Verification covered the shared resolver, not a full new film edit. Separate subtitles, projects, recovery records and billing settings are unchanged.

The creator requested a fresh correction and YouTube publication of Samoa. The 53.433-second [Short](https://www.youtube.com/shorts/I7nKaLNV5hg) uses a pay slip and a flight path in the two affected scenes. Independent finished-frame QA and the post check passed, including four translations. The published digest matches the review. Audio checks ran on the Mac without a human listen. TikTok was left alone.

**One-time export cleanup on 1 January 2027.** The creator asked to publish ready videos and remove local final videos already live on both platforms. The [Howler Short](https://www.youtube.com/shorts/laKoYEXyamY) passed exact YouTube QA and independent post review. The YouTube API confirmed publication. Four TikTok cuts await Buffer capacity. Two are held by scheduled batches and two have checked posts in private publisher runs. Keep the unresolved TikTok delivery separate and do not resend it.

The private cleanup receipts cover 23 stories, 46 delivered MP4s and three identical final copies, totalling 917,565,389 bytes. YouTube status was refreshed. TikTok evidence came from earlier confirmed publications with post IDs, timestamps and links because Buffer was rate limited. The files matched the delivery hashes. Drafts, separate reviews, editable projects, source footage, subtitles and records remain. Scheduled cleanup still only removes caches. Checking whether the export exists before resolving its path stopped 22 missing-file errors in the preview. All 415 tests passed, and the final preview found no eligible files or errors.

**When Buffer is used up, on 31 December 2026.** Buffer's free plan allows 1,000 requests per channel in 30 days, and they ran out that afternoon, mostly on repeated status checks. Without a change, each batch would have stopped after one YouTube upload until 28 January.

- **Batches carry on.** YouTube still gets each story, and the TikTok cut is `held`. Once Buffer has room, each new TikTok post brings the oldest held one with it. If both platforms are full, the batch stops.
- **Fewer requests.** A status check asked about all 25 TikTok posts. It now asks only about unconfirmed ones, and the first real run made one request. A new post takes about four, down from as many as fifteen.
- **Checked.** All 414 tests passed, six of them new. They cover a Buffer that is full before the upload, between the file and the post, and while waiting.
- **Not checked.** No real batch has held a TikTok cut or sent one late. The free plan covers about eight TikTok posts a day, so four full batches need more. Held cuts keep their working files, and the Mac had about 8 GB free.
- **Next.** The creator decides whether to buy requests or a bigger Buffer plan.

**Film and TV videos in the daily batches, on 31 December 2026.** The creator allowed this the evening before. [The run guide](local-schedule.md) now hands every step to fresh agents, as every batch so far has done. One private story then went through Codex's command line, from finding the scenes to QA, to see what breaks with nobody there.

| What broke | Now |
| --- | --- |
| An answer one second too short ended the run | The checks list everything wrong, with measurements, and a fresh session tries again, up to three goes |
| The spotter found 71 seconds of footage and counted some moments twice | Each moment counts once, and a first choice under 100 seconds is turned down. The next run found 113 |
| A line had to fit a shot too short for any line | Those shots stay out of the brief, and the rest say how long a line can be |
| QA turned down both versions, mostly for wide shots shrunk to a strip | [A square crop](phases/02-studio.md#spotter) takes over when a phone crop loses something. It fills 56% of the screen's height, where a widescreen strip fills under a quarter |
| QA called a right subtitle 1.2 seconds early, because an actor paused after the first word | QA allows for that pause in original dialogue |

- **Why a square.** QA had asked for a fix in 17 of 36 film and TV reviews, and in 14 of them something was too small. Of those 19 fixes, 17 were about a full frame.
- **Checked.** All 408 tests passed. The same script rendered again shows both professors on the staircase QA had turned down. The change to subtitles was tried on eight finished cuts and removed only the false alarm.
- **First film story from a batch.** The 10:00 batch picked, cut and reviewed one from *Chamber of Secrets* on this code, about two thirds original dialogue. Its agent asked for squares of three shots. At the first review everything passed except one narrated wide shot, too small in both versions. After one correction YouTube's version passed in full. TikTok's has one story fix left, a narrator's line that gives away the next question. A pair gets one correction, so the batch held both and posted neither. That afternoon the creator asked for a second correction. It cut the line, let Ron ask the question himself and added an unused exchange, and TikTok's version then passed in full.
- **What a film story costs.** About 25 points of Codex's five-hour window and 4 of the week, mostly for describing and checking the shots. The week had 62% left at 11:11 on 31 December and resets on 6 January. After the 10% kept for the creator, that is about 13 film stories.
- **First film pair published by a batch.** Later on 31 December the 10:00 batch put a *Breaking Bad* story on both platforms, after the creator asked it to publish. The two files came from different correction rounds, and each had passed QA in full.
- **Not checked.** The studio opens a square and draws it in the right place, but its live layout stayed blank in a hidden browser pane, as it did before this change.
- **Missed slots.** On 31 December the Mac was asleep at midnight, and for most of the 05:00 batch, which ran out of time with nothing made. A batch needs the lid open and the Mac awake for its four hours.

**Backblaze extension on 30 December 2026.** One additional episode passed beyond the free allowance before the remaining 56 were copied. The private bucket held 62 complete episodes totalling 128.98 GB with zero pending uploads. All 57 new transfers passed local container checks, part checksum comparisons, version and size checks and three sample reads each. All remaining originals stayed in place. All 323 offline tests passed. A full restore and picker integration remain untested. Verify one restore against its saved SHA-256 before changing production.

**Follow what works, kinds of video and original dialogue, on 30 December 2026.** The creator saw the Harry Potter videos take off on YouTube while the animated ones did not. They asked Scout to follow what does well and what is popular, to suggest kinds of video as well as topics, and to make some videos mostly original dialogue with subtitles.

| Asked for | Now |
| --- | --- |
| Follow our own results | [`./picker`](phases/02-studio.md#ideas-picker) reads each post's views first. Of the next five stories, three follow the titles behind YouTube's five most-watched posts of the week, in proportion, and one follows TikTok's leader |
| Find what is popular now | One story goes to the most popular title we have footage of and have posted least. Wikipedia page views measure popularity. Popular titles without footage are listed too |
| Keep changing | Both are read again before every pick, so the mix moves with them |
| Kinds of video, not just topics | Each place gets two ideas of different kinds, such as old against new, one scene nearly whole or a character on trial. Each names the film and a line from the scene |
| More original dialogue | The [spotter](phases/02-studio.md#spotter) finds exchanges worth hearing and times every word. [Crafter](phases/02-studio.md#crafter) can build a cut on them, with narration only to set up, link and land the ending |

- **What the numbers say.** On YouTube the film and TV cuts led and the animated ones had almost no views. On TikTok it was the other way round, though paid promotion may be part of that. TikTok's own page also showed no views on any of that day's seven posts, animated or not, and nothing new on the older ones since late morning. So TikTok may be holding back the whole account, not only the film cuts. It can do that after [repeated posts it won't recommend](https://www.tiktok.com/community-guidelines/en/accounts-features), and reused clips are one kind, so more original dialogue could make it worse there. The creator should look at [Account Check](https://newsroom.tiktok.com/cgupdate?lang=en-ZA) in the app before posting more of it. Harry Potter was also by far the most looked-up title we have, because a new series began on 25 December. The next five places went to Harry Potter, animation, *Breaking Bad*, *Game of Thrones* and Harry Potter.
- **Incomplete files.** 100 of the 185 films and episodes on this Mac are incomplete, though many of them open and look normal. The picker now checks inside every file and leaves those out.
- **Dialogue on real footage.** 168 random conversations from six episodes went through the spotter. About 90% were cut, with every word in the subtitles. The rest were refused for a reason, such as being over 24 seconds or too quiet.
- **Whole last words.** Many of those cuts stopped partway through the last word, because this Mac's word times run up to a third of a second early. The spotter now listens to several places to stop and keeps the best. On 295 sentences it wasn't tuned on, a second speech model heard the last word in 177, up from 166. That model mishears many words by itself, so the change matters more than the totals.
- **Faces at the edge.** A crop placed for one person could slice the face beside them. The spotter now slides it by up to a quarter of its width when that helps. It moved 2 of 33 random dialogue shots with two large faces, and both look better.
- **Subtitles that wait.** This Mac stretches a word over the pause after it, so a countdown went up whole and gave its end away. A pause now ends the line. 24 of 339 random lines had hidden one.
- **Top of the screen.** Subtitles, labels and the title at the top now start 240 pixels down, which should clear the apps' own tabs. Animated stories still draw their date signs higher than that.
- **Sound and picture.** In a private *Prisoner of Azkaban* cut, the original sound matched the film to within 2 ms, the picture to within one frame, and the dialogue was within about 2 dB of Heart. A short comparison of the first and last films kept each film's own sound and showed its year. This work found three faults, all fixed: a second stretch of dialogue reused the first one's sound, the last still of a shot could show the next shot, and subtitles scanned from a disc had a small L for a capital I.
- **Older formats.** One of that day's animations came out identical when rendered again, byte for byte. The narrated Snape video kept the same sound, and its picture now starts each shot on the exact first frame. That removed a one-frame flash of the next shot, which the published version has.
- **Trial video.** A private *Prisoner of Azkaban* pair about Neville's worst fear is 72% original sound, at 48 and 70 seconds. Everything posted before holds 0 to 9%. The first version had a sliced face, subtitles over Neville's mouth, a flash of the wrong shot and a dim handbag. After one correction, fresh reviewers passed both cuts in full, and two more did so again after the last two subtitle changes above. The creator had both posted on 31 December, and nobody has listened to them yet.
- **No blocks so far.** YouTube blocks none of our videos in any country. They hold at most 9% original sound, so a dialogue video is a new test. [`./publisher status`](phases/03-distribution.md) shows any block.
- **Limits.** There is no footage of the new Harry Potter series, so a true old against new needs the creator to supply it. A crop stays still during a shot, except in dialogue, where it can move to the other speaker.
- **Next.** Post a few of each kind, then compare them. An old against new *Harry Potter* idea is ready to continue. Both films are measured, and the spotter's first brief for each is waiting in `.studio/spotter-runs/`.

**Closer crops from widescreen films, on 30 December 2026.** The creator asked for the [spotter](phases/02-studio.md#spotter) to stop dropping usable close crops, after several had to be added by hand for a Harry Potter video. Four things caused it.

| Cause | Now |
| --- | --- |
| A shot was thrown out if its wording differed slightly, such as "Snape's face" for "Snape's pale face" | Words are compared, and a mismatch costs the crop at most |
| The describer was told a crop is a third of the picture. For this film it is 23% | The brief gives the real width |
| One bad half second cost the whole crop | The part that holds is kept, as measured or as the checker says |
| A background detail counted as much as the main subject | A tight version may let go of lesser things |

| Trial on the 42 shots behind the Snape story | Before | After |
| --- | --- | --- |
| Close crops that passed the independent check | 11 | 35 |
| Footage that fills a phone, counting up to 6 seconds a shot | 32 s | 84 s |

The trial used one fresh agent to describe the shots and two to check the 36 crops offered. One failed and five were kept in part. Replaying the answers saved from all nine earlier runs lost no crop. The code found the door, the transformation and the shielded children at nearly the positions chosen by hand. All 323 tests passed.

- **Limits.** The crop still stays fixed during a shot, so a fast mover needs the full frame or a short stretch. The checker sees a frame every half second or so, which makes the stretch ends estimates.
- **Next.** No finished video has used the new list yet. Use it for the next film story and compare the QA notes.

**One shared animated cut, and two Harry Potter stories, on 30 December 2026.** The creator decided that a fully animated story needs only one cut, and asked for Harry Potter on TikTok straight away.

- **One cut.** A script gives each scene one `line`. Scout renders it once at the TikTok length and saves the same file under both names, so one QA review covers both platforms. Older scripts with separate lines still make two cuts. A real script rendered at 87.4 seconds with identical files. YouTube blocks a Short over a minute with an active copyright claim, so avoid adding outside footage or music to these.

| *Prisoner of Azkaban* story | QA | TikTok | YouTube |
| --- | --- | --- | --- |
| The Weasley Twins vs One Rat | Both cuts passed in full, version one | [Live](https://tiktok.com/@cloudxbye5e/video/7725101165494553895) | [Live](https://www.youtube.com/shorts/Is9uYxYAF2A) |
| Snape's Pettiest Lesson | Both cuts passed in full, version three | [Live](https://tiktok.com/@cloudxbye5e/video/7725108715216555297) | [Live](https://www.youtube.com/shorts/L8PeR_AnziM) |

- **Widescreen film needs tighter crops.** A full frame from this film fills under a quarter of the phone screen. Reviewers twice lost track of who was on screen. The spotter had dropped some usable crops over wording or a brief clip at the edge, so crops were checked by eye and added to a corrected copy of the shot list. That fixed the ending.
- **Say it for someone new.** The other fixes were lines that made sense only to fans.
- **Limits in the brief.** One script came back with 28 scenes because the brief never gave the limit of 24. It does now. Timing lines in the real voice before rendering also saved a round.
- **Unverified.** Nobody has watched or listened to either story in full, and no native speaker has read the translations. A copyright claim may still come later.
- **YouTube.** The creator then asked for both there too. They uploaded first time at 14:56, so the channel's daily cap had cleared. Six other cuts are still waiting for later batches.

**The 15:00 batch on 30 December 2026.** The first scheduled batch to finish. It made four original animations. Three passed QA after one correction each and went live on both platforms. The fourth, about the Vasa, was held by QA for its picture and subtitle timing. It also sent the three YouTube cuts left from 29 December, and cleanup freed 46 MB. It stopped with 41% of the five-hour usage left, to stay clear of the reserve. YouTube cuts from the 10:00 batch still wait for the marathon that took 54 years, the French trains and the third pair.

**The 10:00 batch on 30 December 2026, finished by hand.** The creator asked in a Claude chat for that day's missed videos to be made and published. The 10:00 slot was still open, so the work ran inside it with fresh Claude agents through the handoff route. The picker ranked eight film and TV ideas with no footage ready, so all five stories were original animation.

| Story | QA | TikTok | YouTube |
| --- | --- | --- | --- |
| The marathon that took 54 years | Passed in full, version three | [Live](https://tiktok.com/@cloudxbye5e/video/7725070505815870759) | Held by the daily cap |
| The trains too wide for France | Passed in full, version four | [Live](https://tiktok.com/@cloudxbye5e/video/7725073536439749921) | Held by the daily cap |
| Third pair | Passed in full, version seven | Failed. The connection to Buffer dropped during the upload and nothing was posted | Held by the daily cap |
| Fourth pair | Held. YouTube passed, TikTok has a picture fix after version five. The kit draws every person with one skin colour | Not sent | Not sent |
| Fifth pair | Held. The drawing kit can't show its subject clearly | Not sent | Not sent |

- **The batch stopped there.** By the rules a failed delivery ends the slot, so no other post was attempted. Nothing was retried and no record was edited. `./publisher status` confirmed the two live posts. The third failed while the file was uploading, which is before Scout asks Buffer to make a post.
- **What the reviewers caught.** Nearly every fix was in the picture, not the words. Examples are a wrong flag, a label that didn't match its figure and cards that seemed to show two different dates. Drawing stills from the script before rendering caught others early.
- **Voice checks.** The Mac noted that it heard "1,300" as "thirteen" and, once, "50 million" as "five hundred thousand". Transcribing those lines on their own gave the right numbers, and the opening audio matched an earlier cut.
- **Same script, same file.** Rendering an unchanged YouTube cut again gave an identical file.
- **Unverified.** Nobody has watched or listened to these cuts in full, and no native speaker has read the translations.
- **Next.** The creator decides whether to send the third pair's TikTok cut again. Its YouTube cut waits in the held queue. The fourth pair needs skin and hair colours in `studio/toon.py`, and the fifth needs new props.

**Batch diagnosis on 30 December 2026.** Two early attempts reached the guard outside the 45-minute window while the Mac was cycling through sleep. The first active run resumed on request. In the restricted environment the local model returned ten empty replies and both live feeds failed. With access to the model and feeds the picker produced eight ranked ideas and no ready footage. Two original animated pairs were held after one correction each. No uploads. Private evidence and reviews remain in the batch workspace.

The picker now reports aggregate reasons and feed outages. Animation research can use supplied pages during a Wikipedia outage. The writing guide explains label scale. Next, check the next awake run for model replies and timely startup. The guard, permissions and publishing rules are unchanged.

**Backblaze pilot on 29 December 2026.** The creator chose B2 after the comparison below. The [one-off transfer](phases/01-media.md#backblaze-pilot) put five unused files just under 10 GB in the specified private bucket. All 104 part checksums matched. Rechecked the stored versions, lengths, three sample reads per file and full local hashes. With the creator’s explicit approval, removed only those five originals, freeing about 10 GB. B2 is their only known copy. Preserve the private transfer records and access to the account. The key sees only the chosen bucket.

All 312 offline tests passed. Local recovery checks with simulated downloads rejected corrupt and short responses and protected existing files. A complete live restore remains untested. Next, check a full restore against the saved SHA-256 when free download capacity permits. Picker retrieval remains proposed. No change to scheduled runs or cleanup.

**On-demand film and TV footage on 29 December 2026.** The creator wants to move the source library off the Mac. The [sourcing proposal](phases/01-media.md#on-demand-footage) recommends trying a private Hetzner Storage Box for existing files and assessing Find Scene separately for missing scenes. The [lookup](CONTRACTS.md#cloud-source-lookup) would run after ranking. Spotter and the cutter still require local files and hash the whole source repeatedly. No provider was connected, footage transferred or batch behaviour changed. Next, verify the price and permitted uses before testing a single cleared file and a known scene.

**Cleanup after both uploads on 29 December 2026.** The [local cleanup agent](phases/03-distribution.md#cleanup-after-both-uploads) runs after live publishing and before the scheduled disk check. It uses confirmed delivery records and verified local exports. The first pass removed 260 files totalling 364.68 MiB across nine pairs. The other 1,800 files inventoried in the 13 cut folders, publisher runs, deliveries, batches and QA folders were unchanged by digest. Three pairs awaiting YouTube stayed intact. A repeat pass found zero files.

All 312 tests passed. Buffer confirmation during a batch now updates the delivery record. The publisher also uses the creation of the run record to order drafts created in the same second. No new live uploads were needed. Next, verify the first unattended cleanup and monitor disk use. There was about 2.7 GiB free after the pass. Source assets, editable project files and final exports still accumulate.

**Viewers all over the world, on 29 December 2026.** The creator asked for videos to reach everywhere, India especially, and for an agent that checks the hashtags. [How it works](phases/03-distribution.md#viewers-all-over-the-world).

- **Already live.** Nothing was limited to the UK. All ten YouTube videos are public with no country blocks, and their titles, captions and hashtags match what was approved. The captions and hashtags of all 13 TikToks were read on their public pages and match too.
- **India.** TikTok is blocked there, so only YouTube reaches it.
- **New.** YouTube posts carry a title and caption in Hindi, Spanish, Portuguese and Indonesian. A fresh agent checks the words, hashtags and translations, and no post goes out on the standing permission without its pass. `status` reports live words that differ from the approved ones, and names India when it is blocked.
- **The three waiting YouTube cuts** have new posts with translations. The code turned away a temperature the marathon video never gives, and the checker sent back two Cod Wars translations. All three then passed. They are in the queued run folders, with the earlier wording kept as `post.before-reach.json`.
- **Checker's view of the 23 live posts.** It passed 19, with no misspelt or misleading hashtags. It suggested `#DagenH` on both Sweden posts, `#1904Olympics` on the marathon TikTok, and a plainer word than "booze" in the Whisky War's YouTube title. Nothing live was changed.
- **Unverified.** No real upload has carried translations yet, because YouTube's daily cap was full. No person who speaks the four languages has read them. Whether they bring viewers from India isn't known until YouTube's own statistics are read.
- **Next.** Check the first real upload with `./publisher status`. The creator decides whether to bring Instagram Reels forward, which would be a second way into India.

**Daily schedule set up on 29 December 2026.** The device-only Codex automation **Scout daily video batches** targets the existing Mac project. First run due at 00:00 on 30 December, then 05:00, 10:00 and 15:00 London time each day. The [instructions](local-schedule.md) cover fresh sessions, usage checks, duplicate prevention and the separate campaign. The previous five-story allowance stays unchanged. A scheduled permission from 30 December covers up to five pairs per slot, 20 per platform per day including other standing approvals.

All 272 tests passed. The 11 [batch tests](../tests/test_batch.py) use fake platforms. The saved automation, project and times were checked. No setup upload or live delivery test. The Mac had roughly 4 GiB free. At less than 2 GiB the next story waits. Next, check the first unattended run for access to local models, the network and Keychain and compare actual usage with the reserves.

**Seven animated stories for a TikTok campaign, on 29 December 2026.** The creator asked for a batch of animated videos made in parallel and sent to TikTok through Buffer, and will pay for the campaign. Five stories are new. The Emu War and Pig War were made again with the new music. Each goes out only after a full QA pass on the exact file, on the [standing permission](phases/03-distribution.md#standing-permission). The creator agreed to seven posts past that day's five. The limit went back to five straight after each approval.

| Story | TikTok | State | Public, planned |
| --- | --- | --- | --- |
| The Emu War | 87.4 s | Live | 29 December, 17:30 |
| The Pig War | 79.2 s | Live | 29 December, 19:00 |
| The Kettle War | 72.5 s | Live | 29 December, 20:30 |
| The Cod Wars | 76.2 s | Live | 29 December, 22:00 |
| Sweden's switch to driving on the right | 74.3 s | Live | 30 December, 12:30 |
| Liechtenstein's 81 men | 75.6 s | Live | 30 December, 17:00 |
| The 1904 Olympic marathon | 76.6 s | Live | 30 December, 20:00 |

- **All seven went public early.** Buffer published six between 17:01 and 17:03 on 29 December and the marathon at 17:11, not at the planned times. The publisher never edits a post, so the change came from Buffer's side, as it did with two posts earlier that day. Who or what made it isn't known.
- **Most faults were in the drawing kit, not the scripts.** All five new stories came back at least once. A train dragged its rails along, a crowd of seven drew nine, small counters showed the wrong number while they climbed, and a flag on a shirt was mirrored when its owner faced left. Each is fixed in the code with a test, so later stories get the fix.
- **New in the kit.** Place names pinned to the globe, snowy mountains, railway tracks, a doctor, and props including a trawler, net, net cutter, gramophone and milk carton. [The guide](../studio/story_guide.md) lists them for writers.
- **Choose the cover by eye.** Two of the cover times picked from the script alone landed on a weak frame, one showing "0 kettles hurt". Look at the frame before approving.
- **Unverified.** Nobody has listened to or watched these cuts in full. Reviewers saw stills. The creator should watch each one before paying to promote it. TikTok restricts alcohol in ads. The Pig War mentions whisky, and the marathon briefly shows a brown bottle.
- **Checks.** All 278 tests passed. The careful subtitle reader worked again on the last cut without a restart.
- **Next.** The creator chooses which ones to promote. The YouTube cuts are below.

**YouTube versions of the same seven, on 29 December 2026.** The creator then asked for these to go out too. Each needed its own review, because they are different edits.

| Story | YouTube | State | Public, planned |
| --- | --- | --- | --- |
| The Emu War | 56.6 s | Live | 29 December, 18:00 |
| The Kettle War | 48.0 s | Live | 29 December, 20:30 |
| Sweden's switch to driving on the right | 53.9 s | Live | 30 December, 12:30 |
| Liechtenstein's 81 men | 52.5 s | Live | 30 December, 17:00 |
| The Pig War | 56.8 s | Live | 30 December, 15:18 |
| The 1904 Olympic marathon | 54.6 s | Live | 30 December, 15:27 |
| The Cod Wars | 57.9 s | Live | 30 December, 15:35 |

- **Published, not scheduled.** All four were live by 17:46 on 29 December, before their planned times. The creator then asked for YouTube posts to go out published. YouTube is now public as soon as a post is sent, and an agent can't schedule or hold one. The creator then asked for the same on TikTok, so Buffer now shares each post straight away instead of holding it for a set time.
- **When YouTube is full.** The creator chose that a daily batch still posts to TikTok. The YouTube cut is recorded as `held`. The creator then asked for later batches to send these. After each new story YouTube accepts, the guard sends the oldest held cut as well, so a backlog clears one for one. If batches keep making more than YouTube takes, about ten a day so far, it grows instead. Any other YouTube failure still stops the batch before TikTok. The guard also waits up to three minutes for TikTok to take a post, because Buffer answers `sending` at first and the old guard would have stopped the batch there. All 290 tests passed, against pretend services. On 30 December the 15:00 batch used it for real and sent the last three, one after each of its own stories.
- **The channel's daily cap.** YouTube accepted ten uploads between 13:50 and 17:25 and refused the eleventh. The first should drop out of the 24 hours at 13:50 on 30 December. The creator agreed the daily batches should send the three waiting cuts, so they are first in the private queue `batches/2026-12-29-campaign`. One goes out after each new story YouTube accepts. A rehearsal on a copy of the real records, with pretend services and the clock on 30 December, sent all three once each and public. Because new stories keep their places in the daily limit, none can go in the midnight batch, and none go on a day when every batch is full.
- **Effect on the daily batches.** The [batch guard](../distribution/batch.py) sends to YouTube first and stops when it refuses, so TikTok doesn't get that pair either. Batches before 13:50 on 30 December are likely to stop this way. The planned maximum of 20 a day is also above the cap seen here. The creator has to choose what happens then.
- **A wrong detail.** The marathon's hitchhiker called out "Morning!", but the race started at 3 PM. The YouTube cut now says "Afternoon!". The TikTok cut went live with the old word.

**Five stories posted, on 29 December 2026.** The creator asked for music under film and TV cuts, up to five videos that day, and no approval step for now. All ten cuts passed QA in full and went out on the [standing permission](phases/03-distribution.md#standing-permission).

| Story | Tune | YouTube, TikTok | Correction rounds | Public, planned |
| --- | --- | --- | --- | --- |
| The Whisky War, animated | `hop` | 48.5, 68.9 s | None | 14:30 |
| *Stranger Things*, the alphabet wall as a text message | `sneak` | 50.6, 66.0 s | One | 15:45 |
| *The Boys*, Homelander's report card as a dad | `strut` | 49.5, 67.0 s | One | 17:30 |
| *Breaking Bad*, who killed the RV's battery | `sneak` | 53.7, 67.7 s | Two | 19:00 |
| *Prisoner of Azkaban*, the clue 26 minutes early | `caper` | 50.8, 65.4 s | Three | 20:30 |

- **Two TikTok posts went out early.** Buffer had *The Boys* and *Breaking Bad* set for 17:30 and 19:00, then both were moved to 15:01 within a second of each other. The publisher never edits a post, so the change came from Buffer's side. YouTube kept its times.
- **Fresh reviewers were worth it.** All four film and TV pairs came back once with a real fault, such as a light said to blink that didn't. The second Azkaban reviewer doubted "Nobody asks". The film has someone ask "What?" there.
- **Check quoted moments against the dialogue.** The spotter's episode index has every line with its time, so a claim about what is said takes seconds to settle.
- **Dark shots.** Scenes lit by candles were almost black on a phone. The cutter now [brightens them](phases/02-studio.md#local-episode-cuts).
- **Loud moments.** The generator explosion peaked at −0.1 dBFS after encoding. A limiter now leaves headroom.
- **A frame too long.** Lettering could stay on the next shot's first frame. Its times now round down.
- **The careful text reader failed.** A macOS service got stuck, so QA read subtitles with the [plainer reader](phases/02-studio.md#ai-quality-assurance) and passed doubtful lines to the reviewer. A restart should bring the careful one back.
- **Incomplete files.** Some local episode files are incomplete and can't be studied, so their stories wait.

All 261 tests passed. Nobody has listened to the music or watched a cut in full. Any copyright claim would show in YouTube Studio. Stills and dialogue from the episodes went to agents. No provider charges.

**Next.** The creator listens to the tunes and says which suit. Then a smoother manual route from Buffer.

**The *Fly* pair from the checked shot list, on 29 December 2026.** Crafter made a new pair from the spotter's 59 shots, arguing that Jesse is the best parent in *Breaking Bad*. The cuts run 51.6 and 68.3 seconds and play in `library/review-04/index.html`. Each was reviewed by its own fresh agent, with still frames, which the creator allowed for this pair only. The creator then approved the pair, and both are uploaded as private drafts.

| | First version | After one correction |
| --- | --- | --- |
| File, voice | Pass | Pass |
| Subtitles | A false alarm on both | Pass |
| Story | Jesse seemed to drink the drugged coffee himself | Pass |
| Picture | Walt's face too small at the end, the fly out of sight, Jesse's blow missing | One fix, the same on both |

- **Still open.** At 6.2 seconds, "Jesse Pinkman is the best parent in Breaking Bad" plays while Walt walks at the camera. Jesse then appears as a small, dim face in a door window. Both cuts stay on `revise`. The creator accepted this fix and approved the pair as it is.
- **The new list's descriptions held up.** No reviewer traced a fault to a wrong description or an unmentioned cut. One crop did fail: it put the fly on Walt's forehead at the very top of the screen, under where the app's buttons sit.
- **Reviewers aren't fully blind.** Agents started in this folder also load `AGENTS.md`, so they knew earlier *Fly* cuts had been reviewed.
- **The spotter had dropped the best blow.** A cut splits it into 0.4 and 0.5 seconds, both under its minimum. The corrected list, `.studio/crafter/fly-shots-4.json`, puts them back as one 0.9 second beat. It also starts the hand-over later and shows the fly in the full frame.
- **QA mistook the show's name for a subtitle.** A subtitle line reading exactly "Breaking Bad" matched the header, so the tool saw one box from the header to the subtitle and reported a covered face. It now keeps the lettering that sits together, then the lowest. The creator approved the change.

All 242 tests passed, and the four cuts with planted faults are still caught at the same times. Nobody has listened by ear or watched on a phone. No provider charges.

**First real upload.** One private video on YouTube and one draft in Buffer, each sent once. Read back from both platforms, the words match the approval, and YouTube finished processing with no country blocks. Approving now shows any picture or story fix QA left open, asks the creator to accept it, and [records the answer](CONTRACTS.md#studio-to-distribution). All 243 tests passed.

**Next.** The creator watches both drafts, then publishes in YouTube Studio and schedules in Buffer. That will show whether Buffer can reach the TikTok account and whether the footage draws a copyright claim.

**Checked shot lists on 29 December 2026.** [`./spotter`](phases/02-studio.md#spotter) turns a story idea and one local episode into the shot list Crafter works from. The Mac measures every cut, crop and sudden sound. Three fresh agents then find, describe and check the shots. It is the step between the picker and Crafter that was done by hand.

The trial used Breaking Bad's *Fly* and the idea behind the first cut. Fresh agents judged both lists under the same instructions.

| | Made by hand, after its correction | Spotter |
| --- | --- | --- |
| Shots | 25 | 59, from 39 moments |
| Shots with a cut inside | 6, two of them not mentioned | 0 |
| Descriptions judged right | 6 | 57. The other two were corrected |
| Phone crops judged to lose something | 5 of 19 | 5 of 21, all changed to the full frame |

Its 16 remaining crops hold their subject at the start, middle and end. Crafter accepts the list, and its brief holds no path, episode code or clock time.

- **The lists tell the story differently.** Only 9 of the 25 hand-picked moments are in this run. It has the pills going into the mug and the fly on Jesse's shoe, but not Walt hitting the floor. An earlier run of the same idea, `20261229T115243Z-9f9c56de`, has that fall with its sound. The two runs share 19 of about 40 picks.
- **Fast cuts were being missed.** The describer noticed one in the middle of a swing. FFmpeg's score hides cuts behind fast action and flashing lights. The spotter now compares whole pictures too, which split *Fly* in 15 more places. Five are real cuts inside the story, and most of the rest are in the opening and credits. It also found real missed cuts in episodes of *The Boys* and *Stranger Things*.
- **Subtitles in the Breaking Bad files are pictures**, so dialogue comes from on-device speech and has wrong names.

All 241 tests passed. Unverified: nobody listened to the sound moments, and the Codex route is untested. No provider charges.

**Publisher on 29 December 2026.** [`./publisher`](phases/03-distribution.md) takes a finished cut to YouTube and TikTok through APIs, with no browser. An agent writes the words and code does the upload. TikTok's own API turns away tools made for uploading to your own account, so TikTok goes through Buffer's free plan. YouTube stopped locking uploads from unaudited projects to private on 2 November 2026, so its own API now works for a personal tool.

All 25 publisher tests passed against pretend services, covering dropped uploads, lost replies, two workers at once and changes after approval. Twelve deliberate breaks were each caught, two of them only after the tests were tightened. Every Buffer field used is in its published schema. A fresh agent wrote real posts for the *Fly* pair and they passed the checks. The creator connected both accounts on 29 December 2026, YouTube after publishing the Google app out of Testing. Both accounts took a real private upload later that day. No charges.

**Sources for modern footage on 28 December 2026.** The comparison is on the unmerged branch `claude/footage-sources-0e1477` as `da155b9`. No route found supplies chosen shots from current hits for $0–10 a month with clear permission. The creator turned down its advice to start with classics and decides whether to merge it.

**QA reviewer on 29 December 2026.** [`./qa`](phases/02-studio.md#ai-quality-assurance) checks a finished cut on this Mac, then hands the evidence to a fresh reviewer. It measures the file, transcribes the voice, and reads the subtitles off the picture. Four faults planted in a real cut were all caught at the right time. They were a muted sentence, a voice 0.9 seconds late, a covered subtitle and an original sound turned down.

It also found a real fault that earlier reviews had missed. Subtitles ran up to 1.1 seconds out of step around written numbers such as "986 emus". The timing is fixed, and the Emu War, Pig War and Whisky War were rendered again and checked. Older renders of these stories keep the fault until they are made again, including the ones under `library/stories/` and `library/animations/`.

**Music you can hear, on 29 December 2026.** The creator couldn't hear the instrumental under the animated cuts. Most of its energy was below 80 Hz, which a phone can't play, and that bass set the level. On a simulated phone speaker it sat 35 dB under the voice. The animator now takes the bass out first and sets the rest about 17 dB under. In the gaps between lines the music is 12 to 16 dB louder than before, and the voice hasn't moved. All six cuts passed the local checks again. The simulation is a filter, not a real phone. The creator could then hear the music and asked for more, so it now sits about 12 dB under.

QA now reads the level the animator measured, so silent music can't pass again. It also called one subtitle late when the transcriber had put the words in the pause before them. It now checks the sound itself first, and still catches all four planted faults.

**First real run through both agents.** Crafter cut a story from Breaking Bad's *Fly* in a fresh session and chose to play the show's own sound at the fall and the final smack. Two separate reviewers asked for changes. Three of those traced back to the shot list, which had a wrong description, cuts it didn't mention and crops that lost the action. The list was corrected and Crafter made one revision, at 52.4 and 70.7 seconds.

Fresh reviewers passed the story on both, and every local check passed. They still want three picture fixes, and the frames confirm each one:

- "Except he's holding Jesse's ladder" plays mostly over Jesse's back, at 35.0 seconds on YouTube and 45.6 on TikTok. The reviewer suggested the wide ladder shot, but that doesn't show it either. Walt is asleep in a chair with his hand in his lap.
- The crop cuts off the fly when it "lands next to Jesse", at 37.3 seconds on YouTube. The full frame has it.
- Walt's hand is too dark to read at 52.2 seconds on TikTok.

All 200 offline tests passed. The viewing page at `library/review-03/index.html` played all 12 cuts at desktop and phone widths in headless Helium. Nobody has listened by ear or watched on a phone. The Codex route for the reviewer is untested because its quota ran out. No provider charges, approvals or uploads.

Every fix still open in this cut came from describing shots by hand, which is what the spotter now replaces.

**Crafter and the sound mix on 29 December 2026.** [Crafter](phases/02-studio.md#crafter) now makes the edit in a fresh session, from a shot list, an animated story's sources or a bare topic. Two instruction files gave different treatments of the same brief. One independent run chose 11 shots from a synthetic list, placed an original sound beat and rendered 44.0 and 66.5 seconds. Codex then ran out of quota, so a run can also be handed to another agent and finished later. The old file `library/music/animation.wav` has no recorded origin. Don't publish with it unless that is confirmed.

TV cuts can play up to six seconds of the show's own sound at a time. Narration and subtitles pause for it. Animated cuts have a quiet instrumental underneath. Ten cuts in `library/review-02/index.html` use these changes, two TV stories and three animated ones. All measured between −14.9 and −15.9 LUFS with peaks under −1 dBFS, inside their length limits, with no black or frozen stretches. Frames around both original-sound beats showed the full action with subtitles off.

**Animated history on 29 December 2026.** [The Whisky War](../examples/whisky_war.json) adds two private animated cuts of 48.5 and 69.0 seconds. Run `.venv/bin/python -m studio.animate examples/whisky_war.json` to reproduce them locally. Both passed independent review after fixing overlapping labels, the bottle exchange and a mispronunciation in the longer script. Both subtitle files match the script. Audio measured −14.9 and −15.0 LUFS. Checked both versions in the viewing page alongside the TV cuts. Creator review of the humour and timing remains open.

**Local episode cuts and vertical editor on 29 December 2026.** [One private shot list](phases/02-studio.md#local-episode-cuts) now yields two editable drafts from the creator’s episode files. Two TV experiments ran 56.8 and 72.5 seconds, and 53.8 and 68.8 seconds. Files stayed local. FFmpeg decoded each 1080 × 1920 export with Heart narration near −15 LUFS. Independent review caught a bad crop, a misplaced arrow, a reversed bag handoff and a drifting ring. Both revised pairs passed private review. The local viewing page at `library/review-01/index.html` is ignored by Git.

All 169 offline tests passed. Headless Helium at 1440 × 1000 and 390 × 844 verified default portrait playback and editing with synthetic footage. The four real TV cuts played in the local viewing page at desktop and phone widths. Both private studios reopened on a phone-sized viewport. Reviewers checked sampled frames and audio separately. No physical phone, live platform overlay or release workflow was tested. No provider charges. No approval, schedule or upload occurred.

**Next.** Get creator feedback on pacing and humour, then trial [one daily local agent run](local-schedule.md) under supervision. The [spotter](phases/02-studio.md#spotter) now finds exact in points, and Crafter writes each line. Recheck timing after manual edits. The two drafts are independent after creation.

**Automatic story drafting on 28 December 2026.** A topic now becomes a sourced script, staged scenes and two cuts to approve in the studio. See [the steps](phases/02-studio.md#from-a-topic-to-an-approved-script). The script is written by Claude in a chat, not by the studio. The first story, *The time Australia fought the emus*, runs 56.6 and 87.4 seconds. Both cuts measured −15.2 LUFS, with no black frames and no still picture longer than 0.6 seconds.

A separate reviewer asked for changes to both cuts, seven on facts and seven on pictures. All were made and the new frames checked here, without a second independent pass. The checks in code had passed that script, so they don't replace reading it.

Kokoro read 10,000 as "ten, zero zero zero". [Heart](../studio/heart.py) now says large numbers and money properly in every draft. *The Pig War* had the same fault in "2,140 British troops" and was made again, at 56.8 and 79.2 seconds. Older cached previews rebuild on their next play.

All 164 offline tests passed. A browser check at 1360 × 900 and 375 × 812 covered collecting sources, reading evidence, a line with a wrong number and place, approval, a stale version and playback of both cuts. Provider charges were $0. Still open are listening by ear, a phone check, the creator's view of the humour, and how daily scripts get written.

**Fully animated episodes on 28 December 2026.** [The animator](phases/02-studio.md#fully-animated-episodes) turns one story file into a YouTube and a TikTok cut with no footage. The first story, *The Pig War*, runs 56.4 and 78.8 seconds at 1080 × 1920 and 30 fps. Both cuts measured −15.0 LUFS and rendered together in under a minute. A frame check found no black frames and no still picture longer than 0.4 seconds.

A separate reviewer asked for changes to both cuts. Fixed since: a weak first second, a map joke shown on a globe too wide to see it, a static ending, empty stages, overlapping figures, a pig that jumped between scenes, subtitles too low and numbers split across subtitles. The new frames were checked here, without a second independent pass. The figures shown for the August peak come from HistoryLink only, apart from 461 Americans, which the National Park Service also gives.

All 155 offline tests passed. Kokoro read 1859 as a quantity, so [Heart](../studio/heart.py) now says years in pairs for every draft. Older cached previews rebuild on their next play. Provider charges were $0. Still open are the creator's view of the humour, voice and sound effects, a phone check, automatic story drafting and a studio screen for these stories.

**Narration tone and animated diagrams on 28 December 2026.** Drafts now have a [tone](phases/02-studio.md#narration-tone) of Storyteller, Playful or Gen Z that changes the starter lines and the reading pace. The same sentence took 7.1, 6.4 and 6.1 seconds. Any scene can carry a [map or timeline](phases/02-studio.md#animated-diagrams) that moves in the saved 1080 × 1920 cut. Automatic subtitles now follow the actual rests in each take. Across 12 Heart takes, sentence endings that missed their pause fell from 49 of 80 to 1.

A separate reviewer asked for changes to both sample cuts. Fixed since: subtitles out of step with speech, two titles overlapping in a fade, a subtitle touching the plan, a ring behind a label and trail dots inside a figure. The new frames were checked here, without a second independent pass. Not fixed: a moving label can still cross another piece, so check its path. Narration measured −22 LUFS, which the production render should raise. A shot longer than its narration ends in silence.

All 146 offline tests passed, including 3,000 random scene-length changes to saved diagrams. A browser check at 1440 × 1000 and 390 × 844 covered changing the tone, adding, placing, saving and playing a diagram, a rejected blank label and the approval summary. Renders used the ISS footage and Heart in a scratch directory, so saved drafts are unchanged. Provider charges were $0.

Still open are the creator's opinion of the three tones by ear, and a real episode with a diagram timed to its words. Starter lines for new topics are templates and will repeat. Modern footage is being explored separately in `docs/footage-sourcing.md`.

**Vertical editing verified on 28 December 2026.** The private editor now has a **Vertical edit** window with full-shot and portrait framing, automatic or custom subtitles, and rings and arrows that move between two points. It renders the verified originals to a private 1080 × 1920 MP4 with Heart narration and a matching SRT. The landscape draft stays available. See [how it works](phases/02-studio.md#vertical-editor).

All 132 offline tests passed, including real miniature portrait renders. Headless Helium at 1440 × 1000 and 390 × 844 verified framing, subtitle and annotation edits, saving, playback with sound, both downloads and reopening after another scene changed. A 13.3-second cut of *Arrival of a Train* rendered in both framings and its sampled frames were checked. Provider charges were $0.

These checks fixed three faults. A subtitle ending with its scene could stop the editor opening after an earlier scene changed. Narration running up to 0.2 seconds past a shot flashed the background. Untagged low-resolution footage shifted in colour when scaled to HD.

Still open are a creator review of a real episode on a phone, an independent QA pass on an integrated cut, original diagrams in the editor and a bundled font. Subtitles currently use Arial from macOS. No modern or commercial footage was tested. Next, make one full episode and review it.

**Private clips and creator selection verified on 28 December 2026.** All 118 offline tests passed. The four-topic replay still had two ready and two blocked topics with zero bytes transferred. The offline picker sample kept editorial rank separate from coverage. A read-only check of the completed round found all 30 creator choices available. The ratings, original report and picker file were unchanged.

In temporary libraries, headless Helium at 1440 × 1000 and 390 × 844 verified selecting and correcting a rated story, attaching a synthetic silent 1080p clip, reloading, playing the narrated draft with Heart, pending rights, detaching and reopening the draft. No commercial excerpt was tested. Provider charges were $0.

| Phase | Last verified state | Next action |
| --- | --- | --- |
| [1 · Media sourcing](phases/01-media.md) | Working locally. Four pilot topics, three imported silent videos, two topics ready for review. Cloud package prepared, deployment unverified. | [Private imports](phases/01-media.md#private-clip-imports) work locally. Next, match suggested shots to the creator’s local episodes. |
| [2 · Production studio](phases/02-studio.md) | Local editor with prefilled fan theories in three tones, Kokoro Heart narration, optional edits, vertical review cuts with animated diagrams and combined clip rights review. Animated stories from a topic to an approved script. An ideas picker that follows results and popular titles, with the on-device topic picker as its fallback. The spotter, Crafter and the QA reviewer, with one correction round between the last two. Cuts led by the original dialogue. | Compare how dialogue and narrated cuts do. Then build the [production render](phases/02-studio.md#third-milestone--narrate-caption-and-render) and [final approval](phases/02-studio.md#fourth-milestone--final-review-and-handoff). |
| [3 · Distribution](phases/03-distribution.md) | The publisher writes, checks and uploads posts. Posts are live on YouTube, and on TikTok through Buffer. | See what is [not done yet](phases/03-distribution.md#not-done-yet). |
| [4 · Optimisation](phases/04-optimisation.md) | Views and popular titles are read before each pick and steer it. Retention, costs and experiments are planned. | Compare kinds of video once a few of each are posted. Watch time on YouTube needs one more read-only permission. |

**Checked on 28 December 2026.** All 69 offline tests passed. The creator selected Kokoro Heart. Local CPU synthesis at speed 0.88 matched the opening of the full-length audition after adjusting for volume. Two fresh private pilot drafts measured 13.1 and 33.3 seconds, with audible 24 kHz mono AAC. They took about 4 and 10 seconds to build and reused the cached files on replay. The three original videos and Scout clips stay silent. Provider charges were $0. No cloud synthesis ran.

Headless Helium at 1440 × 1000 and 390 × 844 verified unmuted playback, silent clip inspection and regenerated narration after editing a synthetic draft. The review workflow and existing approvals remain unchanged.

**Topic picker on 28 December 2026.** All 109 offline tests passed. Live runs read public viewer questions and headlines, ranked ideas with Apple's on-device model and checked footage at $0. A full run took 41–54 seconds. The earlier 1–10 scoring gave all 12 scored test ideas the same total, so it was replaced with pairwise comparison. In a small trial that chose the stronger idea 23 of 24 times against junk, 8 of 8 between shots from the same work and 11 of 16 against weak headlines. The expected answers were chosen by the agent. A browser check covered the picker at desktop and phone widths, a complete synthetic rating round and a draft from the ready pick. The creator then rated 60 real questions from 10 past days. They would make 30 of them, including 16 of 30 picks and 14 of 30 random ideas. The 40% chance of that gap from luck means the ranking is unproven. Every day had a pick they would make, and so did 8 of 10 random sets. Treat the picker as a source of good ideas for the creator to choose from. At the time of the trial, all 30 lacked verified modern clips. The new private import can fill these gaps when matching files are available.

**Vertical sample on 28 December 2026.** A separate two-film brief imported 145,610,922 bytes of silent footage and replayed offline with zero transferred bytes. The original four-topic library is unchanged. [The Second Look](../examples/eye_trace/README.md) is a private standalone render with 1,724 frames at 1080 × 1920 and 24 fps, 71.84 seconds of local Heart narration including pauses, 36 matched captions, timed arrows and rings, and an illustrated motion sequence. Decoded audio measured −17.3 LUFS and −1.8 dBTP. The [independent review](visual-qa.md) passed the revised cut. All 69 offline tests passed. Provider charges were $0. The review was performed by a separate agent for this sample. Automatic review, editable vertical scenes, creator approvals for this cut and measured retention remain open.

The local pilot includes playable footage from two early films and the ISS. The acting analysis for *Interstellar* and the *Breaking Bad* idea remain blocked because the exact scenes are unavailable. The ISS video supports a separate science angle. It cannot establish what an actor did.

The [pilot input](../examples/pilot.json) ships with the code. The generated `library/` directory is local and ignored. Another checkout can reproduce the pilot using [the Phase 1 instructions](phases/01-media.md) or use synthetic data for offline development. Catalog availability may change.

**Git repository on 29 December 2026.** `main` is pushed to `Harry7337/slop-overlords`, which is public. The creator approved pushing while it is public on 29 December 2026. The commits were checked for media, credentials and personal paths first.

**Finding clips on 28 December 2026.** [Trial notes](clip-discovery.md). Three viewing references found, none with an editable file or checked timecodes. The proposed **Find this shot** action is not built.

## Run the local studio

For the existing rating round, use `.venv/bin/python -m studio library/picks/report.json --open --port 0`. Choose an idea in **Stories you’d make**, describe the shot and select **Add to shortlist**. Choose **+ Add clip** for a missing shot. See [the walkthrough](../README.md#use-an-idea-you-rated).

After [setup](../README.md#run-the-pilot), use an existing report from the project root.

```sh
.venv/bin/python -m studio library/report.json
```

Open the private link printed in the terminal. The server binds to 127.0.0.1 on port 8765. Use `--port 0` for an available port. Each launch generates a fresh access key. Keep the link private and use it again to open another tab. Ctrl+C stops the server. Restart to pick up a replacement report. The default `.studio/` directory retains previous episodes independently of the selected report.

For a one-command launch on an available port, run `.venv/bin/python -m studio --open --port 0`. Open a saved episode or choose **Create draft**, then **Play** on the vertical cut. Narration needs the [one-time Heart setup](../README.md#local-voice-setup) and FFmpeg with AAC and H.264. Restart any pre-Heart server to pick up the new voice. Saved episodes regenerate their review MP4 on first playback without an edit. The source footage stays silent. Theory narration and proposed usage details are prefilled. Edits are optional. Review the terms with **Review & approve** and only confirm if the use is permitted.

For a fully offline demo, install the Python requirements and the local voice first, then run these commands without downloading the pilot. The first command requires a new directory. Reuse the second command to reopen the demo.

```sh
.venv/bin/python -m studio.demo .studio/demo-library
.venv/bin/python -m studio .studio/demo-library/report.json --data .studio/demo-drafts
```

Choose **Create draft** on the screen direction topic. Swap the first shot under **Verified clips**, write a line, save and reload. Check that scene two is unchanged. Choose **Try another line** and compare before accepting or discarding. Try editorial approval only with synthetic evidence in this demo. The links in the fixture are placeholders.

## How to start another window

Open the same project root. Copy the line for the work you want to start. Each prompt assumes the agent will inspect the current files and avoid duplicating finished work.

**Phase 1 maintenance**

> Read AGENTS.md and docs/phases/01-media.md. Verify the pilot in a separate directory. Preserve the difference between downloadable files and reference links. Report any regressions against the four sample topics.

**Phase 2 quality pilot**

> Read AGENTS.md, docs/CONTRACTS.md and docs/phases/02-studio.md. The vertical editor already handles framing, subtitles, rings, arrows, maps and timelines. Build the production render with a bundled font and final approval of that exact file. Verify that mandatory evidence stays required. Assign a separate reviewer using docs/visual-qa.md. Keep both approvals, the existing Commons checks and private drafts intact. Leave paid services and publishing disconnected.

**Phase 2 topic picker improvements**

> Read AGENTS.md, docs/CONTRACTS.md and docs/phases/02-studio.md. Read the finished rating round in library/picks/evaluation.json before changing the picker, and ignore an unfinished one. Test changes with examples/topic_picker.json. Keep pairwise comparison, the invented-detail checks and editorial rank separate from Scout coverage. Preserve manual imports. Leave paid services and publishing disconnected.

**Phase 3 independent work**

> Read AGENTS.md and docs/phases/03-distribution.md. Implement the offline delivery flow using the shared release contract. Simulate three destinations and test retries without creating any live posts.

**Phase 4 independent work**

> Read AGENTS.md and docs/phases/04-optimisation.md. Implement the offline analytics flow. Map sample retention data to scene timings and demonstrate how missing data stays distinct from zero.

## Product decisions

- **Footage first.** Prefer sharp excerpts that retain the key detail on a phone. Use original animation to explain a theory or bridge a gap. Keep claims requiring a missing scene blocked.
- **Story first.** Start with a watchable draft. Invent twists, fan theories and alternate stories freely. Use optional inspiration notes. Reserve source checks for lines presented as factual.
- **Two approvals.** Let the creator edit individual lines, swap clips and regenerate selected scenes. Let the creator hear a local draft voice before approving the script and footage for production. Watch and approve the exact export and destination posts before scheduling.
- **A daily target.** Aim for 30 originals and up to 60 posts in 30 days. Hold a release if required footage, rights, factual support or approval is missing. A proposed reserve of three approved cuts can cover slow days.
- **One budget.** Aim for $0 in a typical month. Allow $5–10 per month if needed across research, narration, media, storage, transfer, compute and distribution combined. Proposed controls alert at $5 and pause new paid work if projected spend would exceed $10. Record actual charges and incomplete estimates separately.
- **Feedback.** Compare retention within each platform. Suggest changes for future scripts and keep the creator in control of edits.
- **Deferred.** Geographic audience targeting belongs in a later conversation. Any territory limits on source rights still apply.

## How the parts fit

| Producer | Output | Consumer |
| --- | --- | --- |
| Ideas picker in Phase 2 | Ideas with a title, kind of video, sound and exact scenes | Spotter, or an animated story |
| AI topic picker in Phase 2, the fallback | Ideas in editorial order with required shots in the Phase 1 brief format | Scout |
| Scout | Ranked report, verified originals, previews and receipts | Studio |
| AI QA agent in Phase 2 | Findings tied to the exact private export | Studio and creator |
| Studio | Approved release, media file, credits and scene timings | Distribution |
| Distribution | One delivery record per platform, including the real platform post ID when known | Analytics |
| Analytics | Views for each post and popular titles. Later, results tied to a version and a proposed experiment | Ideas picker. Later, script review |

The [shared contracts](CONTRACTS.md) define these handoffs. Keep private cuts and remaining originals on the creator’s machine. The [Backblaze pilot](phases/01-media.md#backblaze-pilot) applied only to the five approved files. The [local schedule](local-schedule.md) uses one local trigger with explicit handoffs. The earlier optional cloud design uses Cloud Scheduler for daily work, a private Cloud Run web service, short Cloud Run Jobs, Firestore for state and private Cloud Storage for media. Save state and exit while waiting for an approval. Reconsider Spot only if measured costs justify interruption recovery.

The [existing cloud package](../CLOUD.md) runs the Phase 1 pilot only. The [planning brief](https://chatgpt.com/space/page_dd11cf394b2c81918c2832681df4d15b) and [research notes](https://chatgpt.com/space/page_b2691ab63fc08191b612d8d80d655a51) contain background, channel examples and cost assumptions. The local guides are sufficient if those Pages are unavailable.

## Parallel work and handoff

Proposed ownership keeps changes from separate windows easy to combine. The Phase 1 window owns `scout/` and the current pilot. Other windows can own `studio/`, `distribution/` and `analytics/` respectively, with matching test names. The current packages are `scout/` and `studio/`. Coordinate changes to shared files, dependency lists, cloud packaging and contract fields before merging them.

One integrating window should update the progress table after checking the combined result. Record the date, what passed, which services were simulated or live, and the smallest useful next task. Keep secrets, account IDs and media files out of these notes.
