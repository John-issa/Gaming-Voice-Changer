# Tuning the voice

This page covers the settings in the "RVC - GUI" window: the starting values, what each control does, the [Audio row](#the-audio-row), the delay, and how to tune one step at a time. Changes made in the window last only if you press "Save settings" ([Keep your changes](#keep-your-changes)).

Before you start:

1. Finish the [Quick start](../README.md#quick-start), run `launch.bat` and click "Start audio conversion".
2. To hear the result, turn on "Listen to this device" on CABLE Output ([windows-audio.md](windows-audio.md#6-hear-yourself-while-tuning-listen-to-this-device)). Turn it off before a match.
3. Use [the vc/im hotkey](../README.md#the-hotkeys) (default Ctrl+Alt+V) to compare the converted voice with your raw mic.

Tune on the desktop first, then check the result in the game.

## Starting values

The launcher merges two files at every start: `config/audio.json` (timing, gate and audio mode, shared by every preset), then `config/presets/<id>.json` (one voice; a key there overrides `config/audio.json`). Where the voices differ, the table shows ex02 (the default) first, then the EARS voices, then the VCTK presets.

| GUI label | Start | JSON key | File | A change applies |
|---|---|---|---|---|
| "Pitch settings" | +12 (ex02), +7 (ears-p033), 0 (ears-p105), +10 (VCTK) | `pitch` | preset | live |
| "Gender factor / voice thickness" | 0.0 | `formant` | preset | live |
| "Index Rate" | 0.5 | `index_rate` | preset | live |
| "loudness factor" | 0.75 (ex02, EARS), 0.5 (VCTK) | `rms_mix_rate` | preset | live |
| "pitch detection algorithm" | rmvpe | `f0method` | preset | live |
| "Response threshold" | -60 (gate off) | `threhold` (the engine's spelling) | audio.json | live |
| "Sample length" | 0.25 (`ex02-reference`: 0.75) | `block_time` | audio.json | restart (automatic) |
| "Fade length" | 0.15 | `crossfade_length` | audio.json | restart (automatic) |
| "Extra inference time" | 4.0 | `extra_time` | audio.json | restart (automatic) |
| "Use device sample rate" | selected | `sr_type`: `"sr_device"` | audio.json | restart; leave it |
| "Exclusive WASAPI device" | unticked | `sg_wasapi_exclusive`: `false` | audio.json | restart ([trade-off](#what-to-expect-from-the-delay)) |
| "Device type", "Input device", "Output device" | Windows WASAPI, Microphone (Chat-Audeze Maxwell), CABLE Input (VB-Audio Virtual Cable) | `hostapi`, `input_device_match`, `output_device_match` | audio.json | restart; leave them |
| "Input noise reduction", "Output noise reduction" | unticked | none (a preset can't set them) | - | live |
| "Input voice monitor", "Output converted voice" | "Output converted voice" | none | - | live (the hotkey flips these) |
| The `.pth` and `.index` fields ("Load model") | the preset's voice files | `pth_path`, `index_path` | preset | use the "Voice" list |

- **Live:** the next chunk of audio uses the new value while conversion keeps running.
- **Restart (automatic):** the window stops conversion as soon as you move the slider. If it was running, it starts again by itself about a second after you let go (the console prints `[launcher] restarting conversion with the new setting...`).
- **Restart:** the window stops conversion (so does "Reload device list"). Click "Start audio conversion" again.
- **Model fields:** to change voice, pick one in the "Voice" list at the bottom of the window; it restarts conversion with the new model ([Switching voices](../README.md#switching-voices)). A path typed into the fields by hand is used only at the next Start after "Stop audio conversion".

Keep "Use device sample rate" selected. In WASAPI shared mode the stream runs at the mic's rate (48000 Hz); the VCTK voices are 40 kHz models, so "Use model sample rate" would not match the devices, and the launcher prints a `WARNING` if `sr_type` isn't `"sr_device"`. If the mic and CABLE Input run at different rates, the launcher stops with `ERROR: Sample rates differ: ...` ([fix in windows-audio.md](windows-audio.md#2-set-every-device-in-the-chain-to-48000-hz)). "Exclusive WASAPI device" may cut the delay (not measured) but locks the mic ([below](#what-to-expect-from-the-delay)).

## What each control does

- **"Pitch settings"** (-24 to +24, whole semitones; the add-on widens the stock -16 to +16): the pitch of the converted voice. The main control for a male-to-female change.
- **"Gender factor / voice thickness"** (-2 to +2, steps of 0.05): moves the resonances that make a voice sound bigger or smaller, without changing its pitch.
- **"Index Rate"** (0 to 1): how much of the voice's `.index` file is mixed in. Higher pulls the timbre closer to the target speaker.
- **"loudness factor"** (0 to 1): at 1 the converted voice keeps the model's own loudness; at 0 it copies your loudness moment to moment. Near 0, quiet parts (breaths, noise between words) get boosted up to 15-20x and turn into spikes, so keep it at 0.5 or above.
- **"pitch detection algorithm"**: how the engine reads your pitch. The presets use `rmvpe`. `fcpe` is the alternative the tuning loop tries when the game needs headroom; the first switch loads its model, so expect a short pause. `pm` runs on the CPU and the presets don't use it.
- **"Response threshold"** (-60 to 0 dB): the noise gate ([below](#response-threshold-noise-gate)).
- **"Sample length"** (0.02 to 1.5 s): how much audio is converted at a time. The delay is roughly this value plus the Fade length plus the Windows audio buffers ([delay](#what-to-expect-from-the-delay)). Longer chunks mean fewer joins: in earlier live tests they chopped and popped less. Each chunk must be converted in under 70% of its length ([the Audio row](#the-audio-row)).
- **"Fade length"** (0.01 to 0.15 s): the overlap that blends each chunk into the next. The engine's actual crossfade is capped at 40 ms; above that, Fade length sets how far the model looks past each chunk, and the output waits for it, so it moves the delay almost one for one ([delay](#what-to-expect-from-the-delay)). In earlier live tests longer values chopped and popped less, which is why it starts at the maximum.
- **"Extra inference time"** (0.05 to 5 s): earlier audio processed again with each chunk, as context. It adds work to every chunk, not delay.
- **"Input noise reduction"**, **"Output noise reduction"**: GPU noise filtering on every chunk. Input noise reduction also adds up to 40 ms of delay. Leave both off unless you need them.
- **"Input voice monitor"**, **"Output converted voice"**: send your raw mic or the converted voice to the cable. To go silent, use "Mute cable" (Ctrl+Alt+M) instead.

## Pitch

```
semitones = 12 * log2(target F0 / your F0)
```

F0 is the base pitch of your speaking voice, in Hz. Round to a whole number, because the slider moves in steps of 1. For example, a male voice with a median F0 around 86 Hz wants +12 to +14 (about 172-193 Hz); +10 lands near 150 Hz, which sounds low or androgynous. ex02's own voice sits around 253 Hz.

If you don't know your F0, tune by ear:

1. Start at the preset value (+12 for ex02, +7 for ears-p033, 0 for ears-p105, +10 for the VCTK voices) and try a step or two either side, one step at a time.
2. Go down if the voice sounds squeaky or cartoonish; go up if it still sounds like a low voice.
3. If the pitch is right but the voice still sounds heavy or male, try the formant before adding more pitch.

## Formant

- Start at 0, then try +0.5 to +1.5. Positive values sound smaller and brighter, negative values thicker. Go back down if the voice turns thin or unnatural.
- Set it before a match, not during one. With CUDA Graph on (the default), the first chunk after each new formant value takes longer, so dragging the slider can cause short glitches.

## Index Rate

- Every preset starts at 0.5. The index pulls the timbre toward the target speaker; lower values keep more of your own voice and sound more gender-neutral.
- Raise it to 0.75 if the voice still sounds too much like you ([below](#it-sounds-gender-neutral-or-too-much-like-you)).
- The index search runs on the CPU (faiss) for every chunk. On ex02, Index Rate 0.5 takes 9.8 ms more per chunk than 0 at the median (12.1 ms more at p95), and the index takes about 2.2 GB of RAM (offline, [results](perf-testing.md#offline-results-2026-12-20)).
- Any value above 0 runs the full search, so 0.3 costs as much as 0.75. Only 0 saves the time, and 0 at Start loads no index at all. If the [Audio row](#the-audio-row) shows NEAR LIMIT or STUTTER under game load, try 0.
- When the index is in use, the console prints `Index search enabled` after Start.

### How the index is read

The add-on changes two things about how the engine uses a voice's `.index` file (in `vcgui\retrieval.py`; the engine itself is unchanged):

- **Rows on demand** (`ON_DEMAND = True`): the engine normally keeps a second full copy of every vector in the index in RAM (2.12 GiB for ex02). The add-on reads only the rows each chunk needs. Offline, the output on ex02 is bit-identical and ex02 needs about 2.1 GiB less RAM. If an index can't be read this way, the engine gets its normal copy. If reading rows fails during a session, the copy is made then, once; if that fails too, those chunks use no index.
- **nprobe at least 4** (`MIN_NPROBE = 4`): the downloaded VCTK voices and `vctk-all-f` store nprobe 1, which sometimes leaves a 20 ms frame of audio with fewer than 8 matches, and the engine then uses no index for the whole chunk. Offline that happened in 23 and 35 of 427 chunks (seven VCTK voices, two test clips); at 4 it happened in none, for about 0.1 ms more search per chunk. `ex02`, `ears-p033` and `ears-p105` already store 4 and are unaffected.

**Caveat:** nprobe 4 changes the sound of the VCTK voices and `vctk-all-f` slightly in every chunk, not only in the ones that used to skip the index. Listening pairs are in `captures\retrieval` (`..._od0-s0.wav` is the stored nprobe 1, `..._od4-s0.wav` is nprobe 4).

What the console prints:

- At launch: `[retrieval] rows on demand, nprobe at least 4 (switches: vcgui/retrieval.py)`.
- After each Start and voice switch, one line for the index, for example `[retrieval] added_IVF13764_...: 740,100 vectors, nprobe 4, rows on demand (no 2.12 GiB copy)` for ex02. A VCTK voice shows `nprobe 4 (file: 1)`. If rows on demand isn't possible, the line ends in `full ... GiB copy (rows on demand unavailable: ...)`.
- If the engine had to skip the index: `[retrieval] index skipped on N more block(s): ...`, at most every 10 s. The Audio row shows it too (`index skips N`).

**Back to stock retrieval:** set `ON_DEMAND = False` and `MIN_NPROBE = 0` at the top of `vcgui\retrieval.py` and relaunch. The console then prints `[retrieval] stock: the engine keeps a full copy of the index and each file's nprobe`, and nothing is hooked or counted. To keep only the VCTK voices' old sound, set just `MIN_NPROBE = 0`.

## Response threshold (noise gate)

- The start value, -60, turns the gate off. The gate only works above -60. Keep it there.
- The gate checks the level in 10 ms slices and silences every slice below the threshold, with no hold or release, so it chops soft consonants and word endings (at -45 it did on the Maxwell).
- Raise it only if noise between words (breathing, keys, fan) gets converted into strange sounds, and only a little: about -55. If words start cutting in and out, lower it again.

## Technique

How you speak matters as much as the sliders.

- **Use a lighter "mixed" voice:** your normal voice, a little lighter and brighter. Not falsetto (the thin, breathy head voice); a mixed voice converts far better.
- **Use forward resonance:** aim the sound at the front of your face (lips and teeth), as if speaking with a slight smile, rather than from your chest.
- **Stay steady:** keep the same distance from the boom mic and a steady volume. The loudness factor, and the gate if you turn it on, follow your input level.
- **Recheck the pitch if you change your voice:** if you speak higher than usual, you may need less pitch on the slider.

## The Audio row

The add-on's second row at the bottom of the RVC window, below Voice / Save settings / Mute cable, shows whether the audio keeps up: the word "Audio", a coloured badge, and up to two lines of numbers. It refreshes about once a second. It has been tested offline, but not yet in the real window on real devices.

| Badge | What it means | What to do |
|---|---|---|
| OFF (grey) | Conversion hasn't been started since launch. | Click "Start audio conversion". |
| STARTING (grey) | The stream is open, and at most its first chunk is in. The first chunk is kept out of the numbers: it carries one-off start-up costs. | Wait a second. |
| OK (green) | No recent timing or driver warnings. The badge can return to green after 30 seconds. | Check the counters for earlier problems. |
| NEAR LIMIT (yellow) | In the last 30 s a chunk took longer than 70% of the Sample length (175 ms at 0.25). Nothing was lost yet. | A one-off is fine. If it keeps coming back in fights, follow "Game performance misses the target" in [the tuning loop](#the-tuning-loop). |
| STUTTER (red) | In the last 30 s a chunk took longer than the Sample length itself (`missed`), or the audio driver reported a problem, usually a gap on the cable (`underflows`) or dropped mic audio (`overflows`). You may hear a crackle or a gap. | If it started after you shortened Sample length or Fade length, go back. Otherwise raise "Sample length" one step, or in fights follow "Game performance misses the target". |
| DELAY? (yellow) | The cable got a gap (an underflow) since Start. Nothing in the stream catches up after a gap, so the delay may have grown since then. That is reasoning, not a measurement. | Stop and Start conversion; switching voices or moving a timing slider does the same. To check, run `measure-delay.ps1` before and after. |
| NO AUDIO (red) | While converting, no chunk arrived for 2 s (or 3 chunks, if that is longer): the stream has stalled. | Read the console for an error, then Stop and Start. |
| STOPPED (grey) | Conversion is stopped; the numbers are the last run's (`last run: ...`). | Nothing. |

A warning stays for 30 s after the last bad chunk, so you can still see it after a fight. If several apply, STUTTER shows first, then NEAR LIMIT, then DELAY?. DELAY? stays until the next Stop/Start.

The numbers next to the badge look like this:

```text
median 25 · p95 30 · p99 41 (16%) · worst 72 ms of 250 | missed 0 · underflows 0 · overflows 0
```

- **median, p95, p99:** how long the add-on's audio callback (the engine's conversion plus the mute) took per chunk, in ms, over the newest 240 chunks (one minute at Sample length 0.25). It times the same work as the stock "Inference time (ms)" label, which shows only the newest chunk, so expect the same or slightly higher numbers. The percentage after p99 is that time as a share of the Sample length: keep it under 70%.
- **worst ... ms of 250:** the slowest chunk since Start, and the chunk length.
- **slow** (shown only when above 0): chunks over 70% of the Sample length. **missed:** chunks that took longer than the Sample length, so their audio was late. **underflows:** gaps the cable got. **overflows:** mic audio that was dropped. All are counted since Start; every Start, voice switch or timing restart begins again at 0.
- A second line appears only when needed: `input underflows N` and `output overflows N` (both rare), `index skips N` (chunks where the engine used no index, [above](#how-the-index-is-read)) and `delay may have grown since Start: Stop/Start resets it`.

Offline, ex02 at the start values takes a median of 22.3-27.4 ms per chunk across all the paced runs ([offline results](perf-testing.md#offline-results-2026-12-20)); under game load it has not been measured.

The console and a log file get the same numbers:

- **At launch:** `Stats  : ...\captures\audio-sessions.log (one summary line per conversion run)`.
- **At every Start** (and every automatic restart): `[audio] stream open: 12000 frames at 48000 Hz = 250 ms blocks, limit 175 ms, PortAudio latency in X ms, out Y ms`. The two latencies are the buffers PortAudio set up for the mic and the cable, not the delay: in shared mode they are larger than what is measured on the cable.
- **At every Stop** (also when you close the window while converting): one `[audio] stopped: ...` line for the whole run. It holds the run's length and number of blocks; `callback ms median, p95, p99 (with its % of the block), worst` and the `first block` time; `over 70%: N, missed: N`; the four driver counts (`output underflows`, `input overflows`, `input underflows`, `output overflows`) and `first block: ...` with the first chunk's own flags; `index skipped N of M searches (<index file>, nprobe 4)`; and the PortAudio latencies. Its percentiles cover up to the last 8192 chunks (34 minutes at 0.25).
- **`captures\audio-sessions.log`:** the same stop line, one per run, after the date, the time and the voice that produced the audio (after a voice switch, the new voice): `<date> <time> ex02 | <length> min, <n> blocks of 250 ms | ...`. It is a plain text file to keep or paste, and it is not in git. If it can't be written, the console says `[audio] could not write ...` and logging stops until the next launch.

## Reading "Inference time (ms)" and "Algorithmic delays(ms)"

**"Inference time (ms):"** is how long the engine took for the newest chunk (gate, resampling, pitch detection and model). The [Audio row](#the-audio-row) times the same work for every chunk and keeps the worst, so watch it instead. Every chunk must be done within its Sample length, or the audio crackles. During fights, when the game loads the GPU most, keep it under about 70% of the Sample length:

| "Sample length" | 70% limit |
|---|---|
| 0.20 s | 140 ms |
| 0.25 s (start value) | 175 ms |
| 0.50 s | 350 ms |
| 0.75 s (`ex02-reference`) | 525 ms |
| 1.00 s | 700 ms |

The console prints an `Inference time: ... seconds` line for every chunk. For the first 3 chunks and every 100th after that, it also prints `Elapsed time: features=...s, index=...s, pitch=...s, model=...s`, which shows which part costs the most.

**"Algorithmic delays(ms):"** is the window's own estimate, set when you click Start: output device latency + Sample length + Fade length + 10 ms, plus up to 40 ms with "Input noise reduction". It leaves out the mic's input latency, and its output latency is PortAudio's buffer size (the `out` value in the `[audio] stream open` line), which is larger than the real delay, so this readout runs high. `scripts\measure-delay.ps1` measures the real end-to-end delay ([how to run it](perf-testing.md#4-measure-the-delay-measure-delayps1)).

### What to expect from the delay

The delay has not been measured on the real chain yet. These are estimates:

- At the start values (Sample length 0.25, Fade length 0.15) the game hears you roughly 0.6 s after you speak; with `ex02-reference` (Sample length 0.75) roughly 1.1 s. Both come from an earlier loop test of the engine's audio stream and leave out VB-CABLE and the game's own voice chat.
- Sample length + Fade length + 10 ms, 0.41 s at the start values, is the part the settings decide. Converting each chunk (a median of 22.3-27.4 ms offline) and the Windows audio buffers add the rest.
- Fade length moves the delay almost one for one. Above 0.04 s it doesn't change the actual crossfade (capped at 40 ms) or the 10 ms join search; it sets how much audio after each chunk the model sees before the chunk goes out (Fade length minus 40 ms: 110 ms at 0.15, 40 ms at 0.08). In rendered audio the voice is 155 ms behind the input at Fade length 0.15 and 85 ms at 0.08, whatever the Sample length; live, the wait for each chunk comes on top.

Shorter settings, measured offline. The start values stay as they are until they have been listened to and tried in a match:

| Sample length / Fade length | Voice comes out sooner (offline) | Settings part of the delay | Sound (offline) |
|---|---|---|---|
| 0.25 / 0.15 (start values) | - | 0.41 s | - |
| 0.25 / 0.08 (suggested first try) | about 70 ms | 0.34 s | About as different from the default as the same input started 70 ms later (the control), except a few more weakened word starts: 8 of 316 more than 6 dB weaker, against 2 for the control |
| 0.20 / 0.10 (second step) | about 100 ms | 0.31 s | Word starts as for the control (22 more than 3 dB and 2 more than 6 dB weaker of 316, against 21 and 2) |

Fade length 0.05 at Sample length 0.25 also saves about 100 ms but weakens more word starts (34 and 12 of 316). Not recommended: Sample length 0.15 with Fade length below 0.15, Sample length 0.20 with Fade length below 0.10, and any Fade length below 0.05. On ex02 the voice turns darker and quieter once Sample length + Fade length drops below about 0.30 s (1-3 kHz down 0.5 to 6 dB; only with the index on; the cause is not identified).

How to try them, and how to go back: [Try a shorter delay](../README.md#try-a-shorter-delay-optional). To compare them blind first, listen to `captures\fade-block-ab` (start with its `index.txt`).

Another way down, not measured: **"Exclusive WASAPI device"** (`"sg_wasapi_exclusive": true` in `config/audio.json`; "Save settings" doesn't write it). PortAudio then reports smaller buffers (about 1 block in and 2 out, against about 2 and 3 in shared mode); how much that shortens the real delay is unknown. The trade-off: the engine takes the Maxwell mic and CABLE Input exclusively, so no other app can use that mic while conversion runs. Windows settings for it: [windows-audio.md](windows-audio.md#2-set-every-device-in-the-chain-to-48000-hz).

Push to talk in Overwatch: see [the push-to-talk tail](overwatch.md#open-mic-and-the-push-to-talk-tail).

## The tuning loop

1. Change one thing at a time.
2. Re-test the same way each time: sound quality through "Listen to this device", the [Audio row](#the-audio-row), delay with `measure-delay.ps1`, game performance with the runs in [perf-testing.md](perf-testing.md).
3. Write down what you changed and what happened, and press "Save settings" to keep the winning values ([Keep your changes](#keep-your-changes)).

**The audio stutters or crackles** (the Audio row shows STUTTER): raise "Sample length" (`block_time`) by 0.05 s at a time.

**Words chop, or the joins pop:** if it started after you shortened Sample length or Fade length, go back to 0.25 / 0.15. Otherwise compare with `ex02-reference` (Sample length 0.75, Fade length 0.15): longer chunks chopped and popped less in earlier live tests, at the cost of delay.

**Breaths or noise between words come out as loud spikes:** raise "loudness factor" (`rms_mix_rate`) to 0.5 or above. If strange sounds remain, see the [gate](#response-threshold-noise-gate).

**You want less delay and there is no stutter:**

1. Try "Fade length" 0.08 at Sample length 0.25 ([the one-minute trial](../README.md#try-a-shorter-delay-optional)).
2. If that is clean and you want less, try Sample length 0.20 with Fade length 0.10. Its 70% limit is 140 ms.
3. Don't go below these: the combinations under [What to expect from the delay](#what-to-expect-from-the-delay) that turn ex02 darker.
4. After each step, say callouts with hard starts and talk for a few minutes, listening for chop, pops and crackling, and check that the Audio row stays OK. Then run `measure-delay.ps1` five times.
5. Leave "Extra inference time" at 4.0: it adds work per chunk, not delay.
6. Confirm the final values under game load ([perf-testing.md](perf-testing.md)), then press "Save settings". To go back, set 0.25 / 0.15 and press "Save settings".

The other way down is exclusive mode ([What to expect from the delay](#what-to-expect-from-the-delay)).

**Game performance misses the target** ([perf-testing.md](perf-testing.md#targets)). Try these in order, one at a time:

1. Lower "Index Rate" from 0.5 to 0 (offline on ex02 that saves 9.8 ms per chunk at the median; 0.3 saves nothing, see [Index Rate](#index-rate)). The cost is more of your own timbre.
2. Switch "pitch detection algorithm" to `fcpe`.
3. Lower the frame-rate cap ([overwatch.md](overwatch.md#frame-rate-cap-required)).
4. A/B test Windows "Hardware-accelerated GPU scheduling" (HAGS), under Settings > System > Display > Graphics (depending on your Windows build, behind "Advanced graphics settings" or "Change default graphics settings"). Restart the PC after each change, run the same test with it on and off, and keep the better result.
5. Run `launch.bat -NoCudaGraph` if the CUDA Graph path misbehaves ([next section](#cuda-graph-and--nocudagraph)).

**Words cut in and out:**

1. Check that "Response threshold" is at -60 (gate off; see [above](#response-threshold-noise-gate)).
2. Check that the [Audio row](#the-audio-row) stays OK (no NEAR LIMIT or STUTTER).
3. Set the Maxwell's FILTER A.I. to low, or off, and test again.

### It sounds gender-neutral or too much like you

Pitch sets the register, formant the size of the vocal tract (positive = smaller, brighter), and Index Rate how strongly the trained voice's timbre replaces yours. More feminine: more pitch (+12 to +14), Index Rate 0.5-0.75, formant slightly positive. More gender-neutral: less pitch and a lower Index Rate.

Try these in order, one at a time:

1. Raise "Pitch settings" to +12, then up to +14 ([Pitch](#pitch)).
2. Raise "Index Rate" from 0.5 to 0.75 (no extra CPU: any value above 0 runs the same search).
3. Raise "Gender factor / voice thickness" to +0.5, then up to +1.5.
4. Technique: a lighter voice with more pitch movement, as in [Technique](#technique).
5. Try another voice in the "Voice" list ([Switching voices](../README.md#switching-voices)); `vctk-all-f` blends every female VCTK speaker.

### It sounds robotic

1. If it started after you shortened "Sample length" or "Fade length", go back to 0.25 / 0.15. Compare with `ex02-reference` (Sample length 0.75): shorter chunks chopped more in earlier live tests.
2. Keep "Extra inference time" at 4.0; less context can make the voice robotic.
3. Don't overshoot the pitch: go back down a step or two if the voice turned squeaky.
4. Compare `rmvpe` and `fcpe` ("pitch detection algorithm") by ear.

## CUDA Graph and -NoCudaGraph

The engine's CUDA Graph mode records the GPU work for a chunk once and then replays it. It lowers the inference time and uses about 20-30% less GPU. It is on by default: the engine checks the GPU when it starts and turns it on if the GPU supports it.

- **Is it on?** When the window opens, the console prints `RVC_CUDA_GRAPH=1` (on) or `RVC_CUDA_GRAPH=0` (off). With it on, clicking Start prints `Warming up CUDA Graph`, then `CUDA Graph warm-up complete`.
- **Turn it off for one run:** `launch.bat -NoCudaGraph` (or `launch.bat -Preset vctk-p238 -NoCudaGraph`). This sets `RVC_CUDA_GRAPH=0` for that run only; nothing is saved, so the next plain `launch.bat` turns it back on.
- **When to try it:** the console shows an error after `Warming up CUDA Graph`, or conversion glitches or crashes in a way the other steps don't fix. Without CUDA Graph, expect longer chunk times, so check the [Audio row](#the-audio-row) again.

## Keep your changes

Every launch re-applies `config/audio.json` and the preset, so a change made in the window lasts only if you press "Save settings" (bottom row of the window) before you close it or pick another voice. "Save settings" writes:

- Pitch, formant, Index Rate, loudness factor and pitch detection algorithm to the active preset (the one shown in "Voice").
- Response threshold, Sample length, Fade length and Extra inference time to `config/audio.json`, for every voice. If the active preset has its own value for one of them, that value in the preset is updated instead.

It never writes model paths, devices or labels, and the files keep their layout. The status next to the button reads "Saved", "No changes" or "Save failed" (with a beep; the console says why).

Picking another voice in the "Voice" list replaces unsaved slider changes with that preset's saved values, as a relaunch would, so save first.

Editing the files by hand still works, and is the way to change `sg_wasapi_exclusive`, `sr_type` or the devices:

1. Close the window.
2. Put the values in the right file with a text editor:
   - Voice values (`pitch`, `formant`, `index_rate`, `rms_mix_rate`, `f0method`) go in the preset's `"settings"`, for example `config/presets/ex02.json`.
   - Timing and gate values (`block_time`, `crossfade_length`, `extra_time`, `threhold`) go in `config/audio.json`, for every preset. To override one for a single voice, add the key to that preset's `"settings"`.
3. Write plain JSON: `12`, not `+12`, and `0.5` with a dot. `f0method` must be `"rmvpe"`, `"fcpe"` or `"pm"`, in quotes.
4. Run `launch.bat` (or `launch.bat -Preset <id>`) again. The console shows the preset it loaded, for example `Preset : ex02 - Expresso ex02 - custom voice (e200, full index)`. Invalid JSON, a missing voice file or an unknown `f0method` gives an `ERROR:` line and a pause.

To keep the original preset and save your values as a new one, see [Switching voices](../README.md#switching-voices).

Back to the [README](../README.md).
