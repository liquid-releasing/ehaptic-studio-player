# Live

## Output panel

Shows the live source → destination map for the loaded scene — which
**source** is routed to which **device**:

| Row | Device | What plays there |
| --- | --- | --- |
| **Scene Audio** | scene-audio output | the video's own audio (the `.mp4` / `.mp3`) |
| **Haptic 1** | main stim port | the funscript synth or the pre-rendered stim `.mp3` |
| **Haptic 2** | prostate / second stim port | the prostate source, `(mirror H1)`, or `(silent — …)` |

The **Haptic 2** row tells you exactly what's playing there:

- `<scene-stem>-prostate.funscript` — the prostate funscript synth.
- `<scene-stem>.prostate.wav` — the pre-rendered prostate audio file.
- `(mirror H1) <stem>.funscript` or `<stem>.mp3 (mirror H1)` —
  mirrors whatever H1 is playing.
- `(silent — no device set in Setup)` — Haptic 2 unconfigured.
- `(silent — same device as Haptic 1)` — H2 set to the same device
  as H1; would conflict on the exclusive output handle.

## Timeline + scene volume

Side-by-side row above the transport buttons. **Timeline** is 75 % of
the row; **scene volume** is 25 %. Time elapsed and total duration sit
in their own small labels above the timeline; "🔊 Scene volume — 100 %"
sits above the volume slider.

The two sliders are visually distinct so you don't grab one thinking
it's the other. Volume is per-session (resets to 100 % every scene).

## Transport

`⏮ Prev · −30 s · −10 s · −5 s · ▶ Play / ⏸ Pause · ■ Stop · +5 s · +10 s · +30 s · Next ⏭`

Plus **Loop** — see **[Loop](#loop)** below.

**Prev** and **Next** jump to the previous/next chapter boundary — they
frame the skip buttons on either end of the row. Both are disabled
(greyed out) until a `<stem>.chapters.json` sidecar is found for the
loaded scene; if the scene has no chapters, they stay off.

Plus **Calibrate H1**, **Calibrate H2** (when devices set), and a
**5 s ramp** checkbox that affects the calibration ramp-up.

### Chapter nav on the video window too

Each on-screen player window has its **own** Prev/Next chapter
buttons, flanking Play/Pause directly on the video's own overlay bar
— useful if you're driving playback from the video window and the
console isn't in view. The overlay is hidden by default; **click the
video once** to reveal it (click again to hide). Same
chapters.json gate as the console buttons: both button sets stay in
sync on whether the active scene has chapters.

## Seek behavior

Every seek runs through the same four-stage envelope to mask the
discontinuity that would otherwise click. **Both stim forms ride it** — the
live funscript synth and pre-rendered sound files (as of v0.0.16; sound-file
stim used to splice raw, which is what the old skip-forward pop was):

1. **500 ms ramp-down** to silence
2. **mpv seek** at silence
3. **200 ms settle hold** at silence — lets mpv's decoder reach steady
   state at the new position before audio comes back
4. **500 ms ramp-up** to full output

Total perceived gap: ~1.2 s. Visible as a clean dip in the recording
waveform if you record the output.

## Fullscreen

The Video panel has a **Fullscreen players** toggle. Off → players open
as windowed 1280×720 with title bars (good for adjusting). On → players
go kiosk-mode covering the whole monitor.

The toggle is **live**: flip it while players are already open and every
open window goes fullscreen (or back to windowed) immediately — you don't
have to relaunch. New launches read the toggle's current state.

`F11` inside any player window also toggles fullscreen for that slot.

## Loop

**Loop** appears in two places — on the console's transport row, and on every
player overlay immediately left of **Console**. Switch it on and the scene
restarts from the beginning when it plays through; leave it off and playback
stops on the last frame, as before. When it's on the button reads **✓ Loop**.

Switching Loop on while a scene is already sitting on its last frame restarts
it straight away, rather than leaving it parked.

Two things worth knowing:

- **Loop is session-wide, not per-window.** Every screen rides one timeline,
  so looping one player and not another would desync the scene. Toggling it
  anywhere — console or any overlay — sets it for the whole session, and every
  other Loop control updates to match.
- **It stays on when you change scenes**, because looping is a way of watching
  rather than a property of one video. That's also why there's a control on the
  console: the overlay bar is hidden until you click the video, so without it a
  new scene could be looping with nothing on screen saying so.
- **The wrap-around is faded like any other seek.** The jump from the end back
  to the start is the largest discontinuity in a scene; it runs through the
  same ramp-down / settle / ramp-up envelope as a manual seek, so the stim
  doesn't click on the restart.

!!! warning "Looping keeps e-stim running"
    A looped scene doesn't end on its own — stim keeps driving until you stop
    it. Loop is deliberately **off at every launch** and isn't written to your
    preferences, so a setting from a previous day can never arm it on a session
    you thought was fresh.

## Getting back to the console

Players usually cover the monitors they're on, and the console sits behind
them. Two ways back, neither of which touches playback:

- **Console** button on the player's own control bar (click the video once to
  show the bar if it's hidden).
- **Escape** — from a fullscreen player it drops that window back to windowed;
  from a windowed player it raises the console.

Escape never closes anything. Closing is the **X** on a player window, a
**double-click** on a player, or **Close players** on the console — and all
three tear down every player together, because closing one on its own would
leave the others frozen against a dead mpv handle.

## Keyboard shortcuts

| Key | In a player window |
|---|---|
| `Space` | Play / pause |
| `F11` | Toggle fullscreen for that slot |
| `Esc` | Leave fullscreen, or raise the console |

| Key | Anywhere |
|---|---|
| `←` `→` | Jump back / forward |

The arrows work on the console and on the player windows, and they take the
same route as the skip and chapter buttons — so a keypress and a click do the
same thing.

**How far they jump** is yours to set, on the **Preferences** tab under
*Keyboard*: **5 seconds**, **10 seconds** (the default), **30 seconds**, or
**Chapters**. In Chapters mode the arrows are Prev / Next chapter, so they
need a `chapters.json` sidecar or chapter marks in the video; with neither,
an arrow press does nothing.

Arrows keep their usual meaning where they already have one — moving the
caret in a text box, moving between cards in the library, and nudging a
slider you have focused.

The overlay's **Loop** and **Console** buttons sit at the right end of the bar
(click the video once to reveal it). Loop is also on the console's transport
row.

## Video playback & 4K

ForgePlayer uses GPU hardware decoding when it's available (`hwdec=auto-safe`),
falling back to the CPU for anything the GPU can't handle.

- **A GPU is not required.** Integrated graphics play 1080p and typical 4K
  fine.
- For **large / high-bitrate 4K** (e.g. AI-upscaled sources), any GPU with
  hardware video decoding — NVIDIA, AMD, or Intel — plays far more smoothly by
  offloading decode from the CPU. On CPU-only decoding, a very demanding 4K
  file can saturate the processor and stutter both the video and the haptic
  sync, so if a big 4K scene isn't smooth, that's the cause — try a machine
  with hardware decode, or play a 1080p variant of the scene.

## Calibrate

Click **Calibrate H1** (or **H2**) to send a steady carrier tone to
the haptic device. Toggle on / off. Useful for:

- Verifying the dongle is connected and powered.
- Setting your levels via the dongle's physical knob before play.
- Positioning electrodes safely (steady output you can adjust to).

The **5 s ramp** checkbox ramps the calibration carrier up over five
seconds instead of stepping in immediately — gentler on the body.

Calibration is allowed in the post-launch / pre-first-play window so
you can verify haptic levels with the player windows already up.
