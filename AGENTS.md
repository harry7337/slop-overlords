# Scout · Working in this repository

Scout is a private production tool for a daily movie and TV analysis channel. Read the [work log](#work-log) for the latest changes and [the build guide](docs/BUILD.md) for current progress, then [the shared contracts](docs/CONTRACTS.md) and the brief for the phase the user requested. These files carry context between chats.

## Standing creator instructions

- Record every creator change to a plan, phase, workflow or creative direction here **before implementation**, including changes during a task. Keep this section current across chats and propagate decisions to the relevant guides, contracts and agent instructions. Keep private examples, media and credentials out of Git.
- **Crafter** is the creative agent after the topic picker. Choose the specific clips, narration, cuts, framing, subtitles, visual emphasis and audio timing. Keep the conversational humour and let an action or reaction land on its own when that works better.
- The daily workflow has three agents in order. The **picker** finds the story, **Crafter** makes the edit and decides when narration gives way to the original sound, and the **QA reviewer** checks the finished cut. The reviewer never edits or approves.
- On 29 December 2026 the creator asked for an agent that uploads each finished video to YouTube and TikTok and writes its title, description and hashtags. Upload through **APIs only, never by driving a browser**. The **publisher** agent runs after QA and only writes the post. Plain code with no model does the upload, so the same approved post always sends the same request. YouTube uses its official API. TikTok goes through Buffer, because TikTok's own API doesn't accept tools made for uploading to your own account. The creator confirmed Buffer the same day.
- On 29 December 2026 the creator watched the new *Fly* pair, chose not to run a second correction round, and approved it for upload with one QA picture fix open. So the creator can accept an open picture or story fix when approving. Approval shows each one, asks, and records the answer. The QA report never changes. Faults the Mac measured, missing checks and newer reviews still block.
- Run creative trials by invoking **Crafter independently**, with a fresh context and its own editable initial instructions. Change those instructions to test creative direction. The main chat coordinates and checks the result without trying out the ideas itself.
- For TV and film, keep narration over most of the cut. Select occasional brief moments from the supplied recording where the original sound carries the joke or story, such as a swing and fall or a throw and landing. Pause narration and its captions for those moments. A cut may need none. Keep the remainder of the show audio out.
- For fully animated stories, add a subtle original instrumental bed by default. It has to be heard on a phone or laptop speaker without overpowering the narration. On 29 December 2026 the creator couldn't hear the first version, and found 16 dB under the voice audible but wanted it louder. It is now 11 dB under. Keep the narration and intentional sound effects clear.
- Commit and push each finished piece as you go, in small logical commits. The creator does not review commits, so tests and the work log are the check. The creator chose on 29 December 2026 to push while the GitHub repository is public. Before each push, check that the commits hold no media, credentials or private material.

## What we are building

**Long-term goal.** Release one original movie, TV or comic history video every day, in two lengths: under 60 seconds for YouTube Shorts and 65–90 seconds for TikTok, aiming around 70. Instagram Reels waits for a later phase. Scout finds a story people want to watch, checks the footage, drafts a narrated cut and learns from the results. The creator approves the script and footage, then the exact finished video and posts. Aim for $0 a month, with $5–10 available if needed.

| Piece | What it does | Status on 29 December 2026 |
| --- | --- | --- |
| Footage sourcing | Finds, verifies and ranks usable clips for each idea | Working locally |
| Private excerpts | Attach a documented silent clip to a missing shot, including a story chosen from completed ratings | Working locally. The separate [episode cutter](studio/series.py) also reads local shows and creates two editable drafts |
| Scene editor | Drafts, narrates and edits an episode up to editorial approval, in a Storyteller, Playful or Gen Z tone | Working locally. Starter lines for new topics are templates |
| AI topic picker | Collects viewer questions and creator ideas, keeps those with a real on-screen moment, ranks them on-device and sends them to Scout | Working locally on request. No schedule yet |
| Topic evaluation | Blind creator ratings of Scout's picks against random ideas, to test whether it consistently finds good stories | First round rated on 28 December 2026. The ideas are good. The ranking is not proven better than random |
| Spotter | Turns a story idea and one local episode into a checked shot list. The Mac measures cuts, crops and sound. Fresh agents find, describe and check the shots | Working locally on request, as a [handoff](docs/phases/02-studio.md#spotter) to fresh agents. The Codex route is untested |
| Crafter | Creative agent that picks the shots, writes the narration, chooses when the original sound plays and saves both cuts | Working locally from the spotter's shot list or animated sources, through Codex or a [handoff](docs/phases/02-studio.md#crafter) to any fresh agent. The first pair from a spotter list is one picture fix short of a full QA pass |
| Vertical editing | Full-shot or portrait framing, editable subtitles, moving rings and arrows for each scene, rendered to a private 1080 × 1920 review cut | Default studio view. Two local TV pairs passed independent private review. Creator review remains open |
| Animated diagrams | Maps and timelines that explain a theory inside a vertical scene | Working locally in the studio. Richer illustration like [The Second Look](examples/eye_trace/README.md) is hand-made |
| Fully animated episodes | Turns a topic into a sourced script, scenes and two cuts for YouTube and TikTok, with an original globe, maps and mini figures | Working locally in the studio up to script approval. Claude writes the script in a chat. Examples include [The Pig War](examples/pig_war.json), [the Emu War](examples/emu_war_script.json) and [the Whisky War](examples/whisky_war.json) |
| Production render and final approval | Exports the finished vertical cut and records approval of that exact file | Planned |
| QA reviewer | Measures, listens to and reads each finished cut on this Mac, then a fresh agent judges the picture and story. Reports time-coded fixes that go back to Crafter | Working locally on request, through Codex or a [handoff](docs/phases/02-studio.md#ai-quality-assurance) |
| Publisher | An agent writes the title, caption and hashtags. Plain code uploads the approved post to YouTube, and to TikTok through Buffer | Working on request. The first pair is uploaded as private drafts. Nothing is public yet. See [how it works](docs/phases/03-distribution.md) |
| Optimisation | Measures retention and cost, then suggests one change at a time | Planned |
| Daily local run | Starts the picker, spotter, Crafter and QA reviewer in order | [Proposed](docs/local-schedule.md). Each step works by hand. The spotter needs an episode chosen for the idea, and sends small stills to its agents. No scheduled task is active |

**Local TV cuts.** See [shot lists and timing](docs/phases/02-studio.md#local-episode-cuts), `studio/series.py` and `tests/test_studio_series.py`. Keep scripts and media private.

**Spotter files.** `./spotter`, `studio/spotter.py`, its instructions `studio/spotter.md` and `tests/test_spotter.py`. It uses `hear` and `level` from `studio/qa.py` and the crop from `studio/vertical.py`. Runs go to `.studio/spotter-runs/` and episode measurements to `.studio/episodes/`.

**Crafter files.** `./crafter`, `studio/crafter.py`, its instructions `studio/crafter.md`, `examples/crafter_shots.json` and `tests/test_crafter.py`. Original sound runs through `studio/series.py`, `studio/roughcut.py` and `studio/vertical.py`. Music is mixed in `studio/animate.py`.

**Publisher files.** `./publisher`, `distribution/`, its instructions `distribution/publisher.md` and `tests/test_distribution.py`. Runs, approvals and delivery records are in `.studio/publisher/`, and keys are in the macOS Keychain. Only the creator runs `connect` and `approve`.

**QA files.** `./qa`, `studio/qa.py`, `studio/Senses.swift`, `studio/reviewer.md` and `tests/test_qa.py`. `studio/agent.py` starts a fresh agent for both Crafter and the reviewer.

**Vertical editing files.** `studio/vertical.py`, `studio/diagram.py`, `studio/web/vertical.js`, `studio/web/diagram.js`, the `.vertical` styles in `studio/web/studio.css`, `tests/test_studio_vertical.py` and `tests/test_studio_diagram.py`. It also uses `portrait` and the `compose` action in `studio/store.py`, and `/api/vertical` in `studio/__main__.py`.

**Creator decisions on 28 December 2026.** Every topic gets both lengths. Fully animated episodes and history topics are welcome, so an idea never has to wait for footage. Use movies and shows from 1990 on. The channel targets several countries. Keep media local. New cuts target YouTube and TikTok. Ordinary shortlist drafts have one timeline. Ideas to start from are in [the episode list](docs/episode-ideas.md).

**Animated episode files.** `studio/toon.py` draws and `studio/animate.py` times and renders. `studio/sources.py`, `studio/shots.py`, `studio/draft.py`, `studio/story_guide.md` and `studio/web/story.*` take a topic to an approved script, through `/api/stories` and `/api/story` in `studio/__main__.py`. Tests are `tests/test_studio_animate.py` and `tests/test_studio_draft.py`. Private stories go to `library/stories/`, and cuts made from the command line to `library/animations/`. To write a requested story, follow its `brief.md`.

**Topic picker files.** `studio/picker.py`, `studio/questions.py`, `studio/headlines.py`, `studio/evaluate.py`, `studio/TopicModel.swift`, `studio/web/rate.*`, `examples/topic_picker.json` and their tests. It also uses the shortlist in `studio/store.py` and `studio/web/studio.js`, and to the routes in `studio/__main__.py`. Check these for recent changes before editing them from another window. Never reveal which ideas in an unfinished `library/picks/evaluation.json` are the picker's, because that spoils the blind test. Update this section when a piece changes status.

| Work area | Brief |
| --- | --- |
| Find, verify and rank footage | [1 · Media sourcing](docs/phases/01-media.md) |
| Research, edit scenes, review and render | [2 · Production studio](docs/phases/02-studio.md) |
| Schedule approved posts and recover failed deliveries | [3 · Distribution](docs/phases/03-distribution.md) |
| Measure retention, costs and editorial experiments | [4 · Optimisation](docs/phases/04-optimisation.md) |

## Work log

Newest first. This is how one chat picks up where another stopped, including when an agent runs out of tokens.

1. **Starting.** Add an **In progress** entry before the first edit. Name the goal and the files.
2. **During long work.** Update the entry at each milestone with what works and what is left.
3. **Finishing or stopping.** Change it to **Done** or **Paused**. Record what changed, how it was checked, what is unverified and the next step. Update the status table above in the same commit.

Keep entries short and factual. Leave out secrets, private ideas and blind-test answers. Keep the ten newest here and move older ones to [current progress](docs/BUILD.md#current-progress).

| Date | Work | State | Result and next step |
| --- | --- | --- | --- |
| 29 Dec 2026 | First upload of the *Fly* pair | Done | The creator approved both cuts with the picture fix at 6.2 seconds left open. Both went up once as private drafts, one on YouTube and one in Buffer for TikTok. Read back from each platform, the words match the approval. YouTube finished processing with no country blocks. Approving now shows an open picture or story fix and records the creator's yes. All 243 tests passed. Unverified: whether Buffer can publish to TikTok, any public post, and any later copyright claim. Next, the creator watches both drafts, then publishes in YouTube Studio and schedules in Buffer. `./publisher status` then shows the result. |
| 29 Dec 2026 | *Fly* pair from the checked shot list | Done | New 51.6 and 68.3 second cuts, in `library/review-04/index.html`. After one correction round, file, voice, subtitles and story pass on both. Each is still `revise` for the same picture fix at 6.2 seconds: the line naming Jesse opens on Walt. The creator chose not to run a second round and approved the pair as it is. Also fixed `./qa` mistaking the show's name in the header for a subtitle. All 242 tests passed and the four planted faults are still caught. [Details](docs/BUILD.md#current-progress). |
| 29 Dec 2026 | Publisher: write and upload posts | Done | `./publisher` has an agent write the title, caption and hashtags. Once the creator approves in a terminal, plain code uploads to YouTube, and to TikTok through Buffer. All 25 offline tests passed and a dry run worked on the *Fly* pair. The creator then connected both accounts. Google had blocked its sign-in until the app was published out of Testing, which the guide now says. Unverified: the Buffer key's upload permissions and any real upload. Next, one [private test upload](docs/phases/03-distribution.md#not-done-yet) of a cut that has a full QA pass. None has one yet. |
| 29 Dec 2026 | Checked shot lists | Done | `./spotter` turns a story idea and a local episode into the list `./crafter --shots` takes. On *Fly* it gave 59 shots with no cut inside any, against 6 of 25 in the hand-made list, and a fresh checker passed 57 descriptions. Crafter accepted it. All 241 tests passed. [Comparison](docs/BUILD.md#current-progress). Unverified: no cut made from it, sound moments not heard by ear, Codex route untested. Walt's fall is only in the earlier run. Next, make *Fly* again from the new list and run QA. The creator decides whether scheduled runs may send small stills and dialogue to agents. |
| 29 Dec 2026 | Audible music under animated cuts | Done | The creator liked the cuts but couldn't hear any music. It was there, 35 dB under the voice on a phone speaker, because deep bass set its level. The bass now comes out first. The creator then heard it but asked for more, so it went from about 17 to 12 dB under. QA checks that number. All six animated cuts are rendered again in `library/review-03/index.html`. All 203 tests passed. Next, the creator says whether the new level and the tune suit. |
| 29 Dec 2026 | QA reviewer | Done | `./qa` checks a cut on this Mac, then a fresh reviewer judges it. Findings go back with `./crafter --revise`. It caught four planted faults and a real one, subtitles up to 1.1 seconds out of step after numbers, now fixed. All 200 tests passed. Unverified: listening by ear and the Codex route, which was out of quota. Next, turn a picked idea into a checked shot list. |
| 29 Dec 2026 | Crafter and the sound mix | Done | Crafter runs through Codex or a handoff to a fresh agent. A real trial on Breaking Bad's *Fly* gave 52.4 and 70.7 second cuts, in `library/review-03/index.html`. After one correction round the story and every local check pass, but reviewers still want three picture fixes, all caused by the shot list. [Details](docs/BUILD.md#current-progress). Next, creator feedback, then a second round with `.studio/crafter/fly-shots-3.json`. `library/music/animation.wav` has no recorded origin. Confirm it before posting an animated cut. |
| 29 Dec 2026 | Animated history pair | Done | [The Whisky War](examples/whisky_war.json) runs 48.5 and 69.0 seconds. Both versions passed independent review after correcting the animation and a pronunciation. Script and subtitles match. Next, creator feedback on tone. |
| 29 Dec 2026 | Vertical studio and local TV cuts | Done | `studio.series` cuts two private drafts from one shot list. The editor opens at 9:16. [Daily agent plan](docs/local-schedule.md) proposed. 169 tests passed. Desktop and mobile browser checks and independent review of two corrected pairs passed. Next, creator phone review and a supervised daily trial. |
| 28 Dec 2026 | Automatic story drafting for animated episodes | Done | **Animated stories** in the studio collects sources for a topic, shows each line beside the sentences it came from, and records approval of that exact script and scenes. Claude writes the script in a chat, since Apple's on-device model refused or invented facts. First story: [the Emu War](examples/emu_war_script.json), 56.6 and 87.4 seconds. Also fixed the voice reading 10,000 as "ten, zero zero zero" in every draft, and remade the Pig War. All 164 tests, a browser check at desktop and phone widths, and an independent review whose 14 fixes were rechecked here only. Not heard by ear or watched on a phone. Next, the creator reviews the Emu War and picks how daily scripts get written. |

## Working agreements

- Check the current code, tests and working files before editing. Preserve changes from other windows. The guide records the last verified state, and the code may have moved on.
- Stay within the requested work. The roadmap describes future work and does not authorize spending, deploying, publishing, or sending a licensing request.
- The user prefers subagents for independent tasks. Give each a distinct set of files and ask for short findings. Coordinate shared interface edits in the main window.
- Keep both creator approvals. A film marked ready by Scout still needs editorial and rights review. Keep source media, credentials and review drafts private.
- Aim for free services. The optional $5–10 monthly allowance is shared across the entire project. Use offline fixtures for routine tests.
- From the project root, run `.venv/bin/python -m unittest discover -v` and the checks for the affected phase. See [setup](README.md#run-the-pilot) if the environment is absent. Use a separate output directory when trying new briefs.
- Commit each finished, tested piece of work to Git. Stage only the files you changed, since other windows may have unfinished edits. Never commit `.studio/`, `library/`, source media or credentials. Git does not back these up. Push only when the creator has asked for it.
- Keep the [work log](#work-log) current from the first edit. When handing off, also update [current progress](docs/BUILD.md#current-progress) with the verified result, remaining gap and next task. Update the phase brief and contracts when behavior changes. Keep proposals distinct from working features.
