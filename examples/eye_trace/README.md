# The Second Look

Private review sample for Scout. Two archival films show what happens when the viewer tries to follow one object in a crowd. The first viewing directs attention to a basket. The last pass repeats the same action without a marker. This is a standalone edit with a fixed script and hand-placed cues. It creates no episode, approval or release record.

## Film and sound credits

| Material | Source and treatment |
| --- | --- |
| Workers Leaving the Factory, Lyon | [Louis Lumière, 1895](https://commons.wikimedia.org/wiki/File:La_Sortie_de_l%27Usine_Lumi%C3%A8re_%C3%A0_Lyon_I_1895.webm). The 1364 × 1024 transfer fills a 1080 × 810 panel. A tighter 1080 × 810 crop shows the dog and wheel. Four damaged source frames use adjacent images in the edit. |
| Arrival of a Train, La Ciotat | [Lumière brothers, 1897 version](https://commons.wikimedia.org/wiki/File:L%27Arriv%C3%A9e_d%27un_train_en_gare_de_La_Ciotat_(1897)_par_les_fr%C3%A8res_Lumi%C3%A8re.webm). The 3840 × 2160 transfer includes borders. The edit uses its central 2640 × 1980 area. These are file resolutions, with varying detail in the underlying film. |
| Illustrated paths | Original animated diagram. The workers, dog and bicycle show relative directions. Distances and speeds are illustrative. |
| Voice | [Kokoro Heart](../../studio/heart.py) at 0.88 speed. Both source files are silent. No score or third-party audio. |

Wikimedia Commons marked both files public domain at import. Keep the Scout receipts with the private files and review rights, edits and credits before any release. Both creator approvals remain outstanding.

## Rebuild privately

Use the [studio setup](../../README.md#local-voice-setup) on macOS. The renderer also needs NumPy, Pillow, FFmpeg with libx264 and the system fonts Avenir Next, Avenir Next Condensed, Georgia Italic and SF Mono. It was tested with Python 3.12, NumPy 2.3.5, Pillow 13.0.0 and imageio-ffmpeg 0.6.0. Keep optional drawing dependencies outside Scout's base environment.

For an existing sample, set `work` to its private directory. To create a separate copy from the project root, use the following commands. The Scout download command contacts Commons for the two named silent films. For offline work copy a previously verified sample library into the new directory instead.

```sh
work="$(mktemp -d)"
.venv/bin/python -m scout run examples/eye_trace/brief.json --download --max-mb 155 --output "$work/library"
.venv/bin/python -m examples.eye_trace.speech "$work"
python3.12 -m examples.eye_trace.render "$work" The-Second-Look.mp4
```

Use a rendering interpreter with the optional dependencies installed. The script uses one line per Heart take, a slash for a subtitle line break and a vertical bar for a change of caption within a take. The renderer measures speech and looks for pauses. The edit depends on the exact scans, timings and script. Recheck every mark and caption after any change. The JSON next to the MP4 records source hashes, 24 fps shot timings, frame substitutions and a digest of the cut. The SRT is an editable copy of the burned-in captions.

## Independent review

Have a separate reviewer follow [the visual QA brief](../../docs/visual-qa.md) on the encoded file. The first review caught a drifting wheel arrow, an early ring, a brief backwards jump, film damage and black leader. The revised edit uses a labeled pause to connect the front wheel and planted paws. The reviewer passed the new cut for private viewing.
