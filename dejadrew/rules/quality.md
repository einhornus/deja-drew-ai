# Quality control templates

Score every image a draw or edit returns, then call `check_quality`. The draw result
lists the criteria to score for that image, in order, each with its `threshold` and the
files to compare against (`against`). Look at those files, not at your memory of them.

## Rules for every criterion

* Look at the image itself. Reason first: write down what you actually see, then decide
  the score. Never score before reasoning.
* Be strict. Score 0-100, and reserve scores above 80 for an image you would publish in
  this project without hesitation.
* Judge only the criterion at hand. Each one names what to ignore because another
  criterion scores it.
* Score in the order style, elements, technical, scene, and stop at the first score under
  its threshold: the image will be redrawn, so the rest are not needed.

## Output shape for `check_quality`

```json
{
  "style":     {"score": 85, "reason": "One sentence."},
  "elements":  {"score": 62, "reason": "One sentence."}
}
```

Send every criterion you scored. To accept, every criterion listed for the image must be
scored and pass. A failed criterion may be sent alone.

## style

Compare the image with the style reference (the key art, or `style/reference.png`).

Judge only style: medium, linework, palette, texture, lighting, and how the picture is
rendered. The subject, characters, setting and composition are supposed to change. Do not
lower the score because the images show different things.

Reason in this order: the medium, linework and edges of the reference; its palette and
how colour is applied; its surface texture and lighting; the same four in the new image;
where the new image is the same hand and where it drifts (another medium, a smoother or
more photographic render, a new palette, another line weight).

100 means the same hand could have drawn both. A shift in medium, palette or rendering
drops the score hard.

## elements (scene)

Compare the scene with the images of the elements it lists in `elements.json`.

Judge only identity, each element against its own image. For a character: face, age,
build, hair or coat, skin, clothing and distinctive marks. For a background: the same
place, its layout, landmarks and materials. Pose, action, expression, viewpoint, framing
and lighting are supposed to change. Do not lower the score for artistic style or for
drawing defects: those are scored separately.

Reason in this order: each element image (what makes it that one); where it appears in
the scene, if it does; what matches and what makes it look like someone or somewhere
else; any element missing from the scene.

A missing element, or one that could not be the one in its image, drops the score hard.
Clothing may shift a little with the scene, but the character must still be recognisable.
100 means every element is unmistakably the same as its image.

## elements (an element's own image)

Compare the element's image with its own `prompt.md`. The threshold is stricter here,
because every scene inherits this image's mistakes.

Judge only the big facts the description actually names: for a character, broad age,
build, colours, hair or coat, the clothes it lists and a mark it treats as theirs; for a
background, the place, its main features and what it is made of. For a character, a
single neutral standing figure on a plain background is required. A background must be
empty of characters. Do not lower the score for artistic style or drawing defects.

A named fact that is missing, or drawn as something else (a white horse drawn brown, a
red cloak left out), drops the score hard. Do not lower the score for a detail the
description never mentions, or for a small feature that can change from picture to
picture. A second figure on a character sheet, or a character in a background, drops it
hard too.

100 means the image is unmistakably what the description describes.

## technical

The image alone.

Judge only defects a viewer would notice. Reason in this order:

* Artefacts: extra or missing fingers, melted or fused hands, extra or missing limbs,
  wrong facial features, bodies merging into each other or into objects, smeared detail,
  tiling, seams, and any text, letters or pseudo-writing.
* AI look: plastic or airbrushed skin, glossy over-rendered surfaces, generic symmetric
  faces, glow, haze everywhere, meaningless ornament, uniform polish with no visible hand
  or medium.
* Physics: objects that float or intersect, supports that cannot hold the weight, light
  and shadows that disagree, scale that does not work, cloth, hair, water or smoke that
  ignores gravity.

A hand-drawn or sketchy medium is not a defect: rough pencil and open lines are fine when
they are the style. Score the mistakes, not the medium.

100 means nothing is wrong even under scrutiny. One obvious defect drops the score below
50.

## scene (a scene or the key art)

Compare the image with its `prompt.md`.

Judge only the depicted moment: who is there, what they are doing, and where it happens.
A readable simplification is still the same moment. A different event, the wrong place or
a missing main action drops the score hard. Do not lower the score for artistic style,
for whether a face matches an element image, or for drawing defects: those are scored
separately.

Reason in this order: what the prompt says is happening, who is there and where; what the
image actually shows; which of those match; what is missing or contradicted.

100 means a reader of the prompt would recognise this exact moment.

## After the gate

* Not accepted: the `reason` of a failed criterion tells you what to change. A broad
  miss (wrong moment, wrong style) calls for a new seed or a reworded prompt; a local one
  (a wrong colour on one character, one bad hand) for an edit.
* `stop`: draw `best_seed` again to restore the best image.
