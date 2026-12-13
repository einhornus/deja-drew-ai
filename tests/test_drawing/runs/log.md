# Prompt-wording iterations (scene test, seeds 1-3)

Score: bad images out of 3 (refusal, missing/extra characters, reference redrawn as the picture, style broken).

| Iter | Change | Seed 1 | Seed 2 | Seed 3 | Bad |
|---|---|---|---|---|---|
| 0 | baseline: softened background note | key art redrawn (rabbit, owl, stump) | refused | good | 2 |
| 1 | style note: positive wording, "only its drawing style carries over; who and what appear come from the other references and the description" | ok, busy trees | background redrawn in ink, fox missing | very good, airy | 1 |
| 2 | background note: "a guide to the setting, not a picture to draw over: make a new drawing…"; scene rule opens "Make one new drawing of the scene." | ok | refused | very good | 1 |
| 3 | intro: references "are guides for one new drawing, described at the end"; background note: "Redraw it from the scene's own viewpoint and framing, not this image's" | very good, airy | background redrawn in ink, fox missing (same as iter 1) | very good | 1 |
| 4 | element titles name a background a "place", not "(background)" | key art redrawn (owl, stump, toadstools) | very good, airy (first time seed 2 works) | good | 1 |
| 5 | style title "drawing style", note "A different picture, shown only for how it is drawn…" | key art redrawn (owl, stump) | refused | good | 2 (reverted) |
| 6 | style note back to iter 1; scene rule adds "Its characters are the ones in the character reference images, every one of them, plus any the scene names." | ok | background redrawn in ink (88 s) | very good | 1 |
| 7 | background note without "Redraw": "Shows the place where the scene is set. In the new drawing this place is recognizable by its landmarks, seen from the scene's own viewpoint and framing…" | good | background redrawn in ink | very good | 1 |
| 8 | intro: "Your output is one new drawing, made from scratch… none of the references is to be edited or traced." | good | background only, no animals | gray paper tone, fox lost its dark legs | 2 (reverted) |
| 9 | iter 4 setup (no cast sentence) with the iter 7 background note | key art redrawn (owl, stump) | background redrawn in ink | good | 2 (reverted) |
| 10 | iter 7 setup + character note "This character appears in the new drawing: the same character, recognizable at a glance…" | good | refused | good | 1 (kept) |

Kept: iteration 10. Total spent on the 10 iterations: 3.81 credits.
