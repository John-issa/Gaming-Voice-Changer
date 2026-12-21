# Performance testing

This is the acceptance protocol from the [plan](PLAN.md) (Step 0, Step 5 and Verification). You measure Overwatch without the voice changer, then with it under the same conditions: three runs per condition, all with the same FPS cap. Then you compare the results with the targets below and write your numbers in the [results tables](#results). What has already been measured offline, without the game, is in [Offline results](#offline-results-2026-12-20).

Finish the [Quick start](../README.md#quick-start) first (engine, voices, Windows audio and Overwatch settings) and connect the Maxwell.

## Targets

A condition with conversion on passes when all four hold in each of its 3 runs:

| Check | Pass when | Where it comes from |
|---|---|---|
| 1% lows | "1% Low FPS" of at least 120 | FrameView summary |
| Callouts | Clear: hard-start callouts ("push B", "pick top", "coming") come through whole, with no cut, smeared or late word starts and no crackle | A friend in Group Voice Chat, or the [one-minute recording](#5-one-minute-cable-output-recording) |
| Stutter | No recurring stutter | Your notes, plus "0.1% Low FPS" |
| Audio | The [Audio row](tuning.md#the-audio-row) shows OK after the run: missed, underflows and overflows stay 0 | The Audio row and the `[audio] stopped: ...` line |

The delay is measured but not pass/fail: five `scripts\measure-delay.ps1` runs right after Start and five after the match. The values should be close together, and the median after the match should not be higher than at the start. A higher one means the delay grew during the match (see DELAY? in the [Audio row](tuning.md#the-audio-row)). At the defaults it should be roughly 0.6 s; that is an estimate until you measure it ([why](tuning.md#what-to-expect-from-the-delay)).

If a target fails, change one thing at a time with the [tuning loop](tuning.md#the-tuning-loop), then repeat the three runs with conversion on. Redo the baseline only if you changed something that affects the game by itself (graphics settings, the FPS cap or Hardware-accelerated GPU scheduling). If tuning can't make every target pass, see [If acceptance still fails](#if-acceptance-still-fails).

## Tools (free, no account)

| Tool | Where | Notes |
|---|---|---|
| NVIDIA FrameView (recommended) | <https://www.nvidia.com/en-us/geforce/technologies/frameview/> | "Download Now" is a direct download of `FrameViewSetup.exe`, with no sign-in. |
| Intel PresentMon 2.x (alternative) | <https://github.com/GameTechDev/PresentMon/releases> | Open source (MIT). 2.6.0 was current in September 2026. |
| FFmpeg | `winget install Gyan.FFmpeg`, then open a new terminal | For `measure-delay.ps1` and the one-minute recording. Without it the script stops with `FFmpeg is not on PATH. ...` |
| The Audio row and `captures\audio-sessions.log` | Built in | Chunk times and audio errors for every run ([tuning.md](tuning.md#the-audio-row)). They replace watching the stock "Inference time (ms)" readout. |

Use the same frame-time tool for every run: the two tools' 1% numbers are not the same statistic.

### FrameView

1. Run `FrameViewSetup.exe`. NVIDIA's user guide says to choose **Custom (Advanced)** and tick the box to perform a clean installation.
2. Open FrameView. Under **Benchmark folder location**, click **Browse** and choose where results go (the guide's example is a `FrameView` folder in Documents).
3. **Benchmark hotkey** is Scroll Lock by default. Pick F7-F12, Del or Ins instead if the game uses Scroll Lock.
4. Set **Capture duration** to a fixed number of seconds (for example 60) so every run has the same length. 0 means you stop each run with the hotkey.
5. If the overlay doesn't appear, close RivaTuner Statistics Server (RTSS) or Fraps.

Press the hotkey in the game to capture. The overlay disappears while it records and comes back with a summary. Each run adds a row to `FrameView_Summary.csv` in the benchmark folder (plus a per-frame `FrameView_<exe name>_<date and time>_Log.csv`). Copy **Avg FPS**, **1% Low FPS** and **0.1% Low FPS**. Use "1% Low FPS" (the average of the slowest 1% of frames), not the "1% FPS" column, which is a percentile.

### PresentMon (alternative)

1. Install `PresentMon-2.6.0.msi` from the releases page. Use the Capture Application it installs, not the standalone console `.exe`, which needs an elevated prompt or membership in the "Performance Log Users" group.
2. With the game in the foreground, start and stop a capture with the app's capture hotkey (Ctrl+Shift+K by default in 2.6.0; check the app's hotkey settings), or set a fixed duration.
3. Results go to `%LOCALAPPDATA%\Intel\PresentMon\Capture`: `pmcap-<exe>-<date>-<time>.csv` per frame and `pmcap-<exe>-<date>-<time>-stats.csv` as the summary. If the stats file lacks the 1% statistic, choose it in the app's statistics settings (exact label may differ by version).

PresentMon's 1% figure is a percentile, which tends to read higher than FrameView's "1% Low FPS", so the 120 FPS target is easier to pass with it. Write down which tool you used.

## 1. Prepare

1. Quit the background apps of any commercial voice changer and anything else you won't have open while gaming. Check the notification area and Task Manager.
2. Plan a Practice Range route that includes a fight with the training bots. Play the same route every time, about as long as the capture duration.
3. Choose your Overwatch graphics settings and write them down.
4. Choose the frame-rate cap as in [overwatch.md](overwatch.md#frame-rate-cap-required): one run of this route uncapped, with the voice changer off (not one of the measured runs), then a cap clearly below its Avg FPS and above 120 FPS. Write it down and use it for every run.
5. Keep everything else the same for every run: display mode, resolution, hero, the NVIDIA Reflex setting and Hardware-accelerated GPU scheduling.
6. Turn off "Listen to this device" on CABLE Output, as you would for a match.

## 2. Step 0: baseline (voice changer off, 3 runs)

1. Make sure the voice changer is not running: no `launch.bat` console and no "RVC - GUI" window.
2. Start Overwatch and go to the Practice Range.
3. Start the capture, play the route, and let the capture stop. Do this 3 times.
4. Fill in the three Baseline rows of the results table.

For stutter, note any hitch you see or feel and when. One hitch is not "recurring"; hitches that keep coming back during a run are. A "0.1% Low FPS" far below "Avg FPS" also points to stutter.

If the baseline 1% lows are already below 120 FPS, the runs with conversion on can't pass. Lower the graphics settings and redo the baseline.

## 3. Runs with conversion on (3 runs per condition)

Test one condition at a time: first the current defaults; then, if you want, Fade length 0.08 ([how](../README.md#try-a-shorter-delay-optional)); then, optionally, the [VCClient trial](#optional-the-vcclient-300-trial).

1. Start the voice changer with the preset you're testing: `launch.bat` for the default `ex02`, or for example `launch.bat -Preset vctk-p231`.
2. Click **Start audio conversion** and check that **Output converted voice** is selected. The console prints `CUDA Graph warm-up complete` (with CUDA Graph on, the default), a `[retrieval] ...` line for the voice's index and `[audio] stream open: 12000 frames at 48000 Hz = 250 ms blocks, limit 175 ms, ...`. The Audio row should go from STARTING to a green OK within about a second.
3. Talk for a few seconds so start-up isn't part of the first run. Then measure the delay five times ([section 4](#4-measure-the-delay-measure-delayps1)).
4. Start Overwatch with the same settings and cap as the baseline and make the same 3 captured runs. Talk during each run as you would in a match (callouts, counting aloud).
5. After each run, look at the Audio row right away (a warning stays for 30 s after the last bad chunk). Note the badge and, from the numbers, the worst time and the missed, underflows and overflows counts.
6. After the third run, Alt+Tab out and measure the delay five more times, with conversion still running.
7. Click **Stop audio conversion**. The console prints one `[audio] stopped: ...` line for the whole session, and the same line goes into `captures\audio-sessions.log`. Keep it with your notes.
8. Fill in the rows for this condition in the [results tables](#results).

Note any non-default choice, for example `launch.bat -NoCudaGraph` or a ticked noise-reduction box.

## 4. Measure the delay (`measure-delay.ps1`)

The script records your raw mic and CABLE Output (what the game hears) at the same time with FFmpeg, finds where your "ta!" starts in each track, and prints the difference. It doesn't include the game's own voice-chat transmission. The window's "Algorithmic delays(ms):" is only an estimate from the settings; this is the measured value.

Before you start, conversion must be running with "Output converted voice" selected (Overwatch can stay closed), and the room must be quiet.

1. Open Command Prompt or PowerShell in the repo folder and list the capture devices FFmpeg sees:

   ```
   powershell -ExecutionPolicy Bypass -File scripts\measure-delay.ps1 -ListDevices
   ```

   It prints `DirectShow audio capture devices:` and one name per line, including `Microphone (Chat-Audeze Maxwell)` and `CABLE Output (VB-Audio Virtual Cable)`. Use these names here, not the ones from `launch.bat -ListDevices` (the engine's view).
2. By default the mic is the one device whose name contains both "Audeze Maxwell" and "Chat", and the cable is the one containing "CABLE Output" (not case-sensitive). For other names, pass your own parts, comma-separated inside one pair of quotes. This works in Command Prompt and PowerShell (the example repeats the defaults):

   ```
   powershell -ExecutionPolicy Bypass -File scripts\measure-delay.ps1 -Mic "Audeze Maxwell,Chat" -Cable "CABLE Output"
   ```

   Exactly one device must contain every part, or the script stops with `No DirectShow audio device matches ...` or `... devices match ...` and shows the list.
3. Run it (add `-Mic` / `-Cable` if you needed them):

   ```
   powershell -ExecutionPolicy Bypass -File scripts\measure-delay.ps1
   ```

   It prints the devices it picked (`Mic   : ...`, `Cable : ...`), then `Opening both devices. Stay quiet until GO, then say one short, sharp 'ta!' and stay quiet again.` Once both are open it counts down `3...`, `2...`, `1...`.
4. When `>>> GO: say "ta!" now <<<` appears, say one short, sharp "ta!", then stay quiet until the result appears (the recording is 16 s by default, room for a delay of up to about 6 s).
5. Read the result. Each track gets a line such as `Mic   : sound starts <n> s after GO (peak <n> dBFS, threshold <n> dB)`, followed by `End-to-end delay (cable - mic): <n> ms`. There is no pass/fail verdict. A value below 0 or above 6000 ms is followed by `This value is implausible: ...` (see [When the result looks wrong](#when-the-result-looks-wrong)).

   The exit code is 0 when a plausible delay was measured, otherwise 1.
6. Measure five times with the same settings right after Start, and five more times after the match ([section 3](#3-runs-with-conversion-on-3-runs-per-condition)). The values should be close; at the defaults roughly 600 ms is expected (an estimate, not yet measured on this chain). Write them in the [delay table](#results).

Each capture is saved as `captures\delay-<yyyyMMdd-HHmmss>.mkv` (mic = first audio track, CABLE Output = second), with a `.txt` report and a `.json` holding the GO time. Keep the `.json` next to the `.mkv`: `-Analyze` uses it to ignore sounds before GO.

| Parameter | Default | What it does |
|---|---|---|
| `-Mic` | `Audeze Maxwell`, `Chat` | Parts that must all appear in the mic's DirectShow name; one comma-separated string also works |
| `-Cable` | `CABLE Output` | Parts for the cable's recording side |
| `-Seconds` | 16 | Recording length |
| `-PromptAt` | 3 | Seconds of silence recorded after both devices are open, before GO |
| `-NoiseDb` | automatic: 20 dB below each track's peak, clamped to -60..-20 | Level (dBFS) below which audio counts as silence. A value (e.g. -25 or -40) forces one threshold for both tracks |
| `-BufferMs` | 15 | DirectShow audio buffer in ms |
| `-ListDevices` | | Print the DirectShow audio capture devices and exit |
| `-Analyze <file.mkv>` | | Analyze an existing capture instead of recording |

If opening the devices is slow, the script warns `Opening the devices took <n> s, so the first one may stop recording early.` and suggests a `-Seconds` value. Use it for the next run.

### Re-analyze a capture with another `-NoiseDb`

```
powershell -ExecutionPolicy Bypass -File scripts\measure-delay.ps1 -Analyze captures\delay-20260924-201500.mkv -NoiseDb -35
```

Use your own file name. `-Analyze` prints the result but doesn't write a new `.txt`. Raise the value (closer to 0 than the printed threshold, e.g. -25) if room noise fills the silence around the "ta!"; lower it (e.g. -40) if the "ta!" isn't detected.

### When the result looks wrong

Each of these means no valid delay was measured (exit code 1):

- `Mic   : silent (peak <n> dBFS). Is the mic muted, or is -Mic the wrong device?`, or `Cable : silent (peak <n> dBFS). Is the voice changer running, with 'Output converted voice' selected and CABLE Input as its output device?`: the track never got louder than -60 dBFS. Check what the message asks, then record again.
- `Mic   : no clear 'silence, then sound, then silence' after GO (peak <n> dBFS, threshold <n> dB). Stay quiet until GO and record again, or try -NoiseDb.` (or the same with `Cable :`): each track needs silence (at least 0.3 s), then sound, then silence again; sounds that start more than 0.5 s before GO are ignored. Record again, or re-analyze with another `-NoiseDb`. If the cable track keeps failing because room noise is converted between sounds, raise "Response threshold" only a little (it is -60, gate off, by default; try about -55) and record again ([tuning.md](tuning.md#response-threshold-noise-gate)).
- `This value is implausible: one track probably caught a different sound. Record again, or try -NoiseDb.`: the delay came out below 0 ms or above 6000 ms, usually because a click, breath or key press near GO counted as the start in one track. Stay silent until GO and record again, or re-analyze.

Also watch for `GO time : unknown (no .json next to the capture); the first sound in each track counts` (only with `-Analyze`: sounds before GO are no longer ignored), and for values that jump between runs (same causes as above; record again).

### Why the script uses wall-clock timestamps

FFmpeg opens the two devices one after the other, seconds apart, and normally shifts each input to start at zero on its own, so the two tracks would not line up. The script therefore:

- stamps both inputs with the same wall clock (`-use_wallclock_as_timestamps 1`), keeps those stamps in the `.mkv` (`-copyts`), and reads them back with `-copyts -start_at_zero`, which subtracts the same start time from both tracks;
- stamps GO on the same clock (saved in the `.json`) and shows it only once both devices are open, because what the first device records while the second is opening gets bunched-up timestamps;
- asks for a 15 ms DirectShow buffer (FFmpeg's default of about 500 ms makes the timestamps far too coarse) and opens each device by the plain-ASCII "Alternative name" FFmpeg lists for it;
- finds each onset with FFmpeg's `silencedetect`: the end of a silence that is followed by silence again. The delay is onset(cable) minus onset(mic).

## 5. One-minute CABLE Output recording

This is exactly what the game hears.

1. Start the voice changer, click **Start audio conversion**, and keep "Output converted voice" selected.
2. In a terminal in the repo folder, record 60 seconds (if there's no `captures` folder yet, create it with `mkdir captures`). Use the cable name that `measure-delay.ps1 -ListDevices` showed:

   ```
   ffmpeg -hide_banner -f dshow -i audio="CABLE Output (VB-Audio Virtual Cable)" -t 60 captures\cable-60s.wav
   ```

   This works in Command Prompt and PowerShell. FFmpeg asks before it overwrites a file; press `q` to stop early.
3. During the minute, talk normally: some quiet words, a loud callout, pauses of several seconds, and some breathing near the mic.
4. Play the file in any audio player and check:

| Problem | What it sounds like | What to do |
|---|---|---|
| Clipping | Harsh distortion on loud words | Lower the mic's "Input volume" on its properties page (the **>** arrow, as in [windows-audio.md](windows-audio.md#3-turn-off-enhancements-and-voice-clarity-set-communications-to-do-nothing)), then record again. |
| Dropouts | Gaps, clicks, crackle | Check the [Audio row](tuning.md#the-audio-row) for STUTTER, then raise "Sample length" (block_time) with the [tuning loop](tuning.md#the-tuning-loop). |
| Echo | Your voice twice, or game and system sounds in the recording | CABLE Input is the default playback device, or "Listen to this device" plays into it. Fix the [default devices](windows-audio.md#right-after-installing-fix-the-default-devices) or [Listen to this device](windows-audio.md#6-hear-yourself-while-tuning-listen-to-this-device). |
| Gate chatter | Words cut in and out, or odd sounds between words | Words cut: check "Response threshold" is -60 (gate off), then the Audio row, then the Maxwell FILTER A.I. on low or off. Odd sounds: gate to about -55 ([tuning.md](tuning.md#response-threshold-noise-gate)). |

To put a number on clipping, run `ffmpeg -hide_banner -i captures\cable-60s.wav -af volumedetect -f null -`. `max_volume: 0.0 dB` means the audio reached full scale, which usually means clipping; the `histogram_0db` line counts the samples that did.

With VAC Lite instead of VB-CABLE, close any other app using the cable before you record ([windows-audio.md](windows-audio.md#fallback-vac-lite-if-vb-cable-crackles)).

## 6. Offline test

This proves that nothing needs the internet, an account or a subscription once everything is installed. Overwatch needs the internet, so this test runs without the game.

1. Make sure `install-engine.ps1` and `get-models.ps1` have finished and their checks passed.
2. Turn off Wi-Fi (or turn on Airplane mode), unplug any network cable, and restart the PC.
3. Run `launch.bat` and click **Start audio conversion**. With "Listen to this device" on ([windows-audio.md](windows-audio.md#6-hear-yourself-while-tuning-listen-to-this-device)), speak and check that you hear the converted voice. Turn it off again.
4. Press Ctrl+Alt+V twice. The radio button flips and the cue sounds play.
5. It passes if the window opens, conversion works, and the console shows no network or download errors. Reconnect the network.

## 7. Other verification checks

The plan's Verification list also asks for these. Record them in the second results table.

1. **Install checks:** `install-engine.ps1` printed `SHA256 OK: ...` when it installed the engine, and `get-models.ps1` ends with `Done: ... everything in models\ matches config\models.json.` (it re-checks every file on each run). Then double-click `engine\go-realtime_gui.bat`: the stock "RVC - GUI" window opens. Close it.
2. **Launch with the default preset:** run `launch.bat`, check that the window shows `ex02` (its `.pth` file and "Pitch settings" +12), click **Start audio conversion**, and check through "Listen to this device" that you hear the converted voice. The console shows `[retrieval] rows on demand, nprobe at least 4 (switches: vcgui/retrieval.py)` at launch and an `[retrieval] added_IVF13764_...: 740,100 vectors, nprobe 4, rows on demand (no 2.12 GiB copy)` line after Start. Keep listening for checks 3 to 5, then turn it off.
3. **Save settings:** move "Pitch settings" one step and click **Save settings**; the status shows `Saved`. Close the window and run `launch.bat` again: the new value is back. Move it back and save again.
4. **Mute cable:** tick **Mute cable** (or press Ctrl+Alt+M) and speak: the mute cue plays and you hear silence. Untick it: the unmute cue plays and the voice is back.
5. **Voice list:** while converting, pick `vctk-p238` in the window's **Voice** list. The status shows `Loading vctk-p238...`, then `vctk-p238 ready`, and the voice changes; the console prints a new `[retrieval]` line containing `nprobe 4 (file: 1)`. Do the same with `vctk-p249`. Each voice should sound different, and the switch should cause no stutter.
6. **Hotkeys:** Ctrl+Alt+V and Ctrl+Alt+M on the desktop, then with Overwatch focused in fullscreen and in borderless windowed mode, as in [overwatch.md](overwatch.md#check-the-hotkey-while-the-game-has-focus). Note which `"method"` worked.
7. **Audio row:** before Start it shows a grey OFF; after Start, STARTING, then a green OK. Click Stop: STOPPED with `last run: ...`, one `[audio] stopped: ...` console line and one new line in `captures\audio-sessions.log` that starts with the date, the time and `ex02 |`. A voice switch while converting prints a new `[audio] stream open` line and starts the counts at 0.
8. **Blind listening** (before choosing a setting or an engine): `captures\fade-block-ab` (Fade length and Sample length; start with `index.txt`, answers in `key.txt`), `captures\vcclient3-ab` (VCClient against RVC; pairs 09-12 are your own voice and matter most; answers in `key\KEY.txt`) and the nprobe pairs in `captures\retrieval` (`..._od0-s0.wav` is a VCTK voice at its stored nprobe 1, `..._od4-s0.wav` at nprobe 4). Write down your picks before you open a key.

## Optional: the VCClient 3.0.0 trial

The recommendation is to keep RVC (this voice changer) on the GPU. VCClient 3.0.0 is installed for a trial in `downloads\vcclient3` as a known alternative until you have done the blind listening: it is not a default, and the launcher never uses it. What would change the recommendation: you prefer VCClient in `captures\vcclient3-ab` on your own voice (pairs 09-12), or a match shows RVC costing 1% lows that VCClient on the CPU does not.

Why RVC stays (offline, [results](#offline-results-2026-12-20)): on the CPU, VCClient needs 8 threads pinned to logical CPUs 0, 2, ..., 14 to keep up with a 0.25 s chunk (its default of 4 threads dropped input under this PC's normal background load); its expected delay is about the same as RVC's; and it has no global hotkeys, no mute, no loudness mix, no formant and no noise gate. On the GPU (DirectML) it is fast, but then it uses the GPU like RVC does, and RVC's Fade length 0.08 gets most of that time back.

Steps for ex02 on the CPU, in PowerShell from the repo folder. Only one converter may run at a time.

1. Close the RVC voice changer, so two converters never write to CABLE Input.
2. Start the server in its own window and leave it open:

   ```
   & .\downloads\vcclient3\vcclient-3.0.0-windows-x86_64\vcclient-server.exe --data-dir "$PWD\downloads\vcclient3\data" --rmvpe "$PWD\engine\assets\rmvpe\rmvpe.pt" --no-auto-download --max-index-mb 2400 --listen 127.0.0.1 --port 18888
   ```

   It is unsigned. If Windows SmartScreen warns on the first start, allowing it is your call.
3. In a second PowerShell window, set `$b = "http://127.0.0.1:18888/api/v1"`, then list the devices and note the ids of the Audeze Maxwell Chat mic and of CABLE Input:

   ```
   Invoke-RestMethod "$b/audio/devices" | ConvertTo-Json -Depth 6
   ```

4. Select ex02 and apply the settings (pitch +12, Index 0.5, chunk 0.25, context 4.0, 8 pinned threads):

   ```
   Invoke-RestMethod -Method Post "$b/models/ex02/select?wait_ms=120000"
   Invoke-RestMethod -Method Patch "$b/settings?wait_ms=180000" -ContentType application/json -Body '{"pitch_shift":12,"index_ratio":0.5,"protect":0.5,"chunk_sec":0.25,"context_sec":4.0,"crossfade_sec":0.05,"sola_sec":0.01,"backend":"cpu","threads":8,"cpu_affinity":[0,2,4,6,8,10,12,14],"max_backlog_sec":0.4,"passthrough":false}'
   ```

5. Route the mic to CABLE Input (put in the two ids from step 3) and start:

   ```
   Invoke-RestMethod -Method Put "$b/route?wait_ms=60000" -ContentType application/json -Body '{"input":"mic","input_device":"<mic id>","input_exclusive":false,"output":"speaker","output_device":"<CABLE Input id>","output_exclusive":false,"monitor_device":null}'
   Invoke-RestMethod -Method Post "$b/start?wait_ms=300000"
   ```

6. Talk for about 10 minutes and check `(Invoke-RestMethod "$b/status").perf` now and then. VCClient has no Audio row: instead, `deadline_misses` and `input_dropped_ms` must stay 0, and `device_in_overruns` and `device_out_underruns` must not grow.
7. Measure the delay five times ([section 4](#4-measure-the-delay-measure-delayps1)), make the 3 captured runs as in [section 3](#3-runs-with-conversion-on-3-runs-per-condition), and measure five more times.
8. There is no hotkey and no mute. To send your raw voice instead, run `Invoke-RestMethod -Method Patch "$b/settings" -ContentType application/json -Body '{"passthrough":true}'`, and the same with `false` to go back.
9. Stop and put the route back:

   ```
   Invoke-RestMethod -Method Post "$b/stop?wait_ms=30000"
   Invoke-RestMethod -Method Put "$b/route?wait_ms=60000" -ContentType application/json -Body '{"input":"ws","output":"ws","monitor_device":null}'
   ```

   Close the server window with Ctrl+C. `Get-Process vcclient*` should then show nothing.

The trial passes with 0 misses and 0 drops, no warble at the joins, a delay no worse than RVC's and no drop in 1% lows beyond run-to-run noise. The server listens on 127.0.0.1 only, and it made no outbound connection in about 70 minutes of offline testing. The install stays in `downloads\vcclient3` until you have done the blind listening; if you then decide against VCClient, delete that folder to remove it.

## If acceptance still fails

First go back to the known-good setup: stock retrieval (`ON_DEMAND = False` and `MIN_NPROBE = 0` at the top of `vcgui\retrieval.py`, [details](tuning.md#how-the-index-is-read)) and the locked `ex02-reference` preset (`launch.bat -Preset ex02-reference`, Sample length 0.75). If that fails too, the [plan](PLAN.md#fallbacks-only-if-step-5-acceptance-fails) has two fallbacks. The repo's scripts set up neither (`get-models.ps1 -IncludeBeatrice` only downloads the Beatrice zips):

- **B: VCClient 3.0.0** (open source, MIT): the [trial above](#optional-the-vcclient-300-trial), adopted only if it passes these same tests.
- **C: no GPU.** The official Beatrice v2 VST (rc.3) in a free VST host, with the same voices' Beatrice zips. CPU only, about 50 ms, less realistic. Whether these January 2025 models load in rc.3 is unverified.

## Offline results (2026-12-20)

Measured on the development PC (RTX 4080 SUPER) with no game running and no audio devices: renders through the realtime engine path with `tools\rt_render.py` (paced at real time where times are given), or through VCClient's own server. None of this was measured live.

| What | Result (offline) |
|---|---|
| Time per chunk, ex02 at the defaults (0.25 / 0.15 / 4.0), 3 paced runs | Median 22.3-24.7 ms, p99 26.5-33.2 ms, against the 175 ms limit. The slowest chunk was 58.6 and 61.3 ms in two runs (one early chunk each); the third run had a single 625.8 ms stall that didn't come back, cause unknown. |
| Same, Fade length 0.08 / Sample length 0.20 with Fade length 0.10 (1 run each) | Median 21.3 / 20.5 ms, p99 26.4 / 25.1 ms, worst 59.5 / 57.8 ms (limits 175 / 140 ms) |
| Index cost, ex02, Index Rate 0.5 against 0 | Median 26.54 against 16.74 ms, p95 30.50 against 18.42 ms per chunk: 9.8 ms more at the median, 12.1 ms more at p95. The search alone is about 7.4-7.9 ms (median). |
| Memory, ex02 (private memory after load) | Engine's own copy of the index: 7,628.9 MiB. Rows on demand: 5,468.0 MiB (2,160.9 MiB, about 2.1 GB, less). Index Rate 0 (no index loaded): 3,251.8 MiB. |
| Rows on demand, sound | Bit-identical to stock retrieval on ex02 (0 differing samples, seeded renders) |
| nprobe 4, VCTK voices and `vctk-all-f` | Chunks with the index skipped: 23 and 35 of 427 at the stored nprobe 1 (seven voices, two clips), 0 at 4. 0.00-0.12 ms more search per chunk. Changes the sound slightly in every chunk. |
| Voice offset in the rendered audio, by Fade length (Sample length 0.25) | 0.15: 155 ms. 0.10: 105 ms. 0.08: 85 ms. 0.05: 55 ms. Sample length 0.20 with Fade length 0.10: 105 ms. |
| Settings part of the delay (Sample length + Fade length + 10 ms) | 0.41 s at the defaults, 0.34 s at Fade length 0.08, 0.31 s at 0.20 / 0.10. Live, the Windows audio buffers come on top. |
| Sound of the shorter settings | [tuning.md](tuning.md#what-to-expect-from-the-delay) |
| Cost of the Audio row | About 0.27 µs per audio callback |
| VCClient 3.0.0 on the CPU (chunk 0.25, context 4, Index 0.5) | Author default of 4 threads: median 184-192 ms per chunk, 9-25 deadline misses and up to 710 ms of input dropped per 32 s run. 8 threads pinned to logical CPUs 0, 2, ..., 14: median 99.6-109.6 ms, 0 misses in 4 runs, and 0 misses for all four tested voices, full ex02 included. |
| VCClient 3.0.0 on DirectML (RTX 4080 SUPER) | Median 20.2 ms per chunk, 0 misses, 1.17 GB more GPU memory. RVC on the GPU, on the longer quality set: median 17.1-22.3 ms across the four voices. |
| Expected delay before the device buffers, VCClient against RVC | About 0.41 s on the CPU (about 0.33 s on DirectML) against about 0.43 s for RVC, each counting the chunk, the join and the compute time |
| Objective quality, VCClient against RVC (four voices, seven clips) | Close. Neither clipped; spikes 146 against 134, dropouts 4 against 3, frames within 1 semitone of the target pitch 0.950 against 0.955. Perceived quality: the blind pack `captures\vcclient3-ab`. |

## Results

Tool: ______ (FrameView or PresentMon). Graphics settings: ______. Display mode: ______.

For the baseline rows, leave the voice changer columns as `-`. A condition passes when all four [targets](#targets) are met in each of its 3 runs. Add rows when you re-test after a tuning change.

| Run | Date | Condition | FPS cap | Avg FPS | 1% low | 0.1% low | Stutter notes | Callouts clear? | Audio after the run (badge; worst ms; missed / underflows / overflows) | Pass/fail |
|---|---|---|---|---|---|---|---|---|---|---|
| Baseline 1 | | voice changer off | | | | | | - | - | - |
| Baseline 2 | | voice changer off | | | | | | - | - | - |
| Baseline 3 | | voice changer off | | | | | | - | - | - |
| Default 1 | | ex02, 0.25 / 0.15 | | | | | | | | |
| Default 2 | | ex02, 0.25 / 0.15 | | | | | | | | |
| Default 3 | | ex02, 0.25 / 0.15 | | | | | | | | |
| Fade 0.08, 1 | | ex02, 0.25 / 0.08 | | | | | | | | |
| Fade 0.08, 2 | | ex02, 0.25 / 0.08 | | | | | | | | |
| Fade 0.08, 3 | | ex02, 0.25 / 0.08 | | | | | | | | |
| VCClient 1 (optional) | | VCClient 3.0.0, ex02, CPU | | | | | | | `deadline_misses` / `input_dropped_ms`: | |
| VCClient 2 (optional) | | VCClient 3.0.0, ex02, CPU | | | | | | | `deadline_misses` / `input_dropped_ms`: | |
| VCClient 3 (optional) | | VCClient 3.0.0, ex02, CPU | | | | | | | `deadline_misses` / `input_dropped_ms`: | |

| Delay | Date | 5 values right after Start (ms) | Median | 5 values after the match (ms) | Median |
|---|---|---|---|---|---|
| Default (0.25 / 0.15) | | | | | |
| Fade 0.08 (0.25 / 0.08) | | | | | |
| VCClient 3.0.0 (optional) | | | | | |

| Other check | Date | Result | Notes |
|---|---|---|---|
| Install checks: SHA256 OK in `install-engine.ps1` and `get-models.ps1`; stock `engine\go-realtime_gui.bat` opens | | | |
| `launch.bat` (ex02): preset loaded, converted voice heard via "Listen to this device", `[retrieval]` lines at launch and Start | | | |
| One-minute CABLE Output recording: clipping, dropouts, echo, gate chatter | | | |
| Save settings: a saved value survives a relaunch | | | |
| Mute cable: silence on the cable, cues play | | | |
| Voice list: vctk-p238 and vctk-p249 load while converting, sound different, no stutter | | | |
| Hotkeys Ctrl+Alt+V and Ctrl+Alt+M: desktop / Overwatch fullscreen / borderless (radio flips or Mute cable ticks, cue plays, no restart) | | | Method used: |
| Audio row in the real window: OFF, STARTING, OK; Stop prints `[audio] stopped` and adds a log line; a voice switch starts the counts at 0 | | | |
| Offline test | | | |
| Blind listening: `captures\fade-block-ab`, `captures\vcclient3-ab` (pairs 09-12), the nprobe pairs in `captures\retrieval` | | | Picks: |
