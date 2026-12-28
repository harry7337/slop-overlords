# Finding the shot behind a suggested idea

**28 December 2026 · Independent sourcing trial.** Three scene searches found three direct viewing references and no new editable files. The existing library supplied one verified 11-second archival excerpt. The [trial brief](../examples/clip_discovery/brief.json) uses Scout’s current format. The links are hand-selected. There is no new automatic downloader or change to the live shortlist.

**Recommendation.** Put a **Find this shot** action beside the missing shot on a selected idea. Start with the work, episode or production, and action visible on screen. Show a direct scene link and a way to attach the matching file. Keep appealing non-adult ideas from films, TV, YouTube and theatre in contention regardless of copyright status or public licensing. Measure how often the creator can actually use the shot.

## Public examples

| Shot to check | Viewing reference | What the editor still needs |
|---|---|---|
| Cooper and Brand reacting during docking | [Paramount Movies · Interstellar](https://www.youtube.com/watch?v=v2H1s9gj5DA) | Check both reactions occur in the same cut. Obtain the matching silent excerpt. |
| Walt reacting when Gus visits the lab | [Breaking Bad · S4 E1, Box Cutter](https://www.youtube.com/watch?v=4opruAIE4l0) | Check the reaction before the confrontation. [Sony Pictures](https://www.sonypicturesstudios.com/filmclipandstilllicensing.php) lists a clip inquiry route. |
| Paapa Essiedu’s eyeline during the soliloquy | [Royal Shakespeare Company · Hamlet, Act 3 Scene 1](https://www.youtube.com/watch?v=--tWffBTyqM) | Check the recording and performance. [RSC clip licensing](https://www.rsc.org.uk/commercial/image-film-licensing/clip-licensing) covers selected productions. Availability for this one is unconfirmed. |
| Workers passing through the factory gates | [The pilot’s existing Commons source](../examples/pilot.json) | Studio imported and verified the cached 10,506,974-byte file with a 00:03–00:14 trim. The creator still judges the shot. |

The public video titles identify leads. Frame accuracy and timecodes for those three videos remain unverified. No private ideas or ratings were sent out, no outreach occurred and no media was downloaded in this trial.

## What worked and what failed

Seven anonymous Wikimedia Commons metadata searches, limited to five results each, produced these outcomes.

| Queries | Result |
|---|---|
| Interstellar 2014 docking scene, Breaking Bad Gus visits lab, Hamlet Globe theatre | Three service-busy responses |
| Three Acrobats | Zero video results |
| The Great Train Robbery 1903 | One 688,473,745-byte candidate, over the pilot’s 40 MB budget and lacking verified silence |
| Arrival of a Train La Ciotat, Roundhay Garden Scene | Two HTTP 429 responses. Testing stopped. |

Five transient failures leave coverage unknown for those searches. Respect provider cooldowns and reuse cached exact file titles. A [Library of Congress stage film](https://www.loc.gov/item/96515575/) also merits a later check via its [item resources](https://www.loc.gov/apis/json-and-yaml/responses/item-and-resource/). This environment received HTTP 403 on the metadata query.

## Proposed implementation

1. **Find a lead.** [Picker pitches](../studio/picker.py) already include search links. A [selection from completed ratings](../studio/store.py) has only a viewer-question reference. Add a scene search link to both paths using the work and shot, leaving private ratings and viewer comments out. For automatic results, try [YouTube search.list](https://developers.google.com/youtube/data/reference/rest/v3/search/list) on demand with a key, `type=video`, `safeSearch=strict`, up to five results and a known channel ID when available. Screen for adult content before showing leads. Check [quota](https://developers.google.com/youtube/data/getting-started) before scaling. The trial used no API key.
2. **Locate the moment.** Save a proposed time range against the exact video ID only after viewing the shot. [YouTube’s player](https://developers.google.com/youtube/player_parameters) may seek to a nearby keyframe. An episode, trailer and excerpt can have different clocks. Verify the in and out frames again on the local source. [Caption downloads](https://developers.google.com/youtube/data/reference/rest/v3/captions/download) require edit access.
3. **Get the file.** Prefer the creator’s local source or a supplied excerpt. For an original channel upload, [YouTube Studio or Takeout](https://support.google.com/youtube/answer/56100/) can retrieve the creator’s own video. For other channels, keep the result as a viewing reference under [YouTube API policies](https://developers.google.com/youtube/terms/developer-policies). Route a separately obtained silent clip through [private import](phases/01-media.md#private-clip-imports) with the source, usage basis, credit and constraints. For archival matches, try Scout’s existing exact Commons file lookup. Keep both creator approvals.
4. **Evaluate.** On the next ten chosen ideas, count direct scene links, visually confirmed moments and verified local excerpts separately. Record elapsed time to a usable shot and the most common reason for missing footage. Keep editorial ranking independent of coverage.

## Replay offline

With the populated pilot library, run from the root. An empty library leaves the archival control blocked too.

```sh
work="$(mktemp -d)"
cp -R library/cache library/receipts library/media "$work/"
.venv/bin/python -m scout run examples/clip_discovery/brief.json --offline --output "$work"
printf '%s\n' "$work/report.html"
```

This replay returned one ready topic, three blocked topics and zero source bytes transferred. The fresh output directory protects the original reports and leaves ratings untouched.
