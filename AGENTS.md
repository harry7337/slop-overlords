# Scout · Working in this repository

Scout is a private production tool for a daily movie and TV analysis channel. Read [the build guide](docs/BUILD.md) for current progress, then [the shared contracts](docs/CONTRACTS.md) and the brief for the phase the user requested. These files carry context between chats.

## What we are building

**Long-term goal.** Release one original 65–90 second movie or TV analysis video every day on YouTube Shorts, Instagram Reels and TikTok. Scout finds a story people want to watch, checks the footage, drafts a narrated cut and learns from the results. The creator approves the script and footage, then the exact finished video and posts. Aim for $0 a month, with $5–10 available if needed.

| Piece | What it does | Status on 28 December 2026 |
| --- | --- | --- |
| Footage sourcing | Finds, verifies and ranks usable clips for each idea | Working locally |
| Private excerpts | Attach a documented silent clip to a missing shot, including a story chosen from completed ratings | Working locally in the studio. Tested with synthetic footage |
| Scene editor | Drafts, narrates and edits an episode up to editorial approval | Working locally |
| AI topic picker | Collects viewer questions and creator ideas, keeps those with a real on-screen moment, ranks them on-device and sends them to Scout | Working locally on request. No schedule yet |
| Topic evaluation | Blind creator ratings of Scout's picks against random ideas, to test whether it consistently finds good stories | First round rated on 28 December 2026. The ideas are good. The ranking is not proven better than random |
| Video quality | Vertical framing, captions, arrows and diagrams in the editor, following [The Second Look](examples/eye_trace/README.md) | In progress. The sample is a standalone render |
| Production render and final approval | Exports the finished vertical cut and records approval of that exact file | Planned |
| AI quality assurance | Watches and listens to each finished cut and reports time-coded fixes | Planned |
| Distribution | Schedules approved posts and recovers failed deliveries | Planned |
| Optimisation | Measures retention and cost, then suggests one change at a time | Planned |
| Daily cloud run | Runs the workflow on a schedule | Planned. Only the Phase 1 pilot is packaged |

**Topic picker files.** `studio/picker.py`, `studio/questions.py`, `studio/headlines.py`, `studio/evaluate.py`, `studio/TopicModel.swift`, `studio/web/rate.*`, `examples/topic_picker.json` and their tests. It also uses the shortlist in `studio/store.py` and `studio/web/studio.js`, and to the routes in `studio/__main__.py`. Check these for recent changes before editing them from another window. Never reveal which ideas in an unfinished `library/picks/evaluation.json` are the picker's, because that spoils the blind test. Update this section when a piece changes status.

| Work area | Brief |
| --- | --- |
| Find, verify and rank footage | [1 · Media sourcing](docs/phases/01-media.md) |
| Research, edit scenes, review and render | [2 · Production studio](docs/phases/02-studio.md) |
| Schedule approved posts and recover failed deliveries | [3 · Distribution](docs/phases/03-distribution.md) |
| Measure retention, costs and editorial experiments | [4 · Optimisation](docs/phases/04-optimisation.md) |

## Working agreements

- Check the current code, tests and working files before editing. Preserve changes from other windows. The guide records the last verified state, and the code may have moved on.
- Stay within the requested work. The roadmap describes future work and does not authorize spending, deploying, publishing, or sending a licensing request.
- The user prefers subagents for independent tasks. Give each a distinct set of files and ask for short findings. Coordinate shared interface edits in the main window.
- Keep both creator approvals. A film marked ready by Scout still needs editorial and rights review. Keep source media, credentials and review drafts private.
- Aim for free services. The optional $5–10 monthly allowance is shared across the entire project. Use offline fixtures for routine tests.
- From the project root, run `.venv/bin/python -m unittest discover -v` and the checks for the affected phase. See [setup](README.md#run-the-pilot) if the environment is absent. Use a separate output directory when trying new briefs.
- When handing off, update [current progress](docs/BUILD.md#current-progress) with the verified result, remaining gap and next task. Update the phase brief and contracts when behavior changes. Keep proposals distinct from working features.
