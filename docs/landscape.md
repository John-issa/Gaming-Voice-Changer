# Voice-changer landscape check

This is a dated log of what our setup has been compared against, so later checks only need to look for what is new or changed. Projects change quickly: a "no" here can flip when a project ships a release, fixes a bug or changes its license. That's why each row says what would change the verdict. Add a new `## Check YYYY-MM-DD` section at each re-check rather than editing old ones.

**Rules the stack must meet:** free or one-time purchase; no account, subscription or cloud; runs offline on Windows; no real-person voices. **Priority:** quality first, then latency.

## Current stack
- **Engine:** official RVC WebUI integrated package 2.3.260718 (2026-07-21, MIT), running `realtime_gui.py` with CUDA Graph and FP16, plus our add-on for hotkeys, presets, mute and save, index retrieval with rows read on demand and nprobe at least 4 (`vcgui/retrieval.py`), and the Audio health row (`vcgui/diagnostics.py`). As of 2026-09-27 the local realtime files are byte-identical to upstream main.
- **Voices:** `ex02` (default), a custom RVC v2 48 kHz model trained on ~4.5 h of Meta Expresso speaker ex02; since 2026-09-29 also `ears-p033` (female, low register) and `ears-p105` (male), each trained on ~1 h of one EARS speaker (TITAN-Medium 48k, 400 epochs, e200 picked). ex02 details: Base TITAN-Medium 48k, 200 epochs, rmvpe pitch, ContentVec embedder, HiFi-GAN-NSF vocoder, full faiss index (stored nprobe 4).
- **Audio chain:** headset mic -> RVC -> VB-CABLE -> Overwatch voice chat, on Windows 11 with an RTX 4080 SUPER, Ryzen 9 9950X and 64 GB RAM.
- **Settings:** block 0.25 s, fade 0.15, extra 4.0, WASAPI shared mode, the default since 2026-09-29 (the 2026-09-27 check used block 0.75; `ex02-reference` keeps 0.75). About 0.6 s estimated; the ~3 s figure in that check was the GUI's buffer-capacity formula, not a measurement.

## Check 2026-12-20

> **Start with the [implementation results](#follow-up-2026-12-20-results).** They update the initial review below with the memory measurement, revised timing recommendations and local VCClient tests.

**Keep the pinned engine and the three custom voices.** Try a shorter Fade length first. The most promising new host is VCClient 3 on the CPU. A change to how RVC reads its voice index could save more than 2 GiB on `ex02`. All three ideas reuse the trained models.

This review covers 2026-11-22 through 2026-12-20, with earlier changes since September labeled separately. The tests below used the installed engine. I reviewed alternative hosts through their releases and source. I did not install them, record a microphone, or run a game. The September estimates about buffering and the case for a new audio pipeline are superseded by the checks below.

### What changed the recommendation

**1. Try Fade length 0.08, then 0.05, keeping Sample length at 0.25.** The [engine caps the crossfade at 40 ms](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/blob/81eed5e/realtime_gui.py#L596-L650). Above that, the slider changes how much future audio the model sees. Reducing it can move speech earlier while keeping four conversions per second. Listen for clipped word starts, rough joins, breaths and loud callouts before saving. Keep 0.15 if the alternatives sound worse.

| Fade length | Offset in rendered audio, ms (p057 / p097 / p105) | Earlier than default | Click / dropout flags across clips |
|---|---|---|---|
| 0.15, current | 155 / 155 / 155 | — | 1 / 1 |
| 0.08 | 86 / 80 / 87 | 68–75 ms | 0 / 0 |
| 0.05 | 55 / 52 / 52 | 100–103 ms | 0 / 0 |

I rendered three 15-second EARS samples from `captures/voice-options` through [rt_render.py](../tools/rt_render.py) with `--preset ex02`, varying only `--set crossfade_length=…`. Offset is the best correlation of input and output loudness envelopes over 0–250 ms (1 ms RMS windows, floor −60 dB). [artifact_scan.py](../tools/artifact_scan.py) used `--block-time 0.25 --grid-offset 0`. No output clipped. The detector can flag natural speech. These offsets **exclude device buffering, inference time, VB-CABLE and the game**. They establish a timing change, leaving perceived quality and live delay to test.

**2. Fix retrieval on the downloadable VCTK voices.** The [live search](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/blob/81eed5e/infer/rtrvc.py#L251-L276) skips the index for an entire block when one frame returns fewer than eight neighbors. I replayed the same 60 blocks of ContentVec queries from the p105 sample against each index (21 frames per block). With the stored `nprobe=1`, **23 of 420** block searches across the seven default VCTK voices fell short, including 7/60 on p249. The optional blend missed 3/60. With `nprobe=4` in memory, all eight passed every block. The three custom indexes already use 4 and had zero misses. This reproduces [RVC #2864](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/issues/2864) on one clip. Test a runtime override on VCTK only, log missing neighbors and check CPU cost. Keep the verified downloads intact.

**3. Reduce memory at model load.** [RVC #2892, Dec 16](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/issues/2892) proposes retrieving just the matched vectors for offline inference. The [live path](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/blob/81eed5e/infer/rtrvc.py#L84-L90) also duplicates the index on load and [when re-enabling it](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/blob/81eed5e/infer/rtrvc.py#L141-L146). On `ex02`, that float32 array is 740,100 × 768 × 4 bytes, **2.12 GiB**.

I replayed 60 real query batches from p105 through both FAISS paths (bundled 1.14.3, four threads, k=8, nprobe=4, alternating order after warm-up). `search_and_reconstruct` matched the distances, IDs and weighted feature arrays exactly on all 60. Median search plus weighting was 8.45 ms with the duplicate and 8.46 ms with on-demand retrieval. The gain is potential memory savings. Actual process memory and whole-output parity still need verification. Favor an upstream change or isolated adapter with fallback for other index types. Avoid patching the installed engine.

### Performance baseline and gaps

A separate [paced render](../tools/rt_render.py) on this RTX 4080 SUPER used the 15-second p105 clip, `--preset ex02 --realtime --set block_time=…`, full index, fade 0.15 and context 4.0. The table shows one run per setting and excludes the renderer's first block. All stayed below the project's 70% limit.

| Block, ms | Median processing, ms | p95, ms | Worst, ms | 70% limit, ms |
|---|---|---|---|---|
| 250 | 24.8 | 30.1 | 72.4 | 175 |
| 200 | 25.1 | 29.2 | 64.1 | 140 |
| 150 | 22.5 | 27.4 | 62.0 | 105 |
| 100 | 22.2 | 26.5 | 55.7 | 70 |

This run was faster than the older paced measurement in the renderer's header. GPU clocks were uncontrolled and Overwatch was absent. A 100 ms block also requires ten conversions a second. Try 200 ms separately after the fade test.

- [Audio settings](../config/audio.json) and the [preset](../config/presets/ex02.json) give a **250 ms** block and **175 ms** target. The [test sheet](perf-testing.md), [tuning guide](tuning.md), [Overwatch notes](overwatch.md) and [monitoring instructions](windows-audio.md) still contain old 750 ms or three-second guidance. The [README](../README.md) estimate of roughly 0.6 s is provisional. The GUI uses reported buffer capacity. The results table is empty.
- [The callback wrapper](../vcgui/app_extras.py#L144-L163) passes through audio status without counting problems. Collect input overflow, output underflow, p95/p99 callback times and missed deadlines. Report outside the audio thread. A smaller nonzero Index Rate still runs the full search. Compare 0.5 against zero to isolate its cost.
- Before changing defaults, run [measure-delay.ps1](../scripts/measure-delay.ps1) five times at startup and again after a match. Compare median and range. Keep the same FPS cap for three runs per condition and require 1% lows of at least 120 FPS, clear callouts and no recurring stutter. Check mute through unmute, raw bypass, hotkeys and offline restart. Only revisit the audio queue redesign if delay grows or underruns persist.

### New alternatives worth testing

**[VCClient 3.0.0, Dec 20](https://github.com/w-okada/voice-changer/releases/tag/v.3.0.0) is the first comparison to run.** The MIT rewrite supports local RVC v2 on Windows, with CPU or DirectML. CPU could free GPU time for Overwatch. [The author's results](https://github.com/w-okada/voice-changer/blob/d9867ed5/README_en.md#conversion-speed-compared-with-v1) of 30.1 ms CPU and 11.2 ms DirectML are processing medians on a 7900X and RX 7900 XTX, with an 80 ms chunk, a 40 kHz model and no index. Our full-index 48 kHz setup needs its own test. [One RTX 3060 report](https://github.com/w-okada/voice-changer/issues/1698) describes a DirectML startup failure. The 4080 SUPER remains untested.

1. Compare in isolation. The unsigned release fetches [shared HuBERT and RMVPE assets](https://github.com/w-okada/voice-changer/blob/v.3.0.0/src/apps/server-core/src/shared.rs) on first use (~360 MB). The [checkpoint metadata](https://github.com/w-okada/voice-changer/blob/v.3.0.0/src/engines/rvc/include/rvcn/model.hpp#L253-L298) and [index layout](https://github.com/w-okada/voice-changer/blob/v.3.0.0/src/engines/rvc/include/rvcn/index.hpp#L66-L132) match the documented formats for all three voices. Try `ears-p033` first (+7, 407 MiB index). For `ex02` (+12), the 2,214 MiB index exceeds the [2,048 MiB default](https://github.com/w-okada/voice-changer/blob/v.3.0.0/src/apps/vcclient-server/src/main.rs#L38-L40). Use `vcclient-server.exe --max-index-mb 2400` locally and verify 740,100 vectors loaded.
2. Start with CPU, then compare DirectML if needed. Set `index_ratio=0.5` explicitly (defaults to zero), `protect=0.5` (off), `chunk_sec=0.25` and `context_sec=4` via [PATCH /api/v1/settings](https://github.com/w-okada/voice-changer/blob/v.3.0.0/src/apps/vcclient-server/docs/api.md#L116-L178). The [GUI](https://github.com/w-okada/voice-changer/blob/v.3.0.0/src/apps/gui/src/views/Controls.tsx#L614-L636) stops at 2 s of context. Check index time, dropped audio and missed deadlines. Then shorten context and chunk independently. Test consonant protection separately.
3. Compare level-matched clips blind. The new host has a backlog limit and raw passthrough, but I found no equivalent for the preset's loudness mix or the add-on's global hotkeys and mute that discards speech. Verify those behaviors before considering a switch.

| Other development | Why it matters here |
|---|---|
| [RVC Studio 3.2.2, Dec 20](https://github.com/Mavic-png/rvc-ui-/releases/tag/v3.2.2) | Separates application and device underruns, adds an adjustable output buffer and game mode. Useful design reference. Its game test simulated stalls, and its extra voice processing complicates a quality comparison. |
| [Resona 0.3.0, Dec 11](https://github.com/fr0z3en/resona-ai-voicechanger/releases/tag/v0.3.0) | MIT Windows alpha with 48 kHz RVC import, retrieval and DirectML. [The author](https://github.com/fr0z3en/resona-ai-voicechanger/tree/v0.3.0#performance) reports a 450–470 ms UI estimate with a 40 kHz voice. Full-size `ex02` and actual cable delay need verification. |
| [MeanVC2 ONNX, Dec 1](https://huggingface.co/moonbox-dev/MeanVC2-ONNX) and [OpenMic 0.22, Dec 14](https://github.com/DevanMetz/openmic/releases/tag/v0.22.0) | An accessible way to audition 16 English voices with a different local model. OpenMic's [built-in RVC path](https://github.com/DevanMetz/openmic/blob/v0.23.0/docs/guide.md#ai-voice-experimental) expects 40 kHz ONNX. Keep separate from the 48 kHz presets. |
| [StreamVoiceAnon+ v0.2, Nov 26](https://github.com/Plachtaa/StreamVoiceAnon/releases/tag/v0.2.0), [CaDiS, Nov 28](https://arxiv.org/abs/2611.38447), [Bargum et al., Dec 17](https://arxiv.org/abs/2612.28111) | New checkpoints for expressive anonymization, streaming diffusion with no look-ahead, and improved zero-shot speaker matching respectively. None provides a verified Windows replacement for these trained voices. The 286 ms figure in CaDiS measures time to the first TTS packet. |

**Other rechecks since September.** The [official release](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/releases) is still 2.3.260718. I compared the installed GUI, live inference, HuBERT and CUDA Graph files byte for byte with [upstream](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/tree/81eed5e). All four match. [VST backlog issue #2859](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/issues/2859) remains open. [Applio 3.7.2, Nov 19](https://github.com/IAHispano/Applio/releases/tag/3.7.2) now has [realtime formant controls](https://github.com/IAHispano/Applio/blob/3.7.2/tabs/realtime/realtime.py) and SwiftF0. Worth a pitch comparison if noisy speech is a problem. I could not verify full index support for [vc-rs 0.5.5](https://github.com/shirohata/vc-rs/releases/tag/v0.5.5). [StyleStream 2.0](https://github.com/Berkeley-Speech-Group/StyleStream2.0) still lists inference code and weights as forthcoming.

### Budget options

US prices checked Dec 20. The first two advertise local use without a separate app account. Both still involve a store account to buy, so skip them if the no-account rule includes the store.

| Product | One-time cost | Trade-off |
|---|---|---|
| [Simple Voice Changer](https://store.steampowered.com/app/4989960/Simple_Voice_Changer/) | **$5.99** (sale ends Jan 4), normally $9.99 | Best paid option to investigate. Imports RVC models and indexes. [1.5.5](https://store.steampowered.com/news/app/4989960/view/694280806181372070) added clarity, loudness, expression and size controls in December. The [vendor](https://simplevoicechanger.io/how-voice-changers-work/) quotes ~300 ms for GPU RVC. The 75–85 ms figure is for built-in Beatrice voices. Confirm 48 kHz and large-index support first. [Automatic mic switching](https://store.steampowered.com/news/app/4989960/view/677389277779198736) may disturb this repo's existing routing. |
| [Aiviel Local AI VoiceShift](https://apps.microsoft.com/detail/9n9w1x8445s3?gl=US&hl=en-US), updated Nov 25 | $9.99, seven-day trial | Local conversion with a short reference clip after a ~1.6 GB model download. No documented import of our RVC checkpoints and indexes. |
| [VoiceChange](https://voicechange.io/plans) and [Echo Live](https://voicechanger.live/changelog) | $25 lifetime for VoiceChange. Echo price unverified | Account or upload requirements conflict with the project. Echo gates custom imports behind [Pro](https://voicechanger.live/terms). |

**Spend $0 for now.** The fade and retrieval tests apply directly to this installation. Reconsider a host switch after a blind listening win or a repeatable improvement in game performance or live delay at equal quality.

## Follow-up 2026-12-20: results

**Keep RVC on the GPU, now with the retrieval adapter and the Audio row.** Timing defaults stay block 0.25 / fade 0.15 / extra 4.0 until the owner has listened and played; nothing in `config\` changed. Numbers are *offline-measured* unless marked *source-read* or *vendor claim*; none was measured live or in a game.

### Built and verified

**Retrieval adapter, [`vcgui/retrieval.py`](../vcgui/retrieval.py), on by default.** It hooks the engine's import of `infer.rtrvc` with no engine edits; inference runs in the launcher's own process (*source-read*), so this covers live use.
- `ON_DEMAND = True` reads only the matched rows instead of keeping a 2.12 GiB copy. ex02 output is bit-identical to stock (seeded, both clips), private memory is 2,160.9 MiB lower, and paced timing is unchanged. If the load-time check fails, the engine keeps its copy; if a read fails later, the copy is tried once, and if that fails too, those blocks use no index.
- `MIN_NPROBE = 4` searches at least 4 index lists. Skipped blocks on the seven VCTK voices fall from 23 and 35 of 427 (two clips) to 0, and on all-F from 3 and 6 of 61 to 0, for at most 0.12 ms per block. **Caveat:** it changes the sound of the VCTK voices and the all-F blend slightly in every block (features move about 12%). The three custom voices already store 4 and are unaffected.
- **Rollback:** `ON_DEMAND = False` and `MIN_NPROBE = 0` at the top of the file give stock retrieval. A `[retrieval]` console line shows which is active.

**Correction to item 3 above:** rows are read through the IVF direct map (`reconstruct_batch`, 5.6 MiB of id map on ex02) after the engine's own `search()`, which keeps distances and ids identical by construction. `search_and_reconstruct` ranked one of 2,356 replayed block searches differently (vctk-p231, nprobe 4); why is inferred, not checked in the faiss source.

**Audio row, [`vcgui/diagnostics.py`](../vcgui/diagnostics.py).** Every audio callback is timed, and the PortAudio status flags, slow blocks (over 70% of the block) and missed blocks are counted from each Start, for about 0.27 µs per callback. A colored badge (OK, NEAR LIMIT, STUTTER, DELAY? and others) sits next to median / p95 / p99 over the newest 240 blocks, the worst block and the counts since Start, and any index skips. The `[audio]` stop line also goes to `captures\audio-sessions.log`, with the voice that produced the audio even after a live switch. DELAY? (output underflows since Start) rests on reasoning, not measurement.

**Index cost on ex02** (paced, block 0.25), answering the gap above: Index Rate 0.5 costs +9.8 ms median (26.54 against 16.74 ms at 0) and about 2.2 GiB of memory; any nonzero rate runs the full search (*source-read*).

### Fade length and Sample length

Four voices (ex02, ears-p033, ears-p105, vctk-p249), 15 clips each including the owner's recording; the controls are a repeat of the default and the input shifted 70 ms. Above 0.04 the slider only changes the model's lookahead, fade minus 40 ms (*source-read*), so it moves the delay almost one for one.

| Sample / Fade | Offset, ms (4 voices) | Word starts >3 / >6 dB weaker, of 316 | ex02 1–3 kHz vs default, dB |
|---|---|---|---|
| 0.25 / 0.15, default | 155–156 | controls: repeat 5 / 0, shifted 21 / 2 | — |
| **0.25 / 0.08** | 85 | 26 / 8 | +0.01 |
| 0.25 / 0.05 | 55–56 | 34 / 12 | +0.10 |
| **0.20 / 0.10** | 105–106 | 22 / 2 | +0.04 |
| 0.20 / 0.05 | 55–56 | 66 / 25 | −3.91 |
| 0.15 / 0.15 | 155–156 | 13 / 1 | −0.01 |
| 0.15 / 0.08 | 85–87 | 45 / 15 | −5.85 |

The expected live delay is one block plus the offset plus the time to convert a block. By the GUI formula (block + fade + 0.01 s, before device buffers, not measured live), the default is 0.41 s, 0.25 / 0.08 is 0.34 s (70 ms earlier), and 0.25 / 0.05, 0.20 / 0.10 and 0.15 / 0.15 are 0.31 s (100 ms earlier). For those four, clicks, joins, spectrum and pitch stayed at the shifted control's level, and paced ex02 kept a median of 20.0–24.7 ms at every block size.

**The darkening edge.** On ex02, once block + fade drops below about 0.30 s, the voice turns darker and quieter (1–3 kHz down 0.5 to 6 dB). It needs the index on (gone at Index Rate 0); extra time, the retrieval path, FCPE and CUDA Graph are ruled out. The other voices moved −0.04 to −0.35 dB at the candidate settings. Judge the tone on your own callouts.

**Suggested live trial, owner's choice:** Fade length 0.08 at Sample length 0.25 (about 70 ms earlier offline); second step Sample length 0.20 with Fade length 0.10 (about 100 ms). Not recommended: block 0.15 with a fade below 0.15, block 0.20 with a fade below 0.10, any fade below 0.05. Blind pack: `captures\fade-block-ab\` (open `index.txt` first). This replaces the check's "then 0.05" second step: 0.20 / 0.10 saves the same 100 ms with word starts at the control's level (22 and 2 of 316 against 34 and 12 for fade 0.05). The check's reference to "the older paced measurement in the renderer's header" means the ~110 ms figure that header carried until this round; it now gives the current paced figures.

### VCClient 3.0.0 trial

**Installed and verified** in `downloads\vcclient3\`: the official v.3.0.0 release (w-okada, MIT), zip matching GitHub's digest, unsigned; only the headless `vcclient-server.exe` was used, with HuBERT and RMVPE matching their pinned hashes. All four voices imported as byte-identical copies, ex02 with all 740,100 vectors (`--max-index-mb 2400`). The output is real converted speech (ears-p033 exactly +7.00 semitones) and uses the index. **Offline:** in about 70 minutes with a dead proxy set, only loopback traffic was seen. *Vendor claim:* it only downloads shared models, samples and NVIDIA libraries.

**CPU timing** (ears-p033, 30 s clip, chunk 0.25, context 4, index 0.5, with this PC's usual background load):

| Threads | p50, ms | p99, ms | Problems per run |
|---|---|---|---|
| 4, unpinned (author default) | 183.7–192.5 | 270.3–336.4 | 9–25 misses, up to 710 ms of input dropped |
| 4 on CPUs 0,2,4,6 | 182.1–208.5 | 201.9–221.1 | 0–1 misses |
| **8 on CPUs 0,2,…,14** | 99.6–109.6 | 103.7–116.1 | none in 4 runs |

With 4 seconds of context, both 0.10 and 0.15 s chunks missed deadlines in these CPU runs, even with 8 pinned threads.

**Per voice** (151.6 s set; no VCClient misses on 8 pinned threads, no RVC block over 70%):

| Voice | VCClient CPU p50 / p99, ms | RVC GPU p50 / p99, ms |
|---|---|---|
| ears-p033 | 96.5 / 105.9 | 18.1 / 20.8 |
| ears-p105 | 95.6 / 104.0 | 17.8 / 20.2 |
| vctk-p249 | 91.3 / 98.3 | 17.1 / 19.2 |
| ex02, full index | 96.6 / 105.7 | 22.3 / 25.1 |

**DirectML** on the 4080 SUPER worked first time: p50 20.2 ms, 0 misses, +1.17 GB of GPU memory, output close to the CPU's (−57.7 dB residual). One brief run.

**Delay, not measured live.** VCClient's join adds 0.062 s (*source-read*; measured 58–61 ms), RVC's about 0.155 s (measured 154–158 ms). Adding a chunk and the compute time, before device buffers: VCClient on the CPU about 0.41 s (0.25 + 0.062 + 0.10), on DirectML about 0.33 s; RVC about 0.43 s (0.25 + 0.155 + 0.02).

**Objective quality is close:** no clipping; VCClient against RVC, spikes 146 vs 134, dropouts 4 vs 3, f0 within 1 semitone 0.950 vs 0.955, equal octave errors. They do differ beyond run-to-run noise (spectral distance 4.40 dB, 3.65 with RVC's loudness mix off, floor 2.2), so the blind pack `captures\vcclient3-ab\` decides; pairs 09–12 are the owner's voice.

**Feature parity** (VCClient *source-read* unless marked *measured*):

| Feature | RVC + our add-on | VCClient 3.0.0 |
|---|---|---|
| Global hotkeys, mute that discards speech | yes | none |
| Formant, loudness mix, noise gate | yes | none |
| Consonant protect | no (realtime) | yes |
| Raw passthrough | "Input voice monitor" mode (the mic still passes through the engine) | yes, bit-exact (*measured*) |
| Full ex02 index | rows on demand | yes (*measured*) |
| VCTK index misses | none at nprobe 4 | weight 0 per frame, the file's nprobe (p249: 1) |
| Health counters | Audio row | `status.perf`: misses, dropped input, device over/underruns |

**Verdict: keep RVC on the GPU.** On the CPU, VCClient needs 8 pinned threads, gives about RVC's delay and lacks the hotkeys, mute, loudness mix, formant and noise gate. DirectML would be about 0.1 s faster than today's default but uses the GPU like RVC, and RVC's shorter fade recovers most of that for free. The install stays in `downloads\vcclient3\` as a known alternative until the blind listening; it is not a default and not a launcher fallback. The known-good fallback remains stock retrieval plus the locked `ex02-reference` preset. **It flips if** the owner prefers VCClient in the blind pack on their own voice (pairs 09–12), or a match shows RVC costing FPS 1% lows that VCClient on the CPU does not.

**For the new GUI (T18):** build it as planned, over the RVC add-on with no engine edits, behind an engine-neutral boundary (voice/preset, Start/Stop, Converted / Original / Muted, levels, Audio health counters) so a VCClient HTTP backend could be added later without a redesign. Show the Audio badge and retrieval skips prominently. Hotkeys and the mute that discards speech stay in the add-on; VCClient has neither.

### VCClient live trial (optional, owner)

Only after the blind listening. Close the RVC voice changer first, so only one converter writes to CABLE Input. Window 1, from the repo folder:

```powershell
& .\downloads\vcclient3\vcclient-3.0.0-windows-x86_64\vcclient-server.exe --data-dir "$PWD\downloads\vcclient3\data" --rmvpe "$PWD\engine\assets\rmvpe\rmvpe.pt" --no-auto-download --max-index-mb 2400 --listen 127.0.0.1 --port 18888
```

Window 2 (put the Maxwell Chat mic and CABLE Input ids from the device list into the route line):

```powershell
$b = "http://127.0.0.1:18888/api/v1"
Invoke-RestMethod "$b/audio/devices" | ConvertTo-Json -Depth 6
Invoke-RestMethod -Method Post "$b/models/ex02/select?wait_ms=120000"
Invoke-RestMethod -Method Patch "$b/settings?wait_ms=180000" -ContentType application/json -Body '{"pitch_shift":12,"index_ratio":0.5,"protect":0.5,"chunk_sec":0.25,"context_sec":4.0,"crossfade_sec":0.05,"sola_sec":0.01,"backend":"cpu","threads":8,"cpu_affinity":[0,2,4,6,8,10,12,14],"max_backlog_sec":0.4,"passthrough":false}'
Invoke-RestMethod -Method Put "$b/route?wait_ms=60000" -ContentType application/json -Body '{"input":"mic","input_device":"<mic id>","input_exclusive":false,"output":"speaker","output_device":"<CABLE Input id>","output_exclusive":false,"monitor_device":null}'
Invoke-RestMethod -Method Post "$b/start?wait_ms=300000"
(Invoke-RestMethod "$b/status").perf   # now and then while talking for about 10 minutes
# measure the delay and play the match here, then:
Invoke-RestMethod -Method Post "$b/stop?wait_ms=30000"
Invoke-RestMethod -Method Put "$b/route?wait_ms=60000" -ContentType application/json -Body '{"input":"ws","output":"ws","monitor_device":null}'
```

Pass: `deadline_misses` and `input_dropped_ms` stay 0, device over/underruns stay flat, no warble at joins, a delay no worse than RVC's (`scripts\measure-delay.ps1` five times each, one converter at a time) and no FPS 1% low drop over one match each. There is no mute; a settings PATCH of `{"passthrough":true}` sends the raw mic. The route persists, so put it back before closing the server with Ctrl+C.

### Not verified, needs the owner

- Blind listening of `captures\fade-block-ab\`, `captures\vcclient3-ab\` and the nprobe 1 vs 4 pairs in `captures\retrieval\`; the Fade 0.08 trial; the real delay through WASAPI and VB-CABLE (`scripts\measure-delay.ps1`).
- The Audio row in the real window and whether DELAY? means real delay; live memory and `[retrieval]` lines; a match with FrameView (FPS 1% lows, the badge under game load).
- VCClient live: devices, delay, in-game FPS, a cold-cache ex02 index load, SmartScreen on first launch.

### Unexplained

- **One 626 ms stall** in one paced ex02 run at block 0.25 (189.1 ms of it index search), not reproduced. Other CPU jobs or paging of the on-demand index are possible; neither was checked.
- **The darkening** below block + fade 0.30 s on ex02 with the index on: cause not identified.

## Check 2026-09-27

This check re-verified the 2026-09-24..26 comparisons and added new entries; rows marked "(prev.)" were already compared then. Sources were GitHub, Hugging Face, arXiv, AI Hub docs and vendor sites. Reddit was not checked. Latency figures are author claims or code-derived estimates unless marked measured.

| Candidate | Type | Latest seen | Verdict vs our stack | Re-check trigger |
|---|---|---|---|---|
| Official RVC WebUI realtime_gui (ours) | Engine | 2.3.260718 (2026-07-21; 7z re-upload 07-23; last commit 08-04) | Baseline; still the best-quality host | New tag/package on GitHub or HF lj1995 |
| Official RVC Realtime VST2/VST3 | Engine (plugin) | HF zip 2026-08-01; source 2026-08-03; not in our local install | Same sound, ~1.5-1.6 s est. at block 0.75. A/B bench only: bug #2859 (permanent backlog after GPU overload), context max 3 s, no hotkeys | #2859 fixed |
| Applio realtime (prev.) | Engine | 3.6.5 (2026-09-19); commits to 09-27; README says maintenance mode | Worse: no formant, no CUDA Graph, documented realtime bugs, repeats old audio when the GPU is late | 3.7 or realtime formant |
| vc-rs (shirohata) | Engine (Rust, ONNX/TensorRT) | v0.5.2 (2026-09-22) | No .index support, no formant; author measured ~0.47-0.58 s with underruns | Adds faiss .index support |
| rvc-realtime (Ramo-Inc) | Engine (Rust port) | v0.1.10-alpha (2026-09-21) | No .index, license undecided, alpha; 48k tested only with random weights | License + index + real 48k test |
| niel-blue RVC-Realtime-GUI | Engine (wrapper, MIT) | HF build 260914 (2026-09-14) | Same sound. Its ASIO-input route is truly decoupled (our mic would need FlexASIO); no output prefill. Useful A/B and reference code | Published latency numbers |
| VoxWeave | Engine (wrapper) | v0.2.0 (2026-08-13), push 09-21, AGPL-3.0 | Same algorithm; convenience only | Measured gain |
| Meloie (sstina) | Engine | Last commit 2026-06-15 | Abandoned; only its F0 quantile-mapping idea is worth borrowing | Activity with evidence |
| RvcStudio, RVC-Fabric, Phamu Ed., OpenVoiceChanger | Engine (wrappers) | Aug-Sep 2026 | Same engine, 0-25 stars | None expected |
| w-okada VCClient / deiteris / tg-develop (prev.) | Engine | 2.2.2-beta (~Aug 2025; only CLA-bot commits since, latest 2026-09-26) / b2332 (2024-12-07) / b2397 (2025-10-27) | Dormant | Any new release |
| Vonovox (prev.) | Engine (closed) | v1.6.9 (2025-09-07) | Closed source, Patreon extras | Open-sourced |
| Echo Live (Escalera Labs) | App (closed RVC) | Beta 2026-04-15, May 2026 update | Importing our own model needs the Pro plan; uses online account services | Free offline import |
| Beatrice v2 (prev.) | Engine + voices | VST 2.0.0-rc.3 (2025-08-24), trainer rc.0 (2025-08-31) | CPU ~50 ms but less realistic; JP voices | Trainer release, English voices |
| RVCv3 base | Model | Unreleased (README promise) | n/a | Release on GitHub/HF |
| Seed-VC + seed-vc-realtime fork (prev.) | Model + engine | Upstream archived 2025-11-21; fork active 2026, 1 star | Default model is zero-shot tiny at 22 kHz; no evidence against a trained RVC model | Fine-tuned 44.1k realtime evidence |
| StreamVoiceAnon / SVA+ (prev. tested) | Model | SVA+ arXiv 2603.06079 (2026-03-06) | Lost our ear test; SVA+ targets anonymization; no pitch control | Target-VC checkpoint + pitch |
| MeanVC 2 (prev.) | Model | arXiv 2606.09050 (Jun 2026) | 16 kHz | 24k+ variant |
| LLVC, StreamVC ports, Chatterbox VC (prev.) | Model | as of 2026-09-24 | 16 kHz or not better | Major new release |
| X-VC (SJTU) | Model | arXiv 2604.12456 v2 (2026-09-04), weights on HF | 16 kHz, zero-shot, speaker SIM ~0.62 | 24k+ or fine-tuning |
| Zero-VC (Amphion) | Model | arXiv 2606.20218 (2026-06-18) | Demo only, no code | Code/weights |
| Vevo2, Kanade, LinaCodec | Model | Vevo2 code 2026-03-25 (CC-BY-NC-ND); Kanade 2026-02; LinaCodec ~2026-01 (unverified) | Offline, not streamable | Streaming mode |
| SynthVC, RT-VC, TVTSyn, Conan, SDP-Codec, GenVC | Model (papers) | 2025-2026 | No usable weights, 16 kHz, or no realtime client | Weights + 24k+ |
| DDSP-SVC | Model | 5.0 (2025-02-08); 6.3 branch Jan 2025 | Stale, singing-focused | New release |
| SoulX-Singer-SVC, Phoenix TTS, OpenVoice V2, CosyVoice 3, IndexTTS-2.5 | Offline/TTS | 2024-2026 | Not realtime VC | n/a |
| TTS-as-training-data (Kokoro idea, MLX-RVC-Serena-E70) (prev.) | Data idea | Serena 2026-09-05 | Rejected: synthetic voice; Serena is Apple-only format | n/a |
| TITAN-Large | Base model | Never released (repo 2024-08-19) | Keep TITAN-Medium, which likely includes ex02's read speech (unverified) | A "large" folder appears |
| KLM9 / KLM-X-10 / KpopUniverse | Base model | KLM9 2026-03-08, X-10 2026-05-08 (32k only) | Singing-focused, 32k, unclear or NC licenses | 48k speech version |
| Ov2Super | Base model | 32k/40k only | No 48k | 48k release |
| Convbased-Studio pretrains | Base model | 2025-11-11 | No quality evidence; VCTK/Chinese data. The 48k variants confirmed are BigVGAN; sources disagree on a 48k HiFi-GAN variant (unverified) | Evidence + official-GUI-compatible 48k |
| Aurora v2, VocalCore, GuideVocalPretrain | Base model | Politrees mirror ~2026-09-22 | Undocumented origin and license | License + docs |
| Spin-v2 embedder | Embedder | Applio 3.6.5; dr87/spinv2_rvc 2025-12-05 | Sidegrade at best; needs an engine patch + full retrain; anecdotal evidence | 48k Spin-v2 HiFi-GAN base or blind A/B |
| RefineGAN vocoder | Vocoder | Applio 3.6.5 | 24k/32k only, Applio-only | 48k + official GUI support |
| MRF HiFi-GAN, BigVGAN, SiFiGAN, RingFormer | Vocoder | Forks only; codename-rvc-fork-4 returns 404 | No evidence; won't load in our engine | Official support |
| Multi-speaker training | Training | RVC git 2026-08-04; Applio 3.6.5 | Aimed at small datasets | n/a |
| More epochs (>200) | Training | n/a | Small gain at most; AI Hub warns more epochs can hurt robustness on mic input | Only if retraining anyway |
| SwiftF0 pitch | Pitch extractor | Added to Applio 2026-09-27 (swift-f0 0.3.0) | Paper: better than RMVPE on noisy speech, gap not significant overall; not in official engine | Official engine support |
| Antinode Shift (ex-Supertone) (prev.) | Commercial | v2.1; ownership moved in 2026 | Account required; the $149.99/voice perpetual licence is still account-tied | Works without sign-in |
| Vocoflex (prev.) | Commercial | 1.0.3, $199 | Government-ID check; singing-focused | ID check dropped |
| Voicemod (prev.) | Commercial | V3 (2026) | Login + always online; users report AI voices degraded Jul-Sep 2026 | Offline mode |
| Voice.ai (prev.) | Commercial | Pricing 2026-09-27 | Account + credit subscription | n/a |
| Paravo v3.0 | Commercial | 2026-06-30 | Google login (unverified for v3); JP anime-style voices | English adult voices, no login |
| Auto-Tune Metamorph v1.1 | Commercial plugin | 2026-08-03 | Singing DAW plugin; would run the same RVC models | n/a |
| SoundID VoiceAI, Voidol3, Altered, Dubbing AI | Commercial | 2024-2026 | Render-only, character voices, or subscription | n/a |
| Voice Changer AI Engine (OverStudio, Steam) | Commercial | "Coming soon" | Nothing verifiable | Release |
| Downloadable female RVC/Beatrice voices (prev.) | Voice models | HF uploads to 2026-09-27 | None both better and rights-clean in English | Rights-clean English adult female release |
| NVIDIA Broadcast | App | 2.2.1 | Has no voice conversion | n/a |
| FlexASIO / ASIO4ALL | Audio driver | FlexASIO 1.10b (2024-06-02) | No gain on its own; only useful as the input for the niel-blue route | n/a |

**Avoid:** look-alike "RVC-Desktop - Retrieval Voice Conversion 2026" repos (funnydaisy, Mikephyll6). They are README-only and link to external password-protected archives, a common malware-lure pattern.

## Improvements worth trying
- **Main win: decoupled audio I/O in the add-on.** Most of the ~3 s (roughly 60-65%) is PortAudio buffering, because the engine opens its stream with blocksize = the whole RVC block.
  - Wrap `sd.Stream` in `vcgui/hotkey_launcher.py` with no engine edits.
  - The real device stream uses a small buffer; a worker thread gathers block-sized chunks and calls the unchanged `audio_callback`.
  - Output goes through a pre-filled FIFO with a margin of about p99 inference time + 50 ms.
  - A bounded-age drop/reset is required, because the official VST's bug #2859 comes from lacking one.
  - Expected ~1.1-1.3 s at block 0.75 with identical sound (unverified).
  - Reference code: RVC `RVCRealtimeVST/src/WorkerClient.cpp` and niel-blue `tools/audio_fifo.py` (MIT).
  - If the audio glitches because of Python's GIL, move the worker to a subprocess.
- **Zero-code checks.**
  - WASAPI exclusive mode (`sg_wasapi_exclusive`, already covered in `docs/tuning.md`): est. 1.6-2.4 s.
  - To hear the decoupling gain before coding: niel-blue GUI with FlexASIO input, or the official VST in MicVST v1.1.1 (VST3, unsigned). Kushview Element 1.2.0 has no free Windows build, so use 1.1.1.
- **Re-test smaller blocks.** The old 0.25 s chop is not conclusive: commit 567c89b changed block, fade, extra and rms_mix at once, on the older VCTK voices.
  - Render block 0.25/0.35/0.5/0.75 with `tools/rt_render.py` + `artifact_scan.py`, holding fade 0.15 and rms_mix 0.75, then confirm by ear.
  - Keep fade at 0.15: in this engine it is the model's look-ahead (~110 ms). The actual crossfade is capped at 40 ms.
- **A/B extra 4.0 vs 2.5-2.7**, listening to the first words after 5-10 s of silence. RVC issue #1305 and the AI Hub guides report cut onsets above ~1.5-2.7 s. The HuBERT whole-window normalization is a plausible cause (untested).
- **GPU power (user action).** Set "Prefer maximum performance" for `engine\runtime\python.exe` in NVIDIA Control Panel. Optional: raise the GPU scheduling priority to HIGH via `D3DKMTSetProcessSchedulingPriorityClass` (unverified effect).
- **Minor:** A/B index nprobe 4 vs 8-16. Our index already uses 4, which mostly avoids issue #2864.
- **Optional, low confidence:**
  - F0 quantile mapping instead of a flat +12 semitones (idea from Meloie).
  - Spin-v2 retrain.
  - Going past 200 epochs, only if retraining anyway. Keep the logs until an epoch is picked, then delete them.

## Where to look next time
- RVC releases, commits and issues #2859/#2864: https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI/releases , /commits/main , /issues
- RVC packages and VST zip: https://huggingface.co/lj1995/VoiceConversionWebUI/tree/main
- Applio: https://github.com/IAHispano/Applio/releases
- New engines: https://github.com/shirohata/vc-rs/releases , https://github.com/Ramo-Inc/rvc-realtime , https://huggingface.co/niel-blue/RVC-Realtime-GUI
- New RVC repos: https://github.com/search?q=rvc+realtime&type=repositories&s=updated&o=desc
- Base models: https://huggingface.co/blaise-tk/TITAN , https://huggingface.co/Politrees/RVC_resources/tree/main/pretrained/v2/48k , https://huggingface.co/SeoulStreamingStation
- New HF uploads: https://huggingface.co/api/models?filter=rvc&sort=createdAt&direction=-1&limit=40 and https://huggingface.co/api/models?search=beatrice&sort=lastModified&direction=-1
- Community guides: https://docs.aihub.gg/ (realtime and training pages)
- Research: https://arxiv.org/search/?query=streaming+voice+conversion&searchtype=all&order=-announced_date_first (also try "real-time voice conversion")
- Commercial watch: https://antinodeaudio.com/shift , https://parakeet-inc.com/paravo , https://prj-beatrice.com/ , https://voicemod.canny.io , https://store.steampowered.com/app/3187240/
- Reddit (r/RVC, voice-changer threads): not checked on 2026-09-27; include next time.
