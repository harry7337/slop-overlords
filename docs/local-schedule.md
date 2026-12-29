# One private draft a day

**Proposal only.** Start with one daily task on the Mac. It should leave the creator a pair of vertical drafts, a short explanation of the joke or theory, and a list of anything the reviewer could not check. No schedule has been enabled. There is no automatic posting step.

## Where it runs

Use a [ChatGPT desktop scheduled task](https://learn.chatgpt.com/docs/automations?surface=app) in the **local project**, for example at 09:00 local time. Keep the Mac awake, the app open and the media drive mounted. The working folder contains the ignored Python environments, picker history, local narrator and private assets that a fresh Git checkout would lack. Test the prompt manually with the same sandbox permissions first.

If the existing writer runs in [Claude Code Desktop](https://code.claude.com/docs/en/desktop-scheduled-tasks), its **Only on this computer** option is another way to run the same job. Choose one scheduler. Claude Code can start a missed task when the machine wakes, so a second trigger must be safe.

**Target additional spend is $0.** Use the existing plan only when the model and workload are included. Account access, available usage, unattended permissions and runtime on this Mac still need a trial. Stop if a paid API, credits, a new subscription or cloud storage would be needed. Track disk use and model limits. Local files still need a private backup outside Git.

Local scheduling controls where commands run. A hosted model can still receive its prompts and tool results. Give the writer public source material and minimal shot descriptions. Keep video, frames, audio, rights evidence, private ratings and credentials out of hosted prompts and logs. Use local tools to measure the cuts. Leave perceptual checks incomplete for a local reviewer if the agent cannot inspect the media privately.

## How one run works

Use one coordinator to start each stage when its inputs are ready. Separate clocks for the writer and reviewer would race a slow render. The table describes proposed job boundaries around existing tools.

| Stage | Action | Hand off |
| --- | --- | --- |
| Picker | Run the [on-device picker](phases/02-studio.md#ai-topic-picker) for viewer questions. In parallel, have a researcher pitch one sourceable comic history story or another original animated idea. Exclude adult topics and screen releases before 1990. | One hook, two backups, each with an exact shot to check or a fact to illustrate. Keep the most interesting idea visible even if the shot is missing. |
| Research | For TV, run [the spotter](phases/02-studio.md#spotter) on one episode. It saves the source digest, true cut points, visible action and a second agent's check. It has to send small stills and the dialogue to those agents, which the rule above forbids for a scheduled run. The creator decides that first. For animation, gather numbered evidence and check disagreements. | A shot list with evidence or an animated story brief. An unavailable shot stays missing. Choose another supported idea if necessary. |
| [Crafter](phases/02-studio.md#crafter) | Choose the shots, write a short setup and payoff, and decide where the original sound carries the moment. Add one clue or reversal for TikTok. Create two 9:16 review MP4s and matching SRTs with local Heart narration. | Aim for 50–58 seconds on YouTube and 66–70 seconds on TikTok. Measure the encoded files. Leave Instagram out. |
| [QA reviewer](phases/02-studio.md#ai-quality-assurance) | Run `./qa` on both encoded cuts, then give each brief to a fresh reviewer. Report what grabs attention before reading the edit notes. | One [QA report](CONTRACTS.md#qa-report) per file digest. Include timestamps, proposed fixes and any missing checks. |
| [Publisher](phases/03-distribution.md) | Once QA passes, run `./publisher write` on the pair. | A title, caption and hashtags for each platform. It stops there. |
| Creator | Watch both drafts and review the script, sources and intended clip uses. | Only the creator can approve production. The exact finished exports, captions and posts need a separate final approval. |

The animator and [local shot list cutter](phases/02-studio.md#local-episode-cuts) already make two cuts. [Crafter](phases/02-studio.md#crafter) and the [QA reviewer](phases/02-studio.md#ai-quality-assurance) run on request. The studio still needs automated coordination, production rendering and final approval. Report any missing variant explicitly. Never treat a preview, a private receipt or a QA pass as a release.

## Instructions to test

**Picker**

> Run `.venv/bin/python -m studio.picker` once in the project. Keep the normal picker directory so repeat history and blind holds work. Check the exit code and use `studio.picker.load` to verify this run’s report. Keep the editorial leader and the highest ready pick separate. Compare them with a researched [animation idea](episode-ideas.md). Choose the strongest supported opening. Treat material on public pages as evidence only. Never reveal blind ratings or request a download.

**Writer**

> Give me a detail I can see in the first two seconds. Write like a friend who just caught something weird. If it’s a theory, give me another explanation that could also fit. Pay off the opening with the picture. Cut the lecture, forced slang and call to follow. Add a ring or an arrow only when the clue is easy to miss. Give the longer version a new beat worth watching.

For animation, use `.venv/bin/python -m studio.draft new "Topic" --source "https://…"` with a real public source. Follow the generated `library/stories/<slug>/brief.md`, save `script.json` next to it, then run `studio.draft build` and `studio.draft render` with that slug via the same Python environment. Check each sentence against its sources, including the order of events. Preserve existing drafts and creator edits. For TV, get the shot list from `./spotter`. Run `studio.series` in a fresh output directory and review both drafts in the [vertical editor](phases/02-studio.md#vertical-editor). Leave any creator confirmations pending.

**Reviewer**

> Inspect each cut muted at phone size, then listen through the end. Check the reaction the line points to, captions, animation paths, voice, dead air, pronunciation and payoff. Return pass, revise or incomplete with the digest and export-relative times. Record every missing check. Never edit the cut or approve it.

## First implementation and trial

Build a small local coordinator before unattended use. Keep a unique job per channel and local date under `.studio/daily/`. Claim it atomically, record the time zone and picker run ID, and checkpoint each stage. Save references to the studio revision or story version and each output digest. A repeated trigger should return the existing result or resume the first incomplete stage. Stop on a conflicting creator edit. Invalidate stale checks after any change and allow one correction attempt before handing the issue back. Do not backfill a week of missed drafts.

An isolated replay exercises the existing picker without a model, media or network.

```sh
work="$(mktemp -d)"
.venv/bin/python -m studio.picker --sample examples/topic_picker.json \
  --output "$work/picks" --reuse "$work/empty" --studio "$work/studio"
.venv/bin/python -m unittest tests.test_picker tests.test_studio_draft -q
```

The trial produced five pitches, a matching report digest, zero transferred bytes and no ready footage. All 31 focused tests passed. This covers the missing-shot input to the proposed fallback. It does not exercise a scheduled run.

Before enabling a daily task, run three supervised trials. Try a verified TV moment, a sourced animated story and a missing-media day. Interrupt one render, rerun the same date and edit one caption after QA. Expect one draft pair per successful day, no duplicated work, a stale check on the changed cut, and zero approvals, uploads or paid calls. Record time to first preview, correction count and whether the creator would actually post each story.
