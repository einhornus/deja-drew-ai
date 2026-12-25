# Improvement log

Scenes (seed 1): ploughman, pilgrims, fox and goose, castle, hall, chest.
Models: "Pro" is google/gemini-3-pro-image ($0.14 a drawing), "nano" is google/gemini-nano-banana-3 ($0.043).

| # | Issue | Change | Drawings used | Verdict |
|---|---|---|---|---|
| 0 | first version: comic black outline, saturated orange, pretty faces, brown vignette (v0) | paragraph rewritten: hair-fine brown pen, thin tint over bare vellum, odd faces | 4 | big jump. Kept |
| 1 | reference still an original | reference: the model's redraw of the hen scene (v1); then wide 21:9 redraws (v1b) | 12 | worse: the model edits the redraw (vine copied, chicks under the king's table), vellum turns to worm-like noise |
| 2 | is it the shape or the redraw? | A/B: cropped redraw against the original strip | 16 | the redraw gives noise again, the original is far better. The guide's "redraw the reference" step is dropped for this style (v2) |
| 3 | vellum too dirty | "clean smooth vellum" | 19 | slick digital illustration: rolled back (v2x) |
| 4 | figures too big, perspective | smaller figures, no perspective, "museum photograph" | 22 | castle excellent; book edges appear, horses naturalistic (v3) |
| 5 | book edges, narrow sample | reference: two original strips | 25 | hall good, edges stay (v4) |
| 6 | book edges, heavy line | opens with "tight detail", pen line paragraph last | 28 | hall and chest good (v5) |
| 7 | heavy line, price | nano instead of Pro | 30 | finer pen, better scale, a third of the price; vine copied with a seam (v5n) |
| 8 | seam, brown tone | reference with evened vellum and one vine | 39 | fox and hall outstanding; in a comparison Pro wins only on the castle (v6, v6p) |
| 9 | storybook castle and chest | windmill added to the reference, "next leaf of the same book" | 45 | most even set, but the same vine in five of six (v7) |
| 10 | copied vine | no vine in the reference | 48 | new vines, but maple leaves and a softer hand (v8) |
| 11 | maple leaves | a row of four different original vines in the reference | 54 | period leaves, varied vines (v9). Left: a man nobody asked for beside the chest, two vines, page edge line |
| 12 | those three | pasted edges cleaned out of the reference; one vine in one place; no person unless named; plain coins | 60 | all three gone, best castle (v10) |
| 13 | in a test project the character sheet is modern watercolour on stained parchment, and the scene inherits it | paragraph: clean even vellum without stains; what a character sheet is | 64 | stains gone, sheet closer |
| 14 | same | style image last in `reference_order`; smaller figure on the sheet | 66 | sheet better, but the scene copies its pose: order rolled back |
| 15 | same | Pro in the test project | 68 | scene turns to noise when Pro sees its own drawing: nano stays |
| 16 | same | paragraph: attached images give identity only, the painter draws them anew | 70 | scene much closer: new pose, period vine, pen dashes on the cat. Kept |
| 17 | check | full set with the new paragraph | 76 | clean vellum, best hall, castle slightly more storybook than v10: saved as v11, the end of the first loop |

## Second loop: a reference drawn by the model

Rows 1 and 2 rejected the redraw step on tests with Pro only. nano redraws the originals very well and does not
turn its own drawings into noise, so the guide's step is back. 20 iterations planned.

| # | Issue | Change | Drawings used | Verdict |
|---|---|---|---|---|
| 1 | reference is not made by the model | nano redraws the hen, windmill and sower scenes from the originals; reference = windmill; paragraph names nothing from the reference | 82 | the redraws are excellent; but a 3:2 reference is used as a canvas: same vine and ground on the same pixels (v12) |
| 2 | same | reference = hen redraw | 84 | same fault, dirtier vellum. Not kept |
| 3 | reference used as a canvas, few kinds of subject | nano redraws a portrait sheet of three originals: feast, ship, windmill (seed 1 of 2) | 86 | very close to the originals, clean vellum |
| 4 | same | that sheet as reference, full set | 92 | new vine in every image, clean vellum, nothing copied; but the hand is soft modern watercolour (v13, current) |
| 5 | watercolour hand | paragraph halved; describes dense body colour, dark modelling, white pen lines | 95 | stronger colour, medieval vines; shapes still storybook (v14) |
| 6 | same | Pro with nano's reference | 96 | dense modern gouache at three times the price. Not kept |
| 7 | same | very short "facsimile photograph" paragraph | 98 | best brushwork, but copies the vine; storybook castle. Not kept |
| 8 | same | one large crop of the feast as reference | 99 | softer. Not kept |
| 9, 10 | natural people, perspective | formula for faces and animals; "front view only" with the geometry of chest, castle, bridge, river | 102 | chest seen from the front, castle and river convincing; people hardly changed (v15) |
| 11 | ship's big initial in the reference | second sheet: feast, hen, windmill; the redraw needs an exact description or modern people appear | 106 | seed 1 good |
| 12 | same | second sheet as reference | 109 | dense fox and cock, rich hall; copies the berry vine and the blue cloth, adds a servant (v16) |
| 13 | too polished; extra people | patchy, flaked old paint; only the people named, in that number | 112 | extra servant gone, flaking works; vine still copied (v17) |
| 14 | copied vine, natural horses, big chest | vine with its own course and more leaves; stiff legs; plain wood | 115 | new vines in two of three; horses and chest unchanged (v18) |
| 15 | same | animals described as cousins of the reference's horse, dog and hen | 118 | darker, heavier animals, fox very good; horses still trot (v19) |
| 16 | not tested in a project | character and scene in a project; nothing painted under the feet | 120 | clean vellum, character kept, ground smear gone; granary in perspective (v20) |
| 17 | granary, heavy contour | house as one front; hair-thin line; vine enters from the edge | 123 | finer line, better castle; granary still shows two sides (v21) |
| 18 | reference has berry vines only | third sheet with the leaf vines kept beside the hen (seed 1 of 2) | 125 | closest redraw so far |
| 19 | same | third sheet as reference | 128 | best ploughman of all, a different vine in each image (v22) |
| 20 | blue cloth copied; project scenes | the cloth and vines are not repeated; attached images give identity only; full set and project | 136 | blue cloth gone, best hall, character kept in the scene; chest and castle fall back into perspective (v23, current) |

Known issues of v23: chest, castle and houses often show a second side (v15 and v21 did better there); riding horses
trot and look natural; nun and queen are prettier than the originals; the miller gets a tonsure; the vellum darkens a
little at the edges in some images. Do not switch this style to google/gemini-3-pro-image: scenes with a character
attached break into noise.
