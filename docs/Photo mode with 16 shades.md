# Photo mode with 16 shades

30 December 2026. Tried on one frame, then built into the app and the frame firmware (0.1.14). It is released with app 0.1.71, in firmware 0.1.15, off by default. The trials were done with separate test programs; this mode in that firmware has not drawn on a frame yet.

What was built is under [What was built](#what-was-built); the rest of this document is how it came about.

## Goal

A PicPak with E-Ink Studio firmware can show photos in 16 shades instead of 4 inks: real greys, orange, brown and dark red. It is off by default, chosen per screen, and only used for photos. Text, agendas, lists and mixed layouts stay in four inks. Blue and green remain impossible.

## What we can and cannot take from Jonas Niesner

[E-paper LUT research](https://github.com/jonasniesner/epaper-lut-research) describes a 16-colour mode for four-ink panels: one full refresh, then two short passes, each with its own pulse table and 2-bit image.

| | |
|---|---|
| Measured | 16 states on a 4.2″ panel, smallest difference 7.2 dE00 (R-0100). Marked as one example, measured with a spectrophotometer |
| Time | 20.6 + 1.8 + 1.8 s, on a 2.9″ panel. No time is given for 4.2″ |
| Published | Table format, tools and safety rules |
| **Not published** | **The pulse tables of the 16-colour mode, and its palette values.** The published four-ink tables are for 2.9″ and do other things |
| Not known | Whether the 4.2″ panel is the one in a PicPak |

So his mode cannot be copied. His format, method and safety rules can be used, and are what the PicPak work of others rests on.

[PAPERBOI](https://github.com/tjp/paperboi) (MIT) does publish pulses, measured on PicPaks: one refresh and 20 short passes, about 30 seconds, 64 shades. [varanu5](https://github.com/varanu5/picpak-tesserae-client/blob/main/docs/chroma.md) uses 16 of those in "Chroma 16".

## Approach

Build the mode so that the pulse table is a replaceable part.

1. **First version:** the published PAPERBOI pulses, with the 16 shades chosen by varanu5.
2. **Later:** a short table in Niesner's three-pass form, if he shares one or we develop one. Image format, app and settings stay the same; the table and the measured shades change.

The calculation below gives a first short table of our own. It needs test rounds on a frame that may be lost. A flatbed scanner may be enough to measure it, as PAPERBOI did. PAPERBOI goes first, as the reference.

## Safety rules

Wrong pulses can damage a panel permanently. Nobody has published lifetime tests for this mode.

- Only on panel ID `060101`, read twice with the same answer. Any other or unreadable ID: four inks.
- Tables are part of the signed firmware. The app never sends pulses, only an image and the name of a shade set.
- Only volatile registers. Never program the panel's own memory.
- Power off the panel after every pass, with its data byte (`02 00`).
- Every mode starts with the panel's own full refresh.
- **Charge check before the first upload.** Niesner's tool judges one table at a time (at most 15 V x frames). PAPERBOI balances a dot over several passes, so the check must add up the whole series per shade. Calculated: kind A ends at 0 for every shade, kind B at 13.4 at most. During the series up to 345 (A) or 405 (B) is open, so stopping halfway matters.
- A series that stops halfway may leave charge behind. After a failure or power loss, the next image is a normal four-ink refresh, and the mode stays off until that succeeded.
- No start below 40% battery, as for firmware updates. To be adjusted after measuring.
- After three failures in a row the frame returns to four inks and tells the app.

Niesner also advises rails inside the range of the panel's own tables. PAPERBOI sets the weak black rail to `0x2C` (about 7.3 V); the maker's 5 s and 10 s tables use `0x1B` (about 5.7 V). Kind A never uses that rail, so there we can keep the maker's value. Kind B does use it, which is outside these two tables; the panel's built-in tables have not been read. The volts follow Niesner's 2.9″ measurement.

## First calculation of a short series

Offline, with the published PAPERBOI pulses and scans and Niesner's checker. Scripts: [docs/research](research/).

**How PAPERBOI's shades work.** A dot is pushed one way for a number of steps of about 8 ms and later the same amount back. The last push decides the shade. The number of steps decides how far: from 1 to 23 on kind A. The 20 passes drive the ink for only about 1 second together; the rest of the time is overhead between passes.

**Short form.** Put the push and its return in the same pass. Each pass has three usable pulses, so two passes give six. Different inks share a pulse, which is enough for 16 shades.

| Kind A | Pulses (steps out and back) |
|---|---|
| Pass 1 | 3 and 6 towards dark, 4 towards light |
| Pass 2 | 9 and 15 towards dark, 8 towards light |

| | Four inks | Chroma 16 | Two passes | Three passes |
|---|---|---|---|---|
| Extra passes | 0 | 20 | 2 | 3 |
| Kind A: average distance to the 64 shades (dE00) | 7.8 | 2.2 | 2.1 | 2.0 |
| Kind A: largest step between greys (L*) | 55 | 18 | 14 | 13 |
| Kind B: average distance to the 64 shades (dE00) | 8.0 | 2.6 | 2.2 | 2.1 |
| Kind B: largest step between greys (L*) | 55 | 20 | 14 | 15 |
| Time the ink is driven | 0 | 0.9 to 1.0 s | about 0.4 s | about 0.6 s |

Lower is better. The short series were chosen on this very measure and Chroma 16 was not, so this shows that they can compete, not that they look better.

**Charge.** Every pass passes Niesner's check by itself: kind A 0, kind B at most 12.4, limit 15. Stopping between two passes therefore leaves nothing large behind. Stopping inside a pass still does.

**The large assumption.** The colours were measured with rests of many milliseconds between push and return, spread over passes. Here the return follows at once. The ink may react differently, so the shades above are a prediction. One step of 8 ms can already shift a grey by about 8 L*, so temperature and differences between panels will count.

**Advice.** Test two passes before three: the third adds little here.

## First tests on a frame

30 December 2026, one red PicPak with E-Ink Studio firmware 0.1.5. Panel ID `060101`, **kind A**. Loaded in memory over USB; nothing was installed.

| Drawing | Result |
|---|---|
| PAPERBOI's test card | Left half (A) clearly right. 30 s |
| A photo with PAPERBOI's 20 passes | Judged "much nicer". No trace of the previous picture seen. 30 s |
| Every shade twice: PAPERBOI left, two-pass series right ([script](research/short_card.py)) | All passes finished, areas look even, but most halves differ. 28 s |

The panel's own refresh took 20.1 s. The two short passes took 0.11 and 0.26 s, and about 0.45 s per pass is overhead. A photo with only the short series should take about 21 to 22 s.

With the same pulses but no rest between push and return, seen in one phone photo:

- greys (white ink) become darker, most clearly at 3 and 6 steps
- yellow becomes less olive and more orange-brown
- dark red becomes cooler and mostly darker
- orange (4 and 8 steps) differs little

So the short form gives usable shades, but not the ones PAPERBOI measured: its colour table cannot be used for it, and light grey needs a shorter pulse. The size of the differences is not known: the phone photo has reflections, and its calibration was off by up to 14 dE. The 12-step grey could not be judged.

Next: measure the short form itself, for more pulse lengths, preferably with a flatbed scanner. Then choose the pulses again.

The card for this was drawn on 30 December 2026 on the same frame, without errors in 30 s: 70 shuffled patches in 19 passes ([card](research/measure_card.py), [check](research/check_measure_card.py), [scan reader](research/read_measure_card.py)).

- 33 short pulses: white, yellow and dark red with 1, 2, 3, 4, 6, 8, 11, 15 and 20 frames each way; red to orange with 2, 4, 6, 8, 11 and 15
- 14 PAPERBOI shades and the four inks to calibrate the scan, and 19 repeats to see how even the panel is
- Replayed offline: every dot ends at net 0, every short pass is balanced by itself. At most 300 V x frames is open at any moment (PAPERBOI's own series: 345)
- The scan reader finds the colours in a simulated scan with a median error of 0.8 dE, worst 3.5. A real scan will be less exact

### Measured, and the pulses chosen from it

Read from one phone photo in lamp light, not a scan. A known shade that is left out of the calibration comes back with a median error of 4.3 dE (worst 8.5); repeated patches differ 3.2 dE. Good enough to choose pulses, not good enough for a final colour table. The bottom row has a slight reflection.

- Grey: one frame each way already gives a light grey, and beyond about 11 frames it hardly gets darker
- Yellow goes through ochre and brown to nearly black; the olive of PAPERBOI's series does not appear
- Dark red changes little up to about 11 frames; red to orange is nearly complete at 6 to 8

Chosen for two passes ([script](research/choose_pulses.py), [shades](research/photo16_A.json)):

| Pass | Pulses (frames each way) | Length |
|---|---|---|
| 1 | darker 2 and 4, orange 4 | 9 frames |
| 2 | darker 6, 11 and 20 | 41 frames |

That gives the four inks, four greys, five shades of yellow to brown, two dark reds and one orange. Drive time 0.42 s; both tables are balanced and pass the lint. Mean distance to PAPERBOI's 64 shades is 3.0 dE (predicted before measuring: 2.1), mostly because olive is missing. Two of the shades (yellow 2, red 4) are close to the plain ink. A third pass hardly lowers the mean (3.0) but makes the largest grey step smaller (12.6 instead of 16.2 L*).

### A photo in the 16 shades, and ideas for more colour

Prepared, **not drawn yet**: the horse photo in the 16 chosen shades with PAPERBOI's own search ([script](research/photo16.py)). Predicted error 4.0 dE, against 2.6 with PAPERBOI's 64 shades; the preview is coarser and a little less warm.

A first card with new pulses (rests inside a pass, two pulses after each other, lifting towards white) was prepared but never drawn. The better card below replaces it.

A file format with 4 bits per dot holds 16 shades, so using more needs a larger format than Chroma 16's.

### More colour: what the calculation says

Predicted colour error (dE, seen from a distance) with PAPERBOI's search ([script](research/more_colour.py), [measured shades](research/measured_all_A.json)). Lower is better:

| Shades | Horse | Canal | Tulips |
|---|---|---|---|
| The 16 chosen, 2 passes | 4.0 | 2.8 | 10.1 |
| Another 16, chosen on these three photos, 2 passes | 4.3 | 3.7 | 9.9 |
| Pulses chosen for each photo, 2 passes | 4.3 | 3.7 | 10.1 |
| All 37 short shades that were measured | 4.0 | 3.1 | 10.1 |
| **What if:** 16 with two rested yellows, 3 passes | 3.3 | 2.7 | 10.4 |
| PAPERBOI, 64 shades, 20 passes | 2.6 | 1.3 | 10.1 |

- More short pulses, or other ones for each photo, bring nothing. Keep the 16.
- Olive is what is missing. With PAPERBOI's rested pulses of 6 and 9 frames, the horse gets about halfway to PAPERBOI's result, for one pass more (about 0.5 to 1 s).
- The tulips do not get better with any set, PAPERBOI's included: that is the limit of the inks.
- Not certain: the short shades were measured to about 4 dE, as large as many of the differences here. The olive row assumes that a rest within a pass, or push and return in two following passes, gives the colours that PAPERBOI measured for its split pulses. The new card tests the first; the second is not on it.

### Better colours: how the ink works, and a new card

**How the ink works.** According to E Ink's patents ([US11688357B2](https://patents.google.com/patent/US11688357B2/en), [US11984090B2](https://patents.google.com/patent/US11984090B2/en)), black and yellow carry a high charge and red and white a low one. Strong voltage therefore moves black or yellow, and weak voltage for longer moves red or white. The maker's own tables in our firmware do exactly that ([script](research/makers_tables.py)): red is drawn with long trains of about +5.7 V, white with bursts of about -5.4 V, and yellow with short bursts of -15 V with rests of about 24 frames. That these panels use the patent's charges is likely, not proven.

**Which colours help.** Dots of the four inks can already mix every colour that lies between them. Only a colour outside those mixtures widens the range; a colour inside them (pink, orange, brown) only gives less grain. Calculated error from range, and what one extra colour would win on top of the 16 ([script](research/colour_range.py)):

| Extra colour | Horse (2.2) | Canal (0.6) | Tulips (9.0) |
|---|---|---|---|
| Grey-green | 1.7 | 0.4 | 1.9 |
| Yellow with less red in it | 0.7 | 0.3 | 0.5 |
| Olive | 0.7 | 0.3 to 0.4 | 0.6 |
| Purer or brighter red | about 0 | about 0 | 0.7 to 0.9 |
| Whiter white, blacker black | about 0 | about 0 | about 0 |

The calculation itself is accurate to about 0.2. These are wished-for colours: whether a pulse can make them is what the card has to show.

**Second opinion.** ChatGPT was asked to review the reasoning (technical text only). Used from its answer: add a control without rest and one with 60 frames, turn the order round, split push and return separately, start from all four inks, repeat patches, and judge by distance outside the mixtures instead of "less red". Not used: more weak white pulses. They win no range, and one of the two charge models rejects them. It also warned that equal volts and time do not guarantee equal charge, and that the patent's remark about greenish yellow is about another ink build-up. The first is right and is why every new pulse stays short; the second was not checked in the patent, and nothing here depends on it.

**The new card** ([script](research/colour_card.py)), drawn once on a frame of kind A on 30 December 2026: all 20 passes finished, each as long as calculated, 34 s in total. It has 96 patches, 24 treatments, 12 passes of PAPERBOI for known shades and 8 new ones.

| Group | Pulses | Hoped for |
|---|---|---|
| A, 9 treatments | -15 V, rest of 0, 15, 60 or 120 frames, +15 V; also split | Olive, grey-green |
| E, 8 treatments | +15 V, rest, -15 V; also in single frames with rests | Yellow with less red |
| C, 7 treatments | -15 V for 4 to 12 frames, then +7.3 V for twice as long; repeated up to 4 times | Purer red |

Replayed offline for all 120,000 dots: every patch gets its own ink and pulses, no treatment ends more than 5.3 V x frames from zero (the linter allows 15), and none is ever further out than 180 (an earlier card reached 300). The pulses take 5.2 s. New for our frames: +7.3 V on the dots, and rests of up to 1 s inside a pass.

**Reading the photo.** The [script](research/read_colour_card.py) that reads the card was first tested on a made-up photo. The old way of calibrating was up to 31.5 dE wrong for colours far from the reference patches. A gentler correction brought that down to 3.0 ([comparison](research/check_calibration.py)). The 16 shades were already chosen with such a gentler method, so they stand. On the real photo of the measuring card, a reference that is left out is still missed by about 5 dE, so only a colour that lies clearly further out than that counts as new.

**What the card showed** (one photo by lamplight, at an angle). 25 of the 96 patches lay in the haze of a reflection and were left out. Known shades that were left out in turn are missed by about 7 dE, so these numbers are a first impression ([measured](research/measured_colour_card_A.json), [script](research/read_colour_card_clean.py)).

| Looked for | Found |
|---|---|
| Purer red | **Yes, two.** `W4, rest 24, L8` is lighter and more colourful than the red ink; `(W4 L8) x4` is a bright orange-red. Both lie about 10 dE outside the ink mixtures, and also outside straight in the camera values, without calibration ([check](research/check_colour_finds.py)). `W8 L16` and `W12 L24` lie only 2 to 4 dE outside: not proven |
| Olive | Partly. With a rest of 60 frames, yellow gets darker without turning brown. But yellow and black dots already mix that colour, so it gives less grain and no new range |
| Grey-green | No. The greys stay nearly neutral, whatever the rest (15 to 120 frames) |
| Yellow with less red | No. The yellow ink is already the best |
| Extra | Black ink can be lifted: `K4 W4` gives dark grey, `(W4 L8) x4` brown, `K8, rest 60, W8` light beige. Within the mixtures, but useful against grain |

W = -15 V, K = +15 V, L = +7.3 V, numbers are frames of 8.4 ms.

### The choice: palette v1

Made from the calculations on 30 December 2026, before a better photo ([search](research/choose_set_free.py), [the set](research/chosen_set.py), [values](research/palette_v1_A.json)). All nine pulses of three passes were free, tried on the three photos plus skin, strong reds, oranges and olive greens. Shades closer than 6 dE to each other were not allowed.

| Pass ([checked](research/chosen_passes.py)) | Pulses | Frames |
|---|---|---|
| 1 | `K4 W4`, `W6 K6`, `W11 K11` | 22 |
| 2 | `W8 L16`, `W4 24 L8`, `(W4 L8) x4` | 48 |
| 3 | `K8 60 W8`, `W10 60 K10`, `W3 24 W3 24 K3 24 K3` | 84 |

| Ink | Shades |
|---|---|
| Black | ink, `K4 W4` dark grey, `(W4 L8) x4` brown, `K8 60 W8` light beige |
| White | ink, `W3 24 W3 24 K3 24 K3` middle grey, `W6 K6` dark blue-grey |
| Yellow | ink, `W3 24 W3 24 K3 24 K3` ochre, `W10 60 K10` olive, `W11 K11` dark olive |
| Red | ink, `W11 K11` dark red, `W8 L16` red, `W4 24 L8` bright red, `(W4 L8) x4` orange-red |

| Predicted error, with grain | Horse | Tulips | Canal | Skin | Strong reds | Oranges | Olive greens |
|---|---|---|---|---|---|---|---|
| The 16 of before | 4.0 | 9.9 | 2.2 | 3.9 | 9.8 | 7.7 | 7.9 |
| Palette v1 | 3.5 | 9.0 | 1.6 | 3.1 | 6.6 | 5.5 | 7.0 |

- On average 25% less error for 154 frames, 1.3 s of pulses. Neighbouring sets score the same within 1%.
- It holds when the measured colours are wrong: better in all 40 random draws, 8% in the worst one, and 18% better if the reds are only half as different as measured.
- All pulses pass the linter. `(W4 L8) x4` ends furthest from zero, at -5.3 V x frames.
- ChatGPT reviewed the choice and would keep it as "experimental palette v1". On its advice `W2 K2` was replaced, because a pulse that short may depend on temperature, and the greys were spread more evenly.
- **Not known yet:** whether the shades stay the same at another temperature, after another picture, or on another frame. Greys from black ink and from white ink could then drift apart. The next measurement should draw exactly these three passes, several times.

**First photo in palette v1.** The tulips were drawn once on the frame of kind A on 30 December 2026 ([script](research/photo_v1.py)): all three passes finished, 23 s in total, against 28 to 34 s for the test cards. Predicted error for the whole picture (mean dE):

| | Passes | Tulips | Horse |
|---|---|---|---|
| Palette v1, 16 shades | 3 | 8.7 | 3.5 |
| PAPERBOI, 64 shades | 20 | 10.1 | 2.6 |

The horse in palette v1 is prepared, not drawn. How much a new shade shifts beside other shades was not measured; PAPERBOI's value for the nearest shade is used.

**What the photo of the tulips showed.** The owner's photo was sharp enough to find every dot back ([corners](research/find_dots.py), [bend](research/find_dots_bend.py)), so about 105,000 dots could be compared with the [model](research/model_against_photo.py). The red is bright and even, without blotches. Two things went wrong:

| Seen | Cause | Change in version 2 |
|---|---|---|
| Flowers are flat, shadows gone | `W11 K11` on red is only about 4 L* darker than `W8 L16`, not 8 | The real value is used, so shadows now also get black dots |
| Loose white dots in the red | The photo asks for light pink there; the search made it with white | No white, beige or yellow ink inside red; light places get the two light reds. The asked hue is moved to that of the red ink |

Lightness of shades in a drawn photo, against the card (tested on parts of the photo that were left out: error 0.066 to 0.055):

| Shade | Card | In a photo |
|---|---|---|
| White, `W6 K6` | 22 | 35 |
| White, `W3 24 W3 24 K3 24 K3` | 38 | 42 |
| Yellow, `W10 60 K10` | 31 | 39 |
| Black, `K4 W4` | 31 | 29 |
| Red, `W11 K11` | 18 | 22 (only the step to `W8 L16` is known) |

Only lightness was taken over ([script](research/relearn_lightness.py), [values](research/palette_v1_in_use_A.json)). The [colours](research/relearn_shades.py) moved to yellow all together, which is the lamplight. How light the reds are on an absolute scale is still unknown.

[Version 2](research/photo_v2.py) keeps the same pulses and also enlarges local light differences in red by 1.5. Predicted with the new values ([script](research/judge.py)). The tulips of version 2 were drawn once on 30 December 2026: all three passes finished, 23 s.

| | Tulips v1 | Tulips v2 | Horse v1 | Horse v2 |
|---|---|---|---|---|
| Lightness error | 2.2 | 0.9 | 3.2 | 0.8 |
| Colour error in all | 9.1 | 10.0 | 4.9 | 3.4 |
| Shading in the red matches the photo (1 = fully) | 0.79 | 0.96 | | |
| Bright specks in red, per 10,000 dots | 70 | 22 | | |

The colour error of the tulips goes up because version 2 no longer tries to make pink. The reds may come out more orange. Since `W6 K6` is so close to the middle grey, its place can go to another shade in a next palette.

**What the photo of version 2 showed.** Compared dot by dot with the photo of version 1 ([dots](research/find_dots_any.py), [comparison](research/compare_photos.py)), on the same red places:

| Measured in the photos | Version 1 | Version 2 |
|---|---|---|
| Shading in the red matches the photo (1 = fully) | 0.74 | 0.93 |
| Light specks in red, per 10,000 dots | 210 | 95 |
| Dark specks in red, per 10,000 dots | 0 | 201 |
| Hue of the red, degrees (higher = more orange) | 38 | 46 |

- The flowers are round now. The model had predicted 213 and 79 light specks, so it can be trusted for this.
- Most of the orange is the lamp and the camera: `W8 L16`, the same shade in both, also moved 6 degrees. About 2 degrees belong to version 2. A photo of both under the same light has to confirm this.
- The steps between the reds are as assumed (`W11 K11` to `W8 L16` 4 L*, to `W4 24 L8` 3, to `(W4 L8) x4` 11). Now red ink was in the picture too: `W8 L16` is about 3 L* lighter.
- New fault: loose black dots in the red field.

[Version 3](research/photo_v3.py) allows black inside red only in real shadow and enlarges local differences by 1.2 instead of 1.5. Predicted, not drawn: shading 0.95, light specks 79 to 46, dark specks 128 to 6 per 10,000. The pulses are the same. The horse hardly changes (298 of 120,000 dots). The horse of version 3 was drawn once on 30 December 2026: all three passes finished, 23 s. It tests the greys, browns and olive.

**What the photo of the horse showed** ([measured](research/horse_shades.py)). Face, eye and wall are clear, without blotches. The greys were within 3 L* of the corrected values, so that correction holds in another picture. But the browns came out ochre, for one reason: `W11 K11` on yellow, used for 13% of the dots, had not been corrected yet.

| `W11 K11` on yellow | L* | a* | b* |
|---|---|---|---|
| Value used so far | 23 | 8 | 16 |
| Between other dots | 38 | 13 | 26 |
| Even patches | 31 | 18 | 34 |
| New value, lamplight taken off by eye | 34 | 12 | 25 |

The new value explains the parts of the photo that were left out better: error in these dots 0.081 to 0.061 ([test](research/test_dark_olive.py)). With the [real values](research/palette_v1_in_use2_A.json), the 16 shades are still within 1% of the best choice, and 20 or 24 shades bring nothing more ([search](research/chosen_set_real_values.py)).

[Version 4](research/photo_v4.py) only uses this value; the pulses stay the same. Horse, both judged with the real values: colour error 5.2 to 4.0, lightness error 2.5 to 0.9. The tulips hardly change. The horse of version 4 was drawn once on 30 December 2026, 21:36: all three passes finished, 23 s.

Open question: why pulses are weaker in a photo than on the test card. Possible causes are the patch size, the later passes, or a slow drift back after drawing. A photo of the same picture after a day would test the last one.

**What the photo of version 4 showed** ([comparison](research/compare_horses.py)). The coat is dark brown now. Measured in the two photos, against the asked picture:

| Horse | Version 3 | Version 4 |
|---|---|---|
| Colour error (mean dE) | 8.4 | 5.9 |
| Lightness error | 4.4 | 2.7 |
| Barn, asked L* 22 | 29 | 24 |
| Grain in the barn | 1.2 | 1.2 |

- Most shades came back within 2 L* in this second drawing, so the palette repeats on this frame. `(W4 L8) x4` on black varied more (27 and 36 between other dots, 27 and 30 in even patches).
- The barn shows loose ochre dots on black when seen from close by. Calmer patterns hardly help (dot contrast 9.4 to 8.9) and cost colour: the palette has no dark brown left.

**W-K pulses work at about 60% in a photo** ([calculation](research/pulse_strength.py)). `W6 K6` on white looks like 3.5 to 3.8 frames on the card, `W11 K11` on yellow like 5.9 to 7.1. The cause is not known.

**Palette v2, predicted.** `W18 K18` takes the place of `W11 K11`, to get the dark shades of the card back. Pulses up to 20 frames were drawn on this frame before. The passes become 36, 48 and 84 frames, 1.4 s in total, and pass the linter ([script](research/photo_v5.py), [values](research/palette_v2_predicted_A.json)). If the 60% holds: colour error of the horse 4.0 to 3.4, dot contrast in the barn 9.4 to 5.7. The horse of version 5 was drawn once on 30 December 2026, 21:46: all three passes finished (305, 405 and 700 ms), 23 s.

**What the photo of version 5 showed** ([comparison](research/compare_horses_all.py)). The longer pulse did what was predicted:

| | Predicted | Measured |
|---|---|---|
| `W18 K18` on yellow, L* | 23 | 23 between other dots, 18 in even patches |
| Dot contrast in the barn | 9.4 to 5.7 | 9.6 to 5.5 |
| Lightness of the barn, asked 22 | | 22 (version 4: 24) |

- The barn is an even dark brown, the coat shows real transitions. No blotches.
- Over the whole picture the error is the same as version 4 within what one photo can show: colour 6.2 against 5.9, lightness 2.7 and 2.7.
- **No leftover of the picture before.** From the tulips to the three horses: 0%, 1% and 2%, each with an error of 1% ([calculation](research/leftover.py)). From horse to horse this cannot be measured: the control, with a picture that did not exist yet, failed.
- `W18 K18` on red was used too little (90 dots) to judge. The tulips of version 5 would show it. They were sent to the frame once on 30 December 2026, 22:10, and it started drawing; the computer lost the connection before the report came in. The owner confirmed that the tulips are on the frame; the times of the three passes are not known.

**Palette v2 is the one to go on with.** Still to test: whether the shades change after a day (the horse was replaced the same evening, so this test starts again with another picture; its [values](research/horse5_day0_A.json) are kept), another temperature, and another frame.

**What the photo of the tulips in version 5 showed** ([comparison](research/compare_tulips.py), [per part](research/shading_by_part.py)). Same red places in all photos:

| Measured in the photos | Version 1 | Version 2 | Version 5 |
|---|---|---|---|
| Dark red below `W8 L16`, L* | 2 | 4 | 9 (predicted 8) |
| Light specks in red, per 10,000 dots | 210 | 95 | 45 (predicted 49) |
| Dark specks in red, per 10,000 dots | 0 | 201 | 9 (predicted 9) |
| Shading matches, flowers in front | 0.76 | 0.96 | 0.93 |
| Strength of that shading (1 = as asked) | 0.47 | 1.11 | 0.80 |

- `W18 K18` works on red ink too, so palette v2 is right in both pictures.
- The shading is a little softer than in version 2. Enlarging it more (1.5 instead of 1.2) would double the light specks (49 to 99, calculated), so the setting stays.
- The far field was not sharp enough in this photo to judge the shading there.
- The red looks orange in both evening photos. How much of that is the lamp needs a photo by daylight.

**Palette v2 and these settings are the result of the trial.** The [values of the first evening](research/tulips5_day0_A.json) are kept for the test after a day.

## What was built

### How it draws

First the panel's own refresh in four inks, then three short passes with pulses of our own, 1.4 s together. A photo takes about 23 s, against about 20 s without. Every pass starts with a reset, gives each dot one of three pulses or none, and ends with the panel's power off.

| Pass | Pulses | Used on |
|---|---|---|
| 1, 36 frames | `K4 W4`, `W6 K6`, `W18 K18` | black; white; yellow and red |
| 2, 48 frames | `W8 L16`, `W4 24 L8`, `(W4 L8) x4` | red; red; red and black |
| 3, 84 frames | `K8 60 W8`, `W10 60 K10`, `W3 24 W3 24 K3 24 K3` | black; yellow; white and yellow |

A dot gets one pulse at most. The [table maker](../firmware/picpak/tools/make_photo_tables.py) encodes them, reads them back from the bytes, checks the charge (at most 5.3 V x frames left over, limit 15) and refuses anything but the tables that drew the test photos.

### App

| Part | What it does |
|---|---|
| `render/shades.py`, `render/shades_a.json` | A photo to 16 shades, with the measured colours of the shades and how much a neighbour shifts them |
| `render/shades_search.c` | PAPERBOI's search, unchanged. It visits every dot many times, so it is in C. It is compiled while the app's image is made; the compiler stays out of it |
| `photo16.py` | Makes the second image of a screen in the background, next to the one in four inks |
| `frame_server.py` | Offers it to a frame that asks for it |

- Only photos. Text, lists, combinations and a photo split over screens stay in four inks.
- On the development Mac a photo takes 1.5 to 5 s and about 160 MB of memory while it is made. Not measured on a Home Assistant Green or a Raspberry Pi.
- A frame that asks waits up to 6 s for the image. After that it gets four inks, and the shades at its next visit.
- Over Bluetooth a frame gets four inks. It keeps a photo in 16 shades that it already shows.
- The previews of the screen show the 16 shades once the frame has them or gets them at its next visit.
- *Save as PNG* on the page of a screen gives the shades when they are on the panel.

### Between frame and app

| | |
|---|---|
| Report | `photo16`: the panel answers with the same number as the one it was tried on. `photo16_stopped`: it went wrong three times in a row |
| Request | `GET …/frame?photo16=1`: right now a photo in 16 shades can be drawn |
| Answer | `"photo16": true` when the image is one |
| Image | 60,012 bytes in varanu5's `PPC1` layout: name, set of shades (`S`, ours), CRC-32, two dots a byte, bottom row first |
| Setting | `photo16` in the configuration a frame gets; off makes it forget failures |

### Frame

| Part | What it does |
|---|---|
| `photo16.c` | Checks the image and turns shades into inks and pulses |
| `epd_photo.c` | Asks the panel who it is, draws, and remembers how that went |
| `picture.c` | Memory for a photo, only while there is one |
| `image_store.c` | Keeps a photo on the frame. It fills a whole 64 KB place, so the part that was never used before must be blank first |

A frame asks for a photo in 16 shades only when all of this is true: the panel says `060101` twice, the battery is at 40% or more, there is memory for it and 40 KB beside it, no earlier drawing is unfinished, and it did not go wrong three times in a row.

Before the first pulse the frame notes that it started. If the power fails or the panel stops answering, that note keeps the mode off until a normal refresh has succeeded. The frame then asks for its image again after half a minute.

## Settings

*Photos in 16 shades (experimental)* is in a screen's Display tab, off by default, and only shown for a frame that can do it.

There is no test card to choose between kind A and B, as PAPERBOI has. The shades were measured on one frame of kind A; the panel cannot tell which kind it is. On a frame of kind B the colours will be off, and these pulses have never been tried on one.

## Tests

- **App:** layout, damage, turning, exact inks stay clean, shading, who gets which image, waiting, failures, preview, setting.
- **Firmware, on a computer:** the real drawing code on a panel made of code. Wrong or damaged images, another panel, a hang in every refresh, a transfer that fails at every moment, a power cut, three failures in a row. Keeping images of both sizes, with a power cut at every write and photos of the owner around them.
- **Once, by hand:** every command to the panel compared with the program that drew the test photos: 121,927 steps, no difference, for both photos. And the frame's code against the running app, including low battery, no memory and a download that is cut off.

## Still to do

| Step | Done when |
|---|---|
| First frame | 20 photos without errors or visible leftovers; free memory next to Wi-Fi measured |
| Trial | Two weeks on one frame. No lasting marks; battery use per photo known |
| Release | Still off by default and marked experimental |

Not tested yet: whether the shades change after a day, a cold or warm room, a second frame, and a photo of the panel by daylight.

## Licences

PAPERBOI and Niesner's code: MIT; the notices are in `shades_search.c` and `make_photo_tables.py`. Niesner's documentation: CC BY 4.0. His tables are not used. varanu5: AGPL-3.0, like this repository. The zero-volt ending of a pulse is Nic Limper's idea.

## Sources

- E Ink patents: [US11688357B2](https://patents.google.com/patent/US11688357B2/en), [US11984090B2](https://patents.google.com/patent/US11984090B2/en)
- Niesner: [modes](https://github.com/jonasniesner/epaper-lut-research/blob/main/docs/all-modes.md), [format](https://github.com/jonasniesner/epaper-lut-research/blob/main/docs/format-bwry.md), [safety](https://github.com/jonasniesner/epaper-lut-research/blob/main/docs/safety.md), [results](https://github.com/jonasniesner/epaper-lut-research/blob/main/docs/results.md)
- PAPERBOI: [README](https://github.com/tjp/paperboi)
- varanu5: [Chroma 16](https://github.com/varanu5/picpak-tesserae-client/blob/main/docs/chroma.md)
- This replaces "defer custom waveforms" in [GitHub findings](GitHub%20findings%202026-11-30.md); see item 63 of [Decisions](Decisions.md).
