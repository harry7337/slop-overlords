# Phase 2 · Produce and review one private video

[Build guide](../BUILD.md) · [Shared contracts](../CONTRACTS.md) · [Phase 1 input](01-media.md) · [Phase 3 handoff](03-distribution.md)

**Status — first milestone verified locally.** [Start the studio](../BUILD.md#run-the-local-studio) to edit a private episode. The [Scout viewer](../../scout/web/report.html) remains read-only. Kokoro Heart is the selected narrator. The editor produces landscape drafts and [vertical review cuts](#vertical-editor). Drafts have a [narration tone](#narration-tone) and any scene can carry an [original diagram](#animated-diagrams).

**Goal.** Take one supported idea from the ranked shortlist through two creator reviews. Produce a pair of private, captioned vertical cuts with an approved release package. The creator can replace one shot or rewrite a single line without losing the other scenes.

## First milestone · A working scene editor

This slice runs with local files and no paid services. It supports Scout’s silent Commons imports and [private excerpts](01-media.md#private-clip-imports). The creator can watch the whole draft first and review all clip terms together. Scout eligibility alone cannot clear a use.

### Working editor

- Select **Create draft** on a ready topic. The [importer](../../studio/importer.py) verifies and copies the originals, previews and evidence for available choices. Only verified alternatives for the same shot are selectable. The pilot has one verified source per required shot. The demo includes a swap.
- **Play** plays the saved scenes in sequence with local Kokoro Heart narration. The [story starters](../../studio/story.py) supply original pilot scripts and alternatives, with templates for other shot descriptions. No web search or remote model runs here.
- **Fan theory** is the default. Invent a story, twist or alternate ending. Fan theories and interpretations need no URL, note or verification checkbox. Inspiration can be added under optional notes. Fact and observation modes retain source checks for lines intentionally presented as factual.
- Editing is optional. **Silent clip** isolates the source. Use **Save scene** to change a trim or rewrite a line. **Try another line** offers a creative alternative. Accepting resets the prior line’s citations and clip decision. Discarding preserves the saved line.
- **Review & approve** shows all lines and terms. Existing metadata fills the license, source and credit. The studio suggests a purpose and handling limits. Confirm pending clip uses together only if permitted for all destinations without expiry. Individual terms remain editable under **Clip rights and credit**. Approval binds the resulting revision. Final review of the export remains separate.
- [Review MP4s](../../studio/roughcut.py) use 960 × 540 H.264, 24 fps and mono AAC. Each shot plays its trim and holds the last frame if needed to finish the line. These private previews can be short and have no captions. They are limited to 60 scenes and three minutes. A missing voice or failed encode leaves the silent source available.

### Acceptance criteria

1. Read a selected Scout `report.json` and resolve its library using the [existing contract](../CONTRACTS.md#existing-interface--scout-to-studio). If the pilot files are absent, use synthetic media and receipts in a temporary test directory.
2. Show all ranked topics, including the reasons for blocked ones. Create a draft from `movement` or `orbit`. Copy the selected source records into the draft and verify the original and preview hashes. Keep the Scout report unchanged.
3. Persist an episode with an ordered scene list. Start with a complete editable story. Assign stable scene IDs independent of position. Retain each source’s provenance, trims and rights notes.
4. Show one scene at a time alongside the scene list. Include the line, optional inspiration, selected preview, in and out times, credit, usage decision and available alternatives. Allow line edits, clip swaps and a proposed replacement for the selected scene. Use a deterministic fake generator for this milestone.
5. Let the creator compare a proposed change, accept it or discard it. Save on the server and restore after a refresh. Prevent an older browser tab from overwriting newer changes.
6. Show any factual or footage checks that still need attention. Require explicit confirmation of all clip uses for editorial approval. Record the approved revision. Stop here when the task is limited to this milestone.

**Pass condition.** Open the saved draft in a new session. A changed line survives, the untouched scene retains its ID and source, and an unverified substitute cannot be approved. A blocked topic cannot enter production through the API either.

## Narration tone

**Tone** beside the episode title applies to the whole draft. [The story starters](../../studio/story.py) hold two takes per beat in each tone. Heart reads every tone.

| Tone | How it sounds | Pace |
| --- | --- | --- |
| Storyteller | The original imaginative theory voice | 0.88 |
| Playful | Chatty, a little silly, talks to the viewer | 1.06 |
| Gen Z | Light internet humour, a few phrases per script | 1.15 |

- New drafts start as Playful. A title or shot about grief, abuse, suicide or similar starts as Storyteller. Gen Z is only ever the creator's choice. Drafts saved before tones existed stay as Storyteller.
- Changing the tone rewrites lines Scout supplied and reopens their clip decision. Lines the creator wrote are untouched. Custom subtitles return to automatic because the pace changes. The editor asks first.
- **Try another line** offers the other take in the current tone.
- The pilot shots have hand-written lines. Every other shot uses a template around its description, so scripts for new topics will repeat until [story drafting](#draft-the-selected-story) is built.

## Scheduled production

For [archived footage](01-media.md#on-demand-footage), keep the picker's media list on every Spotter and Crafter command. Local code retrieves only the selected versions and verifies each one. The last extraction releases the temporary download. The review cut, selected clips and project remain editable.

[Four local runs](../local-schedule.md) use fresh contexts. The coordinator invokes Crafter and a separate reviewer for one pair at a time, checking the available budget before the next story. Send a pair to the scheduled publisher only when the latest report on each exact export passes all five checks. Preserve both manual approval paths. A scheduled run cannot accept a picture or story fix.

## Spotter

[The spotter](../../studio/spotter.py) turns a story idea and one local episode or film into the list [Crafter](#crafter) works from. That list holds silent **shots** for the narrator to talk over, and **exchanges**, which are stretches of the original dialogue that play with their own sound and subtitles. The Mac measures cuts, crops, timing and sound. Fresh agents only say what matters and what is in it.

```sh
./spotter "Who left the door open?" --work "Example show" --episode S01E03 --media "/path/to/show" --handoff
./spotter --finish .studio/spotter-runs/<run>
```

- The list suits a video led by its original dialogue, so the agent looks for 6 to 8 exchanges that last a minute or more together. If the ones that match the sound fall short, it is asked once for more. `--sound narration` asks for a narrated video instead, with fewer exchanges and more shots.
- `--near "a line from the scene"` keeps to the few minutes around that line. A film then needs about 2 contact sheets instead of 38, and far less of it leaves the Mac. Repeat it for more scenes.
- `--media` takes a show folder or a private [media list](#films-and-media-lists), which also gives a film its subtitles.

A run has three steps. Each command names a folder. Give a fresh agent only its `prompt.md` and images, save the reply there as `answer.md`, then run `--finish` again. Use a different agent for the last step, because it checks the one before.

| Step | The agent sees | The agent decides | The Mac decides |
| --- | --- | --- | --- |
| `find` | One numbered still per shot, with lengths, dialogue, waits between lines and sudden sounds | The exchanges worth hearing, up to 8, and the shots the story needs | Where every shot starts and ends, and whether each exchange matches the sound |
| `describe` | Each shot, and each part of an exchange, frame by frame under a ruler | What is visible, the part worth using, and the edges of everything it names. A shot carried by one face or thing also gets a tight version, whose id ends in `-close`, or in `-square` when it takes two people or something wider. It also writes out the exact words of each exchange | The crop, or the full frame when no crop holds everything |
| `check` | The exact crop and the full picture, without the story idea | Whether each description, crop and sound moment is right | A wrong description is replaced by the checker's correction, or the shot is left out. A crop that holds for only part of the shot is kept for that part, and one that never holds becomes a square, or the full frame if it was one already |

The last `--finish` writes `shots.json` and `report.md`, which lists every shot left out or changed and why. Then use the list.

```sh
./crafter "Who left the door open?" --shots .studio/spotter-runs/<run>/shots.json --media "/path/to/show" --render
```

- **Cuts.** Two stretches either side of a cut never share a shot. FFmpeg scores every frame change, and a cut is a jump that lasts one frame, so cuts between two dark shots count and a fast arm doesn't. Fast action and flashing lights hide cuts from that score, so the Mac also compares thumbnails of neighbouring frames. When unsure it splits the shot. A take over 12 seconds is split into numbered pieces.
- **Dialogue.** A text subtitle track or an `.srt` beside the episode is used if it covers the whole episode. Blu-ray subtitles are pictures and forced tracks hold only foreign lines, so those episodes are transcribed on this Mac. Expect wrong names. A subtitle file named in a media list then replaces the transcript, once at least eight of its lines match what the Mac heard. It is moved onto the file's own clock. Files scanned from a disc often write "lt's" for "It's", and that is put right.
- **Exchanges.** The agent copies the words from the table. The Mac listens to that stretch and matches them word by word. An exchange is left out if under 70% of its words are heard, or if it skips a line in the middle. Its shots then join the silent ones, so the picture isn't lost.
  - It starts in the quietest moment before its first word, stops once its last word is whole, and lasts 1.5 to 24 seconds.
  - It becomes one part per camera shot, each with its own crop, while the sound runs on unbroken underneath. A part no phone crop holds plays as a square, and only one too wide for that shows the full frame. No part can be dropped from the middle.
  - A crop can't hold two people standing far apart. So in one long shot, the crop can move to the other person when the talk does, like a cut between two close-ups. Each view lasts at least 1.2 seconds.
  - This Mac's word times can be a third of a second early, which would clip the last word. So it listens to the talk again with several places to stop, and keeps the one where that word is whole and a pause follows. It avoids ending on a flash of the next shot, under half a second.
  - Film subtitles often shorten a line. So the describing agent sees both versions, what the subtitles say and what the Mac heard, and writes out what is really said. The Mac checks that against the sound, and keeps the first version if it doesn't match. A mumble nobody catches is written as (mumbles), so the subtitles don't give it away.
  - Subtitles follow the measured words, so a line can start in one shot and finish in the next. A pause ends a line, so nobody reads the punchline before it is said. In a phone crop where they would cover a mouth, that shot gets them at the top instead, if they hide no more than a forehead there. This Mac finds the faces. A label needs the same place, so it shows first, for at least 1.5 seconds.
  - The sound favours the centre channel, where films keep their speech, and evens out whispers and shouts. `gain_db` then brings the usual line level with Heart.
- **Crops.** A full frame is only a strip across a phone: about a third of the screen for TV, and under a quarter for a widescreen film. So the spotter looks for a closer crop as well. A phone crop fills the screen. A square fills 56% of its height and holds nearly twice as much of the picture's width, enough for two people on a staircase.
  - `pan` is set when everything the description names fits the crop at the start, middle and end. The phone crop is tried first, then the square, which adds `square: true`. The describer is told how wide each is for this picture.
  - A `-close` version may let go of lesser things, then of its last moments, because the full version is listed too. A `-square` version does the same inside a square. With no crop that holds for a second, it is left out as a duplicate.
  - In an exchange, a crop slides by up to a quarter of its width when its edge would slice a large face beside the main one. The main face has to be found first, and stays whole.
  - The checker sees the exact crop and has the last word. When a phone crop loses something, a square around the same middle takes its place. The checker doesn't see that square, but QA does.
- **Original sound.** `original_ms` needs something sudden in the sound, no word cut in half, and enough level to sit beside Heart. `gain_db` is measured. The checker must also see an action that carries the moment.
- **Enough to choose from.** A video takes 65 to 90 seconds, so the agent is asked for at least 100 seconds of shots and exchanges. The Mac counts each moment once and leaves out silent shots too short for any line. A smaller first choice is turned down once with its total, in case the scene has more. The report gives the total and calls anything under 80 seconds thin.
- **Speed.** The first idea from a 47 minute episode takes 40 to 80 seconds to set up. The study is kept in `.studio/episodes/`, so the next idea takes about 5.
- **What leaves the Mac.** Small stills, the dialogue and the idea go to the agent, for the whole episode or only the minutes `--near` keeps. Paths, episode codes, clock times, video and audio stay here. To run all three steps through Codex, replace `--handoff` with `--frames`, which is your consent to send the stills. The daily batches [have it already](../local-schedule.md#instructions-for-one-scheduled-run).

**Known limits.** One episode or film at a time. For a comparison, make a list from each and [give Crafter both](#crafter). A slow dissolve between two shots isn't measured, so the describer and checker are told to look for one. Shots under 0.6 seconds are left out, which can lose a very quick blow. If cuts split the action, add the whole run to a copy of the list as one entry and describe each cut. The *Breaking Bad* generator explosion went from a tenth of a second of fire to two seconds that way. Two runs of the same idea pick different shots, so read the report before using the list. Nobody listens to the sound moments. A damaged or half-downloaded file stops with a message.

## Crafter

[Crafter](../../studio/crafter.py) is the creative agent between the [spotter](#spotter) and the [QA reviewer](#ai-quality-assurance). It picks the shots and their order, writes the narration, decides when Heart stops for the original sound, and sets framing, subtitles and marks. Each run is a fresh session that sees only its brief.

```sh
./crafter "Who left the door open?" --shots .studio/shots.json --media "/path/to/show" --render
./crafter "The Emu War" --sources library/stories/emu-war/sources.json --render
./crafter "A silent short about a pigeon and a revolving door"
```

The first makes two TV cuts, the second one animated cut for both platforms, and the third a written pitch.

- **The show leads.** A film or TV cut opens on the show and plays it for at least 5 seconds before Heart speaks. Original dialogue fills about 40 of the first 50 seconds. Heart has about 25 words in the YouTube cut and never more than 30, or 45 on TikTok. Code turns down an answer that breaks this, and a shot list with under 50 seconds of original sound. `--sound narration` lifts the word limit but keeps the opening. The creator chose this on 2 January 2027. Until then every film and TV video opened on Heart, so its effect is still unmeasured.
- **Sound under Heart, a private trial.** Add `--under` to `--render` and the scene we just heard runs on beneath Heart, 12 dB down, from the moment the exchange stopped. Heart sits about 4 dB under the actors. The film's centre channel is left out of that part, so actors don't talk under the narrator, and there is no Scout tune, because two pieces of music would clash. A stereo or mono source separates less cleanly. It is off by default and not used in published videos until the creator has heard a sample and agreed. Editing such a cut in the studio renders it with a tune again.
- **Rules stay with a run.** `run.json` holds the limits a cut was made under, and a correction keeps them along with its first brief. Cuts made before 2 January 2027 can still be corrected.
- **Reused footage.** TikTok keeps [reused clips that add nothing new](https://www.tiktok.com/community-guidelines/en/integrity-authenticity) out of the For You feed. So a cut still needs an angle the scene can't give and its own ending. YouTube [blocks a Short over one minute](https://support.google.com/youtube/answer/15424877) worldwide while it has a copyright claim, and more original sound makes a claim more likely. That is why the YouTube cut stays under 60 seconds.
- **Kind.** `--kind "Old against new"` tells Crafter what sort of video this is. Both choices stay in `run.json`, so results can be compared later.
- **Comparisons.** Repeat `--shots`, one list for each film or episode, and `--media` if they sit in different places. Crafter sees which film each shot is from and can put a short `label` such as "2004 film" at the top of the picture.
- **Direction.** [The initial instructions](../../studio/crafter.md) are plain text. Edit them, or pass another file with `--instructions` to compare directions on the same brief. Each run keeps the instructions it used.
- **Shot list.** [The spotter](#spotter) writes it. [The example](../../examples/crafter_shots.json) shows the format, for a list made by hand. Record `id`, `episode`, `start`, `available_ms` and a `description` of what is visible. Add `original_ms` (up to 6 seconds, from the same start) and `gain_db` to a shot whose own sound is worth hearing. Exchanges need measured words and parts, so let the spotter make those. Crafter can only play sound that is listed here, and it never sees the picture. Mention every cut inside a shot, and check that the crop keeps whatever the description names.
- **What fits.** The brief gives each shot the number of characters Heart has time to say, measured on 527 lines from earlier cuts. Silent shots too short for any line are left out.
- **What leaves the Mac.** The brief carries the topic, instructions, shot descriptions, lengths and crops, or an animated story's public sources. Episode codes, clock times, paths, frames and audio stay here.
- **Checks.** Code rejects an unknown or repeated shot, narration over original sound, an exchange with a new crop or a missing part, a mark outside its shot, a line that outlasts its verified shot, and a cut outside its [length limits](#fully-animated-episodes). It can't tell whether a joke works.
- **Second goes.** When Codex writes an answer the checks turn down, a fresh session gets it back with the reason and how long each line really took. It has up to three goes, so a cut one second too short doesn't end an overnight run. Every brief and answer stays in the run's folder. The spotter does the same. A fault on this Mac, such as a missing film, stops straight away.
- **Files.** Runs go to `.studio/crafter-runs/<run>/` with the brief, answer, script and `cuts/`. They carry no approval.

**Without Codex.** The command uses the Codex CLI and its ChatGPT sign-in. To use another agent, or when Codex is out of quota, add `--handoff`. Give a fresh agent only the `prompt.md` it names, save the reply beside it as `answer.md`, then finish the run. In Claude, use a subagent, because a script started by the Claude app can't use its sign-in.

```sh
./crafter "Who left the door open?" --shots .studio/shots.json --handoff
./crafter --finish .studio/crafter-runs/<run> --media "/path/to/show" --render
```

**After a review.** When the [QA reviewer](#ai-quality-assurance) asks for fixes, send them back. This starts a new run with the same material, the previous answer and the findings. The earlier run stays as it was.

```sh
./crafter --revise .studio/crafter-runs/<run> --review .studio/qa-runs/<youtube review> --review .studio/qa-runs/<tiktok review>
```

Some faults start in the shot list, such as a wrong description, a cut hidden inside a shot or a crop that loses the action. Correct a copy of the list and add `--shots corrected.json`. Crafter is told that the list changed. To add a crop the spotter missed, check it at the start, middle and end first.

It refuses a review of a different file, or one with nothing to fix. Allow one correction, then show the creator what is left.

## Local episode cuts

[The cutter](../../studio/series.py) takes an ordered shot list from Crafter or an editor. Use [these commands](../../README.md#cut-a-local-tv-episode-two-ways) on one show folder. It searches nested folders for a single MKV or MP4 matching each episode code. It does not decide which shot proves a theory. Check frames and choose the in points on the exact local edition.

Keep the JSON under `.studio/`. This abbreviated example shows two rows. Add enough lines to reach the [platform lengths](#fully-animated-episodes).

```json
{
  "title": "Who left the door open?",
  "work": "Example show",
  "tone": "playful",
  "scenes": [
    {"episode": "S01E03", "start": 518.25, "pan": 0.63, "line": "He locks it twice. Watch the cat."},
    {"episode": "S01E03", "start": 522, "pan": null, "extra": true, "line": "She has a key."}
  ]
}
```

- Use up to 60 scenes. Crafter makes at most 24 choices, but an exchange uses a scene for each of its shots. A line with `extra: true` appears only on TikTok. Include at least one shared and one extra scene. `start` is in seconds. A null or omitted `pan` keeps the full frame. A number from 0 to 1 chooses the horizontal crop from left to right. Add `square: true` for a square instead of a phone crop.
- Add `position`, `captions`, `marks` or a `diagram` using the [scene settings](../CONTRACTS.md#local-implementation). Check your punchline with the sound off. A full frame often works better than a tight crop for a handoff.
- **Original sound.** Replace `line` with `original_ms` from 125 to 6000 to hear the show for that beat, such as a fall or a throw. `gain_db` from −18 to 18 evens out its level. Narration and automatic subtitles pause. Only that interval is extracted, as mono, and it is stored apart from the silent clip. In the editor, an empty line plays the sound and a typed line replaces it. At least one shared scene needs narration.
- **Dialogue.** `speech: true` allows up to 25 seconds and uses the clearer speech mix. Give such a scene `captions`, and `says` for the words in the record. `joined: true` means the shot carries straight on from the one before, so both share one take of sound. It has to start on the exact frame where that one stops.
- **Dark shots.** The cutter measures each shot and brightens one that averages under 0.17 on a scale from black at 0 to white at 1. Black stays black, and the lift is capped so grain and blocks don't take over. Normal shots are untouched. The receipt keeps the amount as `lift`, where 1 means none.
- <a id="films-and-media-lists"></a>**Films and media lists.** Shots are found by episode code, which a film doesn't have. A private list under `.studio/library/` gives it one. It holds `title`, `files` from code to path, and optional `subtitles` and `names`. Films in a collection are `S00E01` onwards, in year order. Pass the list as `--media` in place of a folder. The files stay where they are.
- Heart measures the lines first. Each excerpt runs the length of the take rounded up to the next frame. FFmpeg strips all other sound, subtitles, chapters and metadata. A missing or ambiguous file, short shot, size limit or invalid duration stops the pair. The source stays in place.
- The new directory holds a private studio, plus initial MP4 and SRT snapshots for both platforms. Each episode opens directly on a vertical preview. Edits stay within that version. Use the player downloads for revised files. Recheck durations after edits. The creator reviews the script, footage, license and intended use for each version. Final release approval remains separate.
- Ordinary shortlist drafts still have one timeline. [Crafter](#crafter) can choose from a verified shot list. The [spotter](#spotter) finds shots in an episode. The [scheduled handoff](../local-schedule.md) remains a proposal.

## Vertical editor

The editor opens on the saved 9:16 cut. Choose **Framing**, **Subtitles**, **Marks** or **Diagram** to start editing immediately. **Landscape** loads on request. [The renderer](../../studio/vertical.py) works from the verified originals, never the landscape draft.

- **Framing.** **Full shot** keeps the whole frame in a centred panel. **Square crop** fills that panel, just over half the screen. **Portrait crop** fills the screen. Both crops pan horizontally or vertically, and stay fixed for the scene.
- **Subtitles.** Automatic phrases change where speech resumes after a rest in the measured narration. These are estimates, not word timings. Edit text and times, place subtitles at the top or bottom, or choose **Reset to auto**. Each has up to two lines of 30 characters. At the top they start 240 pixels down, below the space the apps use for their own tabs. That figure comes from guides for TikTok ads and hasn't been checked on a phone. Over a diagram they sit higher, because the drawing needs the room.
- **Marks.** Rings and arrows move in a straight line between two points and fade in and out. Tap the picture to place each end. A scene holds up to 12, one at a time, within its footage.
- **Label.** A cut from Crafter can carry up to 24 characters at the top, such as "2004 film". On a full shot it replaces the title. The editor shows it but can't change it yet.
- **Diagram.** An optional [animated drawing](#animated-diagrams) covers the picture for part of the scene.
- **Preview.** **Scene layout** is a silent positioning guide. **Saved cut** is the encoded 1080 × 1920 video with narration. Judge timing and detail there. Download the MP4 or SRT from the same window.
- **Long narration.** The last frame holds over a gap of up to 0.2 seconds. A longer gap shows a labelled commentary card so a frozen frame is never presented as footage. A diagram can fill that time instead.
- **Resets.** A new line or trim length returns that scene to automatic subtitles. A new trim or clip removes its marks. A new clip also resets the crop. The editor asks first.
- **Approval.** Every saved edit creates a revision and needs fresh editorial approval. Changing the framing, crop or marks also reopens the clip’s rights decision.

Cuts can have 60 scenes and last three minutes. They are review files, with no final approval or release record. Subtitles use Arial from macOS, so a cloud render needs a bundled font.

### Animated diagrams

[The diagram module](../../studio/diagram.py) draws a theory with labels and shapes. It needs no extra packages. [The editor guide](../../studio/web/diagram.js) repeats the same layout and motion in the browser.

| Kind | Use it for | Contents |
| --- | --- | --- |
| Map | Who was where, who moved, what they could see | 1–8 people, objects or places. Each can travel in a straight line and leave a dotted trail. |
| Timeline | A time jump, a missing moment or an order of events | 2–6 moments that appear one at a time |

- **Start.** A new diagram fills the time after the footage ends, or the last 60% of the scene. A map suggests names from the middle of the narration's sentences.
- **Honesty.** Every diagram carries an **ILLUSTRATION** tag. At least one second of the real shot stays visible, or half of a shorter shot. A diagram never counts as footage, so a missing required shot still blocks the topic.
- **Timing.** Saved times stretch with the scene when a line, trim or tone changes. If no room is left, the footage shows instead and the editor says so. Check the sync again after any change.
- **Layout.** Labels travel with their piece and can cross another one. Scrub through the whole path before saving.
- **Approval.** A changed diagram needs fresh editorial approval. The clip's rights decision stays, since the footage is unchanged.

## Music

Every new cut, from film, TV or animation, has a quiet tune underneath. [The composer](../../studio/tunes.py) writes and plays each one in code, with no recordings or samples, so all of it is Scout's own. [The mixer](../../studio/music.py) puts it under the finished narration.

| `music` | Sounds like |
| --- | --- |
| `sneak` | Tiptoeing pizzicato, clarinet and finger snaps |
| `hop` | Bouncy ukulele, marimba, whistling and claps |
| `caper` | Swinging heist jazz with walking bass, brushes and muted trumpet |
| `march` | Mock-heroic brass, piccolo, tuba and snare |
| `ticking` | A tense pulse with clock ticks, low plucks and bells |
| `tender` | A warm, wistful waltz on soft piano, guitar and music box |
| `chase` | A galloping polka on xylophone, clarinet and accordion |
| `strut` | A funky strut with plucky keys, claps and a cocky bass |

- **Choosing.** Put `"music": "caper"` at the top level of a script or shot list. Crafter sees the list and the last mood used. Without the key, Scout picks from the moods that suit the tone, avoiding the one in the newest other cut. Only a heavy title gets `tender` by default. An unknown mood stops the run before any speech or video.
- **Variety.** The story's title sets the key, tempo, chords, tune and players, so two stories in one mood differ. Both cuts of a story share a tune, fitted to each length. The same script and mood always give the same sound. A tune opens lightly, changes, drops to a few notes and comes back bigger.
- **Around the voice.** It sits 11.5 dB under the narration, measured as a phone plays it. `UNDER_DB` in `studio/music.py` sets that. It fades out before original sound, stays silent through it and returns on a beat. It also stops for a third of a second before the last line, and the last chord lands as the voice ends.
- **Needs.** The local voice environment, which has NumPy. The rough 16:9 preview has no music. `library/music/animation.wav` has no recorded origin and is no longer used.

## Fully animated episodes

[The animator](../../studio/animate.py) turns one story file into one private cut for both YouTube and TikTok. No footage is involved. [The Pig War](../../examples/pig_war.json) is the worked example.

```sh
.venv/bin/python -m studio.animate examples/pig_war.json
```

| Story | YouTube | TikTok |
| --- | --- | --- |
| Animated | 65–90 seconds, aim near 70 | The same file |
| Film or TV | 20–59 seconds, because a claim blocks a longer Short | 65–90 seconds, with a new beat |

- **One cut.** The creator chose this on 30 December 2026. YouTube [takes Shorts up to three minutes](https://support.google.com/youtube/answer/15424877?hl=en) and blocks one over a minute only while it has a copyright claim. Animation uses no footage, and its music is Scout's own. The cut is drawn once and saved as `youtube.mp4` and `tiktok.mp4`, byte for byte the same, so one QA review covers both.
- **Story file.** Each scene has a line, a `basis` saying what supports it, a stage and items. A length outside the limits stops the render. A story written before the change can hold a different line or item for one platform. It still makes two cuts, like The Pig War.
- **Stages.** A turning globe, a sea chart, a field or shore, a two-lane road seen from its side, a room, or a sunburst.
- **Items.** Seventeen costumed figures, a figure in the colours of 17 more countries, a pig, an emu, sailing ships, a modern patrol ship, a trawler with a net, a net-cutting hook, a thrown axe, a submarine, a gramophone, snowy mountains, a truck, a train on two tracks, traffic lights, guns, tents, flags, crops, speech bubbles, counters, route lines, labels, and pins that stay on their place as the globe turns. Figures blink, bob, change mood and talk.
- **Timing.** An item appears on a phrase from the line, such as `"at": "two channels"`. The time comes from the measured subtitles, so it's close but not word-exact. A phrase missing from the line is an error.
- **Sound.** Heart narration, small effects made in code, and one loudness pass towards −14 LUFS. Heart says years in pairs, such as "eighteen fifty-nine", and large numbers and money in full.
- **Music.** The same tunes as [film and TV cuts](#music). An optional top-level `music` in the story file names the mood.
- **Map accuracy.** The world outline is hand-placed and simplified, with no borders. Local charts are invented plans marked **NOT TO SCALE**.

The [Whisky War example](../../examples/whisky_war.json) uses a running visual joke. It is an older story with two cuts, and the longer one spends time on the island and its history.

Files go to `library/animations/<story>/` as MP4 and SRT. They carry no approval. Text uses Arial and Arial Rounded from macOS, so a cloud render needs bundled fonts. A story made this way from the command line stays outside the studio. Use the steps below for one the studio can open.

### From a topic to an approved script

Open the studio and choose **Animated stories**.

1. **Collect sources.** Type a topic and add any links. Scout tries the matching Wikipedia article and requires every supplied public page (up to four). With working links, it can continue without Wikipedia and records the reason in the source notes. The command line prints that warning. Scout keeps the evidence as numbered sentences in the private folder `library/stories/<story>/`. It writes `brief.md`, which holds [the writing guide](../../studio/story_guide.md) and those sentences.
2. **Write.** Choose **Copy request** and paste it into a Claude chat for this project. The writer saves `script.json`, citing sentence numbers for every line. Nothing in the studio calls a model, so there is no charge from Scout. [The Emu War script](../../examples/emu_war_script.json) is the worked example.
3. **Check.** `studio.draft build` refuses a number, name or quotation that isn't in the cited sentences, unless a note explains it. It lays out the scenes, measures the cut against its limits and looks for lettering that covers a face or leaves the frame.
4. **Review.** Each line sits beside its pictures, its sources and any points to check. Edit a line and Scout speaks it again and rechecks it. An empty line drops the scene.
5. **Approve.** **Make review cut** draws the video. **Approve script and scenes** records approval of that exact version. Any edit clears it.

| File | Job |
| --- | --- |
| [sources.py](../../studio/sources.py) | Reads pages and splits them into sentences |
| [draft.py](../../studio/draft.py) | Checks, versions, edits and approval |
| [shots.py](../../studio/shots.py) | Turns "emu, right, shocked" into positions, and finds crowded pictures |
| `studio/web/story.*` | The review screen |

**What the checks can't do.** They compare words and numbers, not meaning. The first script passed them and an independent reader still found seven claims that were loosely worded or out of order. Read each line against its sources before approving. Approval covers the script and scenes only. Final approval of the finished file is not built.

**Why the on-device model doesn't write.** Apple's model refused every fact in one test and invented events in another. The writer can be swapped later, because everything after `script.json` stays the same.

## Suggested ownership

Keep new work in `studio/` and `tests/test_studio*.py`. These names are proposals. Preserve the existing Scout CLI, static report and cloud batch entry point.

| Component | Responsibility |
| --- | --- |
| `studio/importer.py` | Validate library paths and receipts, preserve evidence and turn a supported topic into a draft. |
| `studio/store.py` | Store revisions, approvals, immutable render records and job attempts. Start with SQLite and private files for local use. |
| `studio/web/` | Private shortlist, scene editor, final player and destination previews. Keep credentials out of the browser. |
| `studio/research.py` | Suggest topic briefs, gather evidence, draft original narration and regenerate one selected scene. |
| `studio/media.py` | Generate and reuse phrase audio, captions and the timing map. Verify the exported file. |
| `studio/jobs.py` | Start one job per approved revision and step. Save progress, handle retries and exit while awaiting review. |
| `studio/release.py` | Build the immutable release manifest, validate the exact approval and expose it to Phase 3. |

## Proposed pilot · Vertical composition

[The Second Look](../../examples/eye_trace/README.md) demonstrates a private vertical edit using higher-resolution Lumière transfers, local Heart narration, burned-in captions, an editable SRT and an original animated diagram. The sample uses fixed timings and positions. Framing, subtitles, rings, arrows and [simple diagrams](#animated-diagrams) now work for any episode in the [vertical editor](#vertical-editor). Illustrated scenes like the sample’s running dog remain hand-made. Keep the [permitted excerpt workflow](01-media.md#private-clip-imports) separate.

**Independent review.** Give each sample to a separate QA agent using the [visual review brief](../visual-qa.md). Have the reviewer decide which details need help and whether a clean replay, an arrow, a ring or an animated explanation works best. Recheck the encoded result after changes. The reviewer cannot grant either creator approval.

1. **Show the evidence.** Use the verified original for any shot the viewer needs to inspect. Render directly to a 1080 × 1920 canvas. Never feed the 960 × 540 draft into production. Give the creator a phone-size preview of the actual composition, including captions.
2. **Choose the framing per shot.** Measure the active picture after removing black bars and applying a permitted crop. A 1920 × 1080 shot leaves about 608 × 1080 pixels in a full-height portrait crop. Prefer the full shot in a 1080 × 608 panel with captions and a diagram in the remaining space. For full bleed, aim for at least 1080 × 1920 usable pixels after cropping. Check that faces, gestures and clues stay visible throughout. Flag soft or cramped shots for replacement.
3. **Animate the explanation.** For a theory, time jump or gap between clips, animate original shapes, labels and paths locally with FFmpeg. For example, after a permitted shot of a table, show a top-down seating plan and illuminate an empty seat in sync with the narration. Time it to the spoken line. Avoid looping footage, freezing the last frame or presenting an imagined event as filmed evidence.
4. **Keep missing evidence visible.** A theory may use an original illustration. A claim about a particular glance still requires the matching shot. Keep `docking` and `gus` blocked until the required material is available. A new idea that can stand on its own gets its own brief. Preserve creator review of the script, framing, illustration and rights, followed by final review of the exact export.

**Pass condition.** With identical speech and captions, compare the full shot and the crop on a phone. Verify that the important detail survives, the graphic is legible and the transition lands on the intended words. Test a missing mandatory shot and a changed graphic after approval. Both must stop production. Record visual preference separately from any future retention measurements.

## Selected narrator · Kokoro Heart

The creator selected [Kokoro Heart](https://huggingface.co/hexgrad/Kokoro-82M) after a matched-level comparison. The [local worker](../../studio/heart.py) uses the full v1.0 model, American English `af_heart`, speed 0.88 and 300 ms pauses between passages. It loads once per uncached draft, splits long lines at sentence or word boundaries and measures the output with pauses included. Speech stays on the local CPU at $0 in provider charges. See [voice setup](../../README.md#local-voice-setup).

Use Heart for the vertical pilot and planned production narration. Review names, emphasis and joins on a complete cut. Keep each platform’s approved take. The following alternatives remain research only.

| Candidate | What to test | Provider cost for 30 videos |
| --- | --- | --- |
| [Qwen3-TTS 1.7B CustomVoice](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) | If the delivery still sounds flat, test Ryan or Aiden with spoken-style directions. Measure memory and speed on the Mac. | $0 locally, untested |
| [Chirp 3 HD](https://docs.cloud.google.com/text-to-speech/docs/chirp3-hd) | Compare Charon and Kore if cloud processing is approved. | $0 within the first million characters per month. Billing required. |
| [Gemini 2.5 Flash TTS](https://docs.cloud.google.com/text-to-speech/docs/gemini-tts) | Try directing the pace and tone in plain language. Check model availability before adoption. Google lists retirement on 15 June 2027. | About $0.49–0.68 for audio plus text input |

The [Google Cloud rates](https://cloud.google.com/text-to-speech/pricing) assume one take per episode for 32.5–45 minutes per month. Flash audio uses 25 tokens per second at $10 per million. For Chirp, budget roughly 30,000–45,000 characters at 1,000–1,500 per script. Rerenders and other account usage count. Check the shared budget and processing permissions before sending any text. Keep private drafts local.

## Second milestone · Prepare a story for review

### Ideas picker

**Working locally.** [The ideas picker](../../studio/ideas.py) decides what to make next and what kind of video it should be. It looks at how our own posts did and at which films and shows are popular, shares out the next five stories, and asks a fresh agent for two ideas for each.

```sh
./picker --look                          # only show what is working and what is popular
./picker --handoff                       # write the brief for a fresh agent
./picker --finish .studio/ideas/<run>    # check the answer and print the commands to make each idea
./picker --footage "/path/to/films"      # add a folder of films and shows, once
```

Without `--handoff` it asks Codex. The commands in its report go the same way, through Codex with `--frames` or to fresh agents with `--handoff`. `--animated` asks only for ideas that need no footage. An idea in a film's place is then an original drawing about that film.

| Places | Go to |
| --- | --- |
| Three | The titles behind YouTube's five most-watched posts of the last seven days, in proportion |
| One | The title behind TikTok's most-watched post |
| One | The most popular title with footage here that we've posted least this week |

So the mix moves a little each time the results do, and always tries something new. The order keeps a mix even if a batch stops early.

- **What's popular.** Wikipedia page views a day for each title, against its usual level over the four weeks before. The brief also lists popular titles we have no footage of, viewer questions, and the most-watched Shorts about each title this week.
- **Kinds of video.** [The instructions](../../studio/ideas.md) hold a menu, such as one scene played nearly whole, old against new, a hidden detail, a character on trial or a countdown. The agent can invent others. Every film and TV idea lets the original dialogue lead, and names the line or sound it opens on. The agent looks first for scenes people remember or that carry real feeling. The brief also says whether each of our posts opened on the show or on the narrator, so results can show which holds up.
- **Checks.** Code refuses an idea that repeats any story from the last 14 days, uses an episode we don't have, or lands in the wrong place. A quote that isn't in the film's subtitles is flagged. An idea that needs missing footage stays in the report without commands.
- **Unfinished downloads.** A download shows its full size from the start. So the picker looks inside each file at 64 places and leaves out any with gaps. The report says how many were left out. If the footage folder can't be opened at all, it goes by what was there last time.
- **YouTube's numbers.** Its [developer policy](https://developers.google.com/youtube/terms/developer-policies) doesn't let a tool turn its counts into scores, ratios or totals. So the picker only puts our posts in YouTube's own order, and works out popularity from Wikipedia alone. YouTube's numbers are deleted after 30 days.
- **What leaves the Mac.** The titles and view counts of our posts, the names of films and episodes here, and public lists. Paths, account details and post IDs stay out.

**Known limits.** Seven days of a few posts is thin evidence, and older posts have had longer to collect views. Buffer passes on TikTok's numbers about once a day, and a 0 there can mean "not reported", so it is shown as no number. Quotes can only be checked where a show has subtitles on disk. The names of Shorts are other people's words, so treat them as evidence.

### AI topic picker

This earlier picker works from viewer questions alone, on this Mac. The [ideas picker](#ideas-picker) now leads the daily runs, and this one is the fallback.

An empty result reports how many questions were skipped for each reason, including missing model replies, plus any feed warnings. If all model replies are missing, check the execution environment before assessing story quality. A previous successful report remains in place.

**Working locally.** [The picker](../../studio/picker.py) runs on request on a Mac with Apple Intelligence. It costs nothing and sends no scripts, drafts or history anywhere. Original AI theories remain proposed.

```sh
.venv/bin/python -m studio.picker --ideas examples/pilot.json
.venv/bin/python -m studio library/picks/report.json --open --port 0
```

Results go to the ignored `library/picks/` directory. Verified films in `library/` are copied in, and the original report stays unchanged. Use `--download` to let Scout import new qualifying films, `--offline` to replay saved questions, and `--sample examples/topic_picker.json --output <new directory>` to see the screen without the model or network.

1. **Collect.** [Viewer questions](../../studio/questions.py) come from Movies & TV Stack Exchange: the last seven days, plus ten older favourites that rotate daily. Creator ideas use the [Scout brief format](../../examples/pilot.json), so exact footage searches survive. [Headlines](../../studio/headlines.py) only mark an idea as timely. They rarely name a moment and never become ideas.
2. **Keep real moments.** The [on-device model](../../studio/TopicModel.swift) names the shot and an opening question. Code then checks that the evidence follows the viewer's wording and that the shot and question use the viewer's details. An invented detail falls back to the viewer's words. A question without a visible moment is left out. Adult content is excluded by the model and by a separate word check. Copyright is never a penalty.
3. **Compare in pairs.** Every idea gets a few comparisons, then the shortlist is compared pair by pair in both orders. A choice that flips with the order counts as a tie. Do not return to 1–10 scores. In testing, all 12 scored ideas received the same total, including gibberish.
4. **Avoid repeats.** For 14 days, skip an angle that was drafted or was the best ready pick. A viewer question gets one turn as the top pick. A blocked creator idea stays on the list until its footage arrives.
5. **Check footage.** Scout receives the shortlist in rank order. The screen shows the editorial pick, the best ready pick and every idea left out with its reason. Creator ideas always reach Scout.

**Known limits.** The model declines some ordinary questions about violence. Movies & TV Stack Exchange gets about one new question a day, so older favourites carry quiet weeks. A question search never makes a topic ready, because Scout needs an exact file or matching title. Modern picks typically need a creator-supplied clip. The studio can now attach one to a missing shot.

### Does it find good stories?

[The rating round](../../studio/evaluate.py) replays past days using only questions asked by then. Each day contributes the picker's top three and three others drawn at random from the rest of that day's questions. The creator rates them in a shuffled order at `/rate` without seeing which is which. Both groups show the viewer's original wording.

```sh
.venv/bin/python -m studio.evaluate --days 10
```

Call the picker consistent only if at least 8 of 10 days have a top-three story the creator would make, and its picks beat the random ideas with no more than a 5% chance of luck. Results appear after the last rating, and answers are then fixed. Questions in an unfinished round are held back from the daily picks, and earlier daily picks are left out of new rounds. A new round keeps the old answers. **First result, 28 December 2026.** The creator would make 16 of 30 picks and 14 of 30 random ideas (40% chance of luck). The first-ranked idea did no better than the third. With half of all ideas worth making, about 88% of random sets of three contain a good one, so the 8-of-10 bar says little by itself. Rely on the comparison with random ideas. View counts, age and title length showed no clear pattern. Giving the on-device model examples of the creator's choices didn't help on held-out days: 43% agreement over 48 pairs, against 56% without examples. Chance is 50%.

This measures the creator's taste. Audience evidence needs published videos and Phase 4. View counts and votes on older questions reflect today, not the replayed day.

### Choose a story from your ratings

**Working locally.** Open the report beside the completed rating round. **Stories you’d make** lists the remaining questions you marked **I’d make this** from both groups. Choose one, name a single action to show and select **Add to shortlist**. Scout checks the reference offline. The idea appears separately from the AI ranking and needs a [matching clip](01-media.md#private-clip-imports) before drafting. To change the shot description, detach any attached clip, choose **Return to ratings list** and select the question again.

Selections belong to the current rating round. Save a draft before starting another round to retain direct access from the editor. Saved episodes and ratings are independent. Unfinished rounds never feed this list. This step does not generate a complete script or grant an approval.

### Draft the selected story

**Working for animated stories.** See [from a topic to an approved script](#from-a-topic-to-an-approved-script). The proposals below remain for stories that use footage.

- Propose [Tavily Basic Search](https://docs.tavily.com/documentation/api-credits) for public research and [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/platform/pricing/) for drafting. Start behind interfaces with fake responses and configurable usage limits. Check current allowances before connecting providers.
- Default to imaginative theories about a show, a shot or a character. Original inventions and playful alternate stories are welcome. Public discussions can inspire an original take. Treat attribution as optional context for creative lines. Never manufacture a citation or label invention as verified canon.
- Fill in script, scene choices, proposed usage details, credits and a listenable preview before asking for review. Gather supporting material automatically for deliberately factual lines. Keep the creator free to watch, approve or change just one part.
- Plan a hook, a surprising possibility and a payoff. Match each scene with an eligible visual or an original diagram where appropriate. An illustration cannot stand in for evidence of an actor’s expression.
- Send only material permitted for model processing. Keep private footage and credentials out of research requests. Treat retrieved content as source material. Preserve the creator’s other edits when regenerating a scene.

**Pass condition.** A new theory can reach review without any manual fields. Unsupported factual assertions remain flagged. Removing a required shot prevents approval. Regenerating one section creates a reviewable alternative and leaves the other sections unchanged.

## Third milestone · Narrate, caption and render

1. Recheck the editorial approval against the current narration, evidence, trims and usage decisions. Reject a stale job before calling a paid provider. Estimate usage and record actual consumption.
2. Extend the local Heart worker for production, retaining offline test fixtures. Generate connected thoughts so a visual cut does not force a new sentence or pause. Measure the audio. Cache by text, pronunciation, model version, voice, direction and settings. Check joins after a line edit.
3. Place captions using measured phrase lengths and explicit pauses. Store an editable caption file and a timing map in integer milliseconds. Keep the timeline tied to the exported cut. Never claim word precision from phrase timings.
4. Render the reviewed original excerpts and animations with FFmpeg at 1080 × 1920 using H.264 video, AAC narration and burned-in captions. Use a build with [subtitle support](https://ffmpeg.org/ffmpeg-filters.html#subtitles-1) and a bundled readable font. Verify crop and editing permissions. Use only audio whose use is cleared.
5. Raise the narration to a normal level for the platforms. Local vertical cuts already use a loudness pass. Decode the export, check streams, frame size, duration, caption boundaries and audio sync. If the cut falls outside its platform target, flag it for revision. Never silently truncate the argument or stretch a short clip to fill a gap.
6. Save the private MP4, file digest, caption file, scene timings, costs and source evidence. Failed attempts must leave the last good preview intact.

**Pass condition.** Produce one playable private video. The creator can hear narration and read captions without clipping. The recorded duration matches the export. An unchanged retry reuses approved narration.

### AI quality assurance

**Working locally.** [The QA reviewer](../../studio/qa.py) checks a finished cut in two steps. First this Mac decodes it, listens to it and reads it. Then a fresh agent that didn't make the cut judges the picture and the story, using [its own instructions](../../studio/reviewer.md).

```sh
./qa .studio/crafter-runs/<run> --handoff
./qa --finish .studio/qa-runs/<run>
```

Point it at one MP4 with its SRT, a folder with both cuts, or a Crafter run. An animated story's two files are the same, so it gets one review. Without `--handoff` it asks Codex for the verdict. With it, give a fresh agent only the `prompt.md` it names, save the reply as `answer.md` and finish the run.

| Check | Who | What it catches |
| --- | --- | --- |
| `file` | This Mac | Wrong size or length, bad loudness, a blank picture, a picture stuck for over 2.5 seconds |
| `narration` | This Mac | Subtitled words the voice never says, dead air, original sound that is missing, too quiet or too loud, music that a phone can't play or that crowds the voice |
| `subtitles` | This Mac | Subtitles out of step with the voice, unreadable on screen, over a face or under the app's buttons, and speech with no subtitle |
| `picture` | Reviewer | A shot that doesn't show what the line says, a ring or arrow off its target, a hidden clue |
| `story` | Reviewer | A weak opening, no payoff, a theory told as fact, a line that claims more than the shot shows |

- **Original dialogue.** The show's own lines have subtitles, so they are compared with what this Mac hears too. A mismatch there is a note, because a film's music and shouting mislead the transcriber far more often than Heart does. A late subtitle is still a fix, and so is an early one, unless the voice starts right with it and no other word is heard first. Actors pause after a word, as in "I… am sorry", and the transcriber puts that word after the pause. Each exchange is judged as one take, and its level against Heart's lines only. The reviewer reads the words under `says` and checks that a stranger could follow them.
- **Verdict.** `revise` if anything needs fixing. `incomplete` if a check is missing or the file changed during the review. `pass` only when all five checks passed on this exact file. A `note` is taste or a small slip and doesn't block. A pass approves nothing. The publisher separately checks manual or standing permission.
- **Privacy.** Speech recognition and text reading use the macOS tools on this Mac. The brief for the reviewer holds lines, shot descriptions, subtitles and times. Add `--frames` to include contact sheets of still frames. Without them the picture check stays missing, so the cut can't pass.
- **Files.** Each review keeps `report.md` for people and `report.json` for code in `.studio/qa-runs/<run>/`, with the brief and frames. Earlier reviews stay. See [the record](../CONTRACTS.md#qa-report).
- **Limits.** No one listens by ear. The transcriber mishears names and shouting, which appear as notes. It can't judge tone or whether a word is stressed oddly. The reviewer sees about one frame a second, so a quick flash can slip through. Check one pair at a time. With six cuts at once the text reader gave up, and the subtitle check was reported as missing. Cuts made before 29 December 2026 have no scene list, so their findings give times but no scene. A cut edited in the studio is exported without one too.
- **Needs.** macOS 26 or later, Xcode and the English speech model that macOS already uses for transcription. If one is absent, that check is reported as missing.
- **Reading the subtitles.** macOS has a careful text reader and a plainer one. The careful one can stop working, as it did on 29 December 2026 when a system service got stuck. The plainer one then takes over and the report says so. It misses some good lettering, mostly dark on pale, so any line it can't read goes to the reviewer as an enlarged frame in `subtitles-1.jpg`. Without a reviewer who sees frames, the check stays missing.

Tested on synthetic cuts and on a real cut with four planted faults: a muted sentence, a voice track 0.9 seconds late, a covered subtitle and original sound turned down. All four were found at the right time. Running it on ten earlier cuts also found that subtitles ran up to 1.1 seconds out of step after a number such as 986, which earlier reviews had missed. The timer now allows for how long a number takes to say.

## Fourth milestone · Final review and handoff

Show a player and the exact planned accounts, captions, titles, credits, cover choices, disclosures, visibility and release times for each destination. A reviewer can reject the cut, request changes or approve the displayed package. Use fake destinations until real accounts are authorized.

| Change | Expected result |
| --- | --- |
| Replace one shot after rendering | Keep the narration. Check the replacement terms, renew editorial approval and export a new cut for final review. |
| Rewrite one line so its audio grows by two seconds | Approve the change, regenerate that phrase and shift subsequent timings by two seconds. Recheck total duration and review the new export. |
| Adjust only caption placement | Reuse the editorial decision and audio, render again and require new final approval. |
| Change a destination, caption or release time | Create a new render record for the revision. Reuse the unchanged file and timings. Show the new manifest for final approval. |
| Edit a queued revision | Ask distribution to reconcile the older schedule before sending any replacement. |

Write the [release manifest](../CONTRACTS.md#studio-to-distribution) and store its approval separately. Phase 3 must verify the current approval from trusted state. Finish with a local handoff and no live uploads.

## Cloud target and verification

After the local workflow passes, use a private Cloud Run service for the editor, Firestore for durable revisions, Cloud Storage for media and Cloud Run Jobs for processing. Store server-side credentials separately and issue short-lived preview links. Authenticate the creator and scope each read and write to their library. The existing Phase 1 cloud package does not deploy the studio.

The current picker needs the creator's Mac because its model runs on-device. A cloud schedule needs a different model or a local schedule. A successful render starts QA for that exact file. Each short job loads only its inputs, runs the model and saves its result. The picker can use public text. QA needs private access to frames and audio. Start locally and keep review media inside the private workflow. Record inference and retries against the shared budget. No external QA provider has been selected.

Make jobs resumable by episode, revision and step. Check the expected revision again before saving output. Never run external side effects inside a retried database transaction. Save pending reviews and return so no worker waits for a person. Emit [production events and costs](../CONTRACTS.md#proposed-interface--production-events-and-costs) from the first milestone, including declined ideas and review time.

Run `.venv/bin/python -m unittest discover -v` from the project root. Include automated tests for changed checksums, missing evidence, concurrent edits, stale approvals, changed timing, provider failures, out-of-range duration and duplicate jobs. Exercise the editor and player in a browser at desktop and phone widths.

Record the start command, fixture instructions, actual services used, tests, observed runtime and cost in the [build guide](../BUILD.md). Hand one reproducible test release to Phase 3 with no real account secrets.
