# Quality control templates

Score every image a draw or edit returns, then call `check_quality`. The draw result
lists the criteria to score for that image, in order, each with its `threshold` and the
files to compare against (`against`). Look at those files, not at your memory of them.
Open the transparent ones (images whose background was removed) with `view_image`: a viewer
may put black behind them, which hides dark lines.

## How to score a criterion

Every criterion is scored the same way, in this order. The order matters: the score must
come out of the reasoning, never be decided first and justified afterwards.

1. **Reasoning.** Walk the criterion's checklist below, step by step, and write down what
   you actually see in the image and in the files you compare it with. Describe before you
   judge.
2. **Deviations.** List every way the image departs from what the criterion asks, each
   with a severity from that criterion's severity table. List each flaw once, under the
   criterion that owns it. When unsure between two severities, take the more severe one.
3. **Score.** Only now pick the score, inside the band the deviations set (the shared
   scale below), using the placement rule.

`check_quality` refuses a score written before its reasoning, and a score outside the band
its deviations set.

Judge only the criterion at hand: each one names what to ignore because another criterion
scores it. Score in the order style, elements, technical, scene, and stop at the first
score under its threshold: the image will be redrawn, so the rest are not needed.

## The shared scale

The worst deviations set the band:

| Deviations found | Band |
|---|---|
| none, after a careful look | 95-100 |
| 1-2 minor | 85-94 |
| 3 or more minor | 70-84 |
| 1 major (and any minor) | 50-69 |
| 2 or more major | 25-49 |
| any critical | 0-24 |

**Placement within the band.** Start at the middle of the band. Move toward the top when
the deviations are small, peripheral (background, edges, small figures) and few for the
band; move toward the bottom when they are large, central (the main subject, faces,
hands in the foreground) or many for the band. Use 100 only when you compared every
checklist item and found nothing at all.

With the default thresholds (80, technical 70, description 89), an image passes with
up to two minor deviations, may pass with three or more small ones, and never passes with
a major one.

## Output shape for `check_quality`

Write the fields of each criterion in this order: `reasoning`, `deviations`, `score`.

```json
{
  "style": {
    "reasoning": "Reference: graphite pencil, open sketchy contours of medium weight, no colour, light hatching for shadow, white paper. New image: graphite pencil, the same open contours and hatching, white paper; the hatching on the coat is denser and darker than anything in the reference.",
    "deviations": [{"severity": "minor", "what": "denser, darker hatching on the coat"}],
    "score": 90
  },
  "elements": {
    "reasoning": "Mara's sheet: grey-haired woman in her sixties, slight build, long green coat with brass buttons, round glasses. In the scene she is the figure at the door: grey hair, slight build, round glasses, but the coat is red and knee length.",
    "deviations": [{"severity": "major", "what": "Mara's coat is red and short instead of long and green"}],
    "score": 58
  }
}
```

Send every criterion you scored. To accept, every criterion listed for the image must be
scored and pass. A failed criterion may be sent alone.

## style

Compare the image with the style reference: the key art for a scene of a project that has
one, otherwise `style/reference.png`.

Judge only style: medium, linework, palette, texture, lighting, and how the picture is
rendered. The subject, characters, setting and composition are supposed to change. Do not
lower the score because the images show different things.

Checklist (reasoning): the medium, linework and edges of the reference; its palette and
how colour is applied; its surface texture and lighting; the same four in the new image;
where the new image is the same hand and where it drifts.

| Severity | Means | Examples |
|---|---|---|
| minor | A local drift you see only side by side; the image still sits in the same series. | heavier lines in one area; one off-palette accent; one region shaded more smoothly |
| major | One whole attribute has drifted; a viewer of the series would notice. | line weight changed throughout; palette warmer or more saturated overall; a different shading method; the paper or brush texture gone; dramatic lighting in a flat style |
| critical | Another medium or rendering; it could not pass as the same hand. | photographic or 3D render for a pencil style; flat vector for watercolour; full colour for a monochrome style |

## elements (a scene or the key art)

Compare the image with the images of the elements it lists in `elements.json`. For the
key art, every scene inherits what it shows: count a changed colour or costume on a main
character as major, not minor.

Judge only identity, each element against its own image. For a character: face, age,
build, hair or coat, skin, clothing and distinctive marks. For a background: the same
place, its layout, landmarks and materials. Pose, action, expression, viewpoint, framing
and lighting are supposed to change. Do not lower the score for artistic style or for
drawing defects: those are scored separately.

Checklist (reasoning), for each element: what makes it that one in its image; where it
appears in the scene, if it does; each identity feature, matched or not.

| Severity | Means | Examples |
|---|---|---|
| minor | A small feature is off; the element is still plainly the same one. | a slightly different shade of the same colour; hair a little longer; a small accessory missing; a button or stripe count off; a window moved in a background |
| major | A defining feature is wrong, though the element can still be identified. | another hair or coat colour; a main clothing item changed or missing; a different age bracket or build; a distinctive mark gone; a background landmark missing or replaced |
| critical | The element is missing, or reads as someone or somewhere else. | a listed character absent; a different face and body; the wrong place |

## description (an element's own image)

Compare the element's image with its own `prompt.md`. Its threshold is usually higher
than the scene ones, because every scene inherits this image's mistakes.

Judge only the big facts the description actually names: for a character, broad age,
build, colours, hair or coat, the clothes it lists and a mark it treats as theirs; for a
background, the place, its main features and what it is made of. Do not lower the score
for a detail the description never mentions, for artistic style, or for drawing defects.

Checklist (reasoning): list every fact the description names; for each, what the image
shows; then the format: a character is a single neutral standing figure on a plain
background, a background is empty of characters.

| Severity | Means | Examples |
|---|---|---|
| minor | A named fact is there but approximate. | a red cloak drawn crimson; a named satchel shaped differently; a slightly unusual stance |
| major | A named fact is missing or contradicted, or the format is off. | a white horse drawn brown; the red cloak left out; a child drawn as an adult; a pose that hides the outfit; a busy background behind a character |
| critical | The wrong subject, or the format is broken. | a different creature or place; a second figure on a character sheet; a character in a background |

## technical

The image alone.

Judge only defects a viewer would notice. A hand-drawn or sketchy medium is not a defect:
rough pencil and open lines are fine when they are the style. Score the mistakes, not the
medium.

Checklist (reasoning), region by region (main subject, other figures, background):

* Artefacts: extra or missing fingers, melted or fused hands, extra or missing limbs,
  wrong facial features, bodies merging into each other or into objects, smeared detail,
  tiling, seams, and any text, letters or pseudo-writing (when `config.json` sets
  `"no_text": false`, only text the prompt did not ask for, or garbled text).
* Cut-out, when `config.json` sets `"bg_removal": true`: leftover patches of background, holes in
  the subject, parts of it cut away, a halo along its edge. The draw and
  `view_image` show such an image twice, on the `weak_color` (white by default) and on the
  `strong_color` (magenta by default) of `config.json`: look for these on the strong colour, and
  judge everything else, in every criterion, on the weak one. The missing background, either
  backdrop (a checkboard pattern too) and the second copy are not defects.
* AI look: plastic or airbrushed skin, glossy over-rendered surfaces, generic symmetric
  faces, glow, haze everywhere, meaningless ornament, uniform polish with no visible hand
  or medium.
* Physics: objects that float or intersect, supports that cannot hold the weight, light
  and shadows that disagree, scale that does not work, cloth, hair, water or smoke that
  ignores gravity.

| Severity | Means | Examples |
|---|---|---|
| minor | Seen only on close inspection, away from the focus. | a malformed hand on a small background figure; a small smear; a shadow at a slightly wrong angle; a faint AI sheen in one area |
| major | Noticed at normal viewing. | an extra finger on a foreground hand; a limb fused with an object; legible pseudo-text; a floating object; plastic skin or glossy polish on the main subject |
| critical | The image is broken. | the main character's face or anatomy mangled; bodies merged into one another; heavy tiling or seams; the AI look throughout |

## scene (a scene or the key art)

Compare the image with its `prompt.md`.

Judge only the depicted moment: who is there, what they are doing, and where it happens.
A readable simplification is still the same moment. Do not lower the score for artistic
style, for whether a face matches an element image, or for drawing defects: those are
scored separately.

Checklist (reasoning): what the prompt says is happening, who is there and where; what
the image actually shows; which of those match; what is missing or contradicted.

| Severity | Means | Examples |
|---|---|---|
| minor | A secondary detail is off; the moment is unmistakable. | a named prop missing; a background detail different; a gesture or expression not quite as written |
| major | Part of the moment is wrong; it takes effort to recognise. | a named character missing; the main action ambiguous or half done; the setting's main feature wrong; the wrong time of day when the prompt makes it matter |
| critical | Another moment. | a different event; the wrong place; the main action missing |

## After the gate

* Not accepted: the deviations of a failed criterion tell you what to change. A broad
  miss (a critical deviation, or a wrong style or moment) calls for a new seed or a
  reworded prompt; a local one (a wrong colour on one character, one bad hand) for an
  edit.
* `stop`: call `restore_image` with `best_draw` to bring the best image back.
