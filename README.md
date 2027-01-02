# Scout · Media sourcing and production studio

**Continuing the build in another chat?** Start with the [build guide and current progress](docs/BUILD.md). The [agent instructions](AGENTS.md) link all four implementation briefs and the [shared contracts](docs/CONTRACTS.md).

Scout ranks film and TV analysis ideas by how much of the required footage it can verify locally. Start with [the pilot brief](examples/pilot.json) or describe your own shots. The output is a local shortlist with playable previews, source credits and a reason for every blocked idea.

## Run the pilot

Use Python 3.9+ from the project directory. No API keys, paid services or server are needed. Imports use FFmpeg with `libx264`. The dependency below provides a fallback binary if FFmpeg is absent from your PATH.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m scout run examples/pilot.json --download
```

Open **`library/report.html`** in a browser. Pick a topic, then a shot and source. Keep the adjacent `media/` directory with the report for playback. The same results are in `library/report.json`.

### Edit a private episode

Run `.venv/bin/python -m studio` and open the private link printed in the terminal. Choose **Create draft** on a ready topic or reopen a saved episode. **Play** starts the vertical draft using [Kokoro Heart](#local-voice-setup) and FFmpeg. Restart an older studio and open its new private link to hear Heart on existing drafts. **Silent clip** shows the original footage. Use **Save scene** after optional edits. Fan theories need no citations. **Tone** rewrites Scout’s starter lines as Storyteller, Playful or Gen Z and changes the reading pace. **Framing**, **Subtitles**, **Marks** and **Diagram** sit above the player. Download the saved MP4 and SRT below it. **Landscape** is optional. See [the vertical editor](docs/phases/02-studio.md#vertical-editor). **Review & approve** lets you review all clip permissions together. Stop the local server with Ctrl+C.

The editor stores drafts, receipts and media copies in `.studio/`. Keep this directory and the access link private. See the [studio instructions](docs/BUILD.md#run-the-local-studio) for an offline demo with interchangeable clips. The editor stops at editorial approval.

### Cut a local TV episode two ways

Give [the local cutter](docs/phases/02-studio.md#local-episode-cuts) a private shot list, the folder for one show and a new output directory. It creates two independently editable drafts from the same footage. The longer one includes extra scenes.

```sh
.venv/bin/python -m studio.series .studio/story.json "/path/to/show" .studio/pair
.venv/bin/python -m studio .studio/pair/report.json --data .studio/pair --open --port 0
```

### Decide what to make

[The ideas picker](docs/phases/02-studio.md#ideas-picker) looks at how your own posts did and which films and shows are popular, then asks a fresh agent for videos worth making.

```sh
./picker --look
./picker --handoff
./picker --finish .studio/ideas/<run>
```

`--look` only shows the numbers. The report from `--finish` gives each idea with the commands to make it.

### Find the shots for an idea

[The spotter](docs/phases/02-studio.md#spotter) reads one episode or film on this Mac and writes a checked list of silent shots and stretches of original dialogue. It hands three short briefs to fresh agents: find the shots, describe them, check them.

```sh
./spotter "Your angle" --work "Show name" --episode S01E03 --media "/path/to/show" --handoff
./spotter --finish .studio/spotter-runs/<run>
```

The list suits a video that opens on the show and is led by its dialogue. Add `--near "a line from the scene"` to look only around that scene. Each brief includes small stills from the episode. The list ends up in the run's folder as `shots.json`.

### Let Crafter make the edit

[Crafter](docs/phases/02-studio.md#crafter) is the creative agent. Give it a topic and a [shot list](#find-the-shots-for-an-idea) or an animated story's sources. It picks the shots, writes the lines, decides when to let the original sound play and saves the cuts.

```sh
./crafter "Your angle" --shots .studio/shots.json --media "/path/to/show" --render
```

It uses the Codex CLI. Add `--handoff` to give the brief to another agent instead. Change its taste in [its instructions](studio/crafter.md).

### Check a finished cut

[The QA reviewer](docs/phases/02-studio.md#ai-quality-assurance) measures a cut, compares the voice with the subtitles and reads the screen, all on this Mac. A fresh agent then judges the picture and the story.

```sh
./qa .studio/crafter-runs/<run> --handoff
```

It prints anything to fix with its time. Add `--frames` to let the hosted reviewer see still frames.

### Publish to YouTube and TikTok

[The publisher](docs/phases/03-distribution.md) has an agent write the title, caption, hashtags and translations for [viewers all over the world](docs/phases/03-distribution.md#viewers-all-over-the-world), and a second one check them. You approve the exact video and post, or leave a [standing permission](docs/phases/03-distribution.md#standing-permission) for cuts that fully pass QA. Plain code then uploads it. [Connect the accounts](docs/phases/03-distribution.md#connect-the-accounts-once) first.

```sh
./publisher write .studio/crafter-runs/<run>/cuts
./publisher approve
./publisher send --live
```

Posts go public as soon as they are sent. Add `--draft` or `--at` when approving to hold one. Leave off `--live` to see exactly what would be sent.

### Make a fully animated video

Open the studio, choose **Animated stories** and type a topic. Scout collects sources, then gives you a request to paste into a Claude chat, which writes the script. Review each line beside its sources, make the cut and approve. See [the steps](docs/phases/02-studio.md#from-a-topic-to-an-approved-script).

To render a story file by hand, run `.venv/bin/python -m studio.animate examples/pig_war.json`. It draws and narrates a comic history story into `library/animations/pig_war/`. That example is an older one with a cut under 60 seconds for YouTube and one of 65–90 seconds for TikTok. New stories make one cut of 65–90 seconds for both. It needs the [local voice](#local-voice-setup) and FFmpeg, and no footage. Copy the example to write another story. See [how it works](docs/phases/02-studio.md#fully-animated-episodes).

### Pick today's story

Run `.venv/bin/python -m studio.picker --ideas examples/pilot.json`, then open the studio with the command it prints. The picker ranks viewer questions and your own ideas on this Mac and checks their footage. It needs Apple Intelligence and Xcode, costs nothing and works without an API key. To test whether its choices match your taste, run `.venv/bin/python -m studio.evaluate` and choose **Rate story ideas** in the studio. See [how it works and its limits](docs/phases/02-studio.md#ai-topic-picker).

### Use an idea you rated

Open an existing picker run with `.venv/bin/python -m studio library/picks/report.json --open --port 0`. In **Stories you’d make**, choose a question from the completed round, describe one visible action and click **Add to shortlist**. The viewer’s question stays a reference. You can also go straight to a missing shot on any existing topic.

Choose **+ Add clip** to preview a local, silent excerpt up to 40 MB. Check the shot, record the source and terms, then import it. Once every required shot is covered, choose **Create draft**. The studio still requires review of the intended uses. **Shot details → Detach clip** removes the match from the shortlist while retaining files and saved drafts. See [private clip imports](docs/phases/01-media.md#private-clip-imports).

### Local voice setup

This checkout uses a separate Python 3.12 environment for [Kokoro Heart](studio/heart.py). Once installed, speech runs offline on the CPU. Scout’s regular Python environment, silent clips and offline tests work without the voice packages.

For a new checkout, run these commands once from the project root. They install the speech runtime and download the [full Kokoro v1.0 model and voices](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) (about 354 MB of model files). The worker checks the file hashes before loading them.

```sh
python3.12 -m venv .venv-heart
.venv-heart/bin/python -m pip install --only-binary=:all: kokoro-onnx==0.5.0
base=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
curl -fsSL --proto '=https' "$base/kokoro-v1.0.onnx" -o .venv-heart/model.onnx
curl -fsSL --proto '=https' "$base/voices-v1.0.bin" -o .venv-heart/voices.bin
```

If the voice is unavailable, check these files and the interpreter in `.venv-heart/bin/`. The studio shows an error and keeps the silent clip available. It never uploads the script or switches narrators automatically.

### What the pilot found

The four example ideas test whether the available visuals support each argument. The run verified three silent originals totalling 12,856,409 bytes and created an MP4 preview of each. These are results for the tested sources. Catalog results and terms can change.

| Topic | Required shots | Evidence |
| --- | --- | --- |
| Movement in early cinema | 2 of 2 | [Lumière’s factory film](https://commons.wikimedia.org/wiki/File:La_Sortie_de_l%27Usine_Lumi%C3%A8re_%C3%A0_Lyon_(le_Premier_Film)_(1895).webm) and [Roundhay Garden Scene](https://commons.wikimedia.org/wiki/File:Roundhay_Garden_Scene.ogv) |
| Interstellar companion about low Earth orbit | 1 of 1 | [Real ISS footage](https://commons.wikimedia.org/wiki/File:Aurora_Australis_from_ISS_2011_-_1.ogv) from Expedition 29, credited to the Crew Earth Observations team at Johnson Space Center |
| Acting in Interstellar | 0 of 1 | The [Paramount clip](https://www.youtube.com/watch?v=v2H1s9gj5DA) is a viewing reference. The NASA results do not show the actors. |
| Walt and Gus in Breaking Bad | 0 of 1 | [Sony’s licensing route](https://www.sonypicturesstudios.com/filmclipandstilllicensing.php) requires a request. No scene was acquired. |

The modern reference links and exact file names in the example are curated starting points. The catalogs also support free text discovery. This pilot checks file availability, not whether an actor performs a specific action or whether a topic can fill a finished 65–90 second video.

### Run options

- Omit `--download` to search and check existing files without importing more. Set `--max-mb 40` to limit new media downloads to 40 MB per run (the default).
- Use `--offline` instead of `--download` to rerun from cached results. Online searches reuse metadata for 24 hours. Use `--refresh` to fetch fresh metadata.
- Each run replaces the report in its output directory. Use `--output` to keep separate libraries.
- Searches without hits are normal. A failed request or failed import returns exit code 1 with a partial report. Review the reason and rerun when the provider recovers. Invalid input returns 2.

## Find a source

```sh
.venv/bin/python -m scout search "Roundhay Garden Scene" --provider commons --limit 5 --output searches
.venv/bin/python -m scout search "svs:30624" --provider nasa --output searches/nasa
```

Broad searches produce leads. Inspect the title and source before narrowing a Commons search with `--title-contains` or an exact `File:` name. Title matching alone cannot verify the action in a shot.

## Add a topic

Save this example as `garden.local.json` and run `.venv/bin/python -m scout run garden.local.json --download --output library/garden`.

```json
{
  "topics": [{
    "id": "garden",
    "work": "Roundhay Garden Scene",
    "title": "What can two seconds of film show us about movement?",
    "needs": [{
      "kind": "scene",
      "label": "People walking in the garden",
      "start": 0,
      "end": 2,
      "searches": [{"provider": "commons", "query": "File:Roundhay Garden Scene.ogv"}]
    }]
  }]
}
```

- Give each topic a unique `id`. Use `scene` for direct evidence and `context` for supporting footage. At least one shot must be required. Mark extras with `"required": false`.
- Optional `start` and `end` are seconds in the source. Scout checks the range and preserves the whole file. Searches can specify `limit` (1–10) and `title_contains`.
- A shot may include `links` with `title`, HTTPS `url`, `note` and `type` of `reference` or `request`. Those links are for viewing or pursuing a license. Scout never downloads them or submits requests.

## How readiness works

1. **Discover.** Scout validates the brief, sends search terms to Wikimedia Commons or NASA and caches responses in `cache/`. NASA items require review. A studio scene found online may have no available editable file.
2. **Acquire.** The pilot automatically imports only title-matched Commons files with consistent public domain or CC0 metadata and verified video-only tracks. It checks the file and MP4 preview with FFmpeg and records source details and checksums in `receipts/`. Audio, uncertain terms, out-of-range excerpts and failed downloads leave that candidate unusable.
3. **Rank.** Topics with a verified local file for every required shot are ready for editorial review. Others rank by the fraction of required shots covered. Ties preserve input order. Review relevance, terms, credits and intended platforms before use. A viewing link, a VPN or an unknown fee does not establish permission.

Keep generated libraries private. They contain search terms, source URLs and media. Never include credentials in briefs or links. See [optional cloud operation](CLOUD.md) for running the same workflow as a job. Script generation, production and publishing are outside Phase 1.

Run the offline test suite with `.venv/bin/python -m unittest discover -v`.
