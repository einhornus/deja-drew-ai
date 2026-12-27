# Image models

The models that work as `model` in a style's `config.json`, with every size each can draw, its
price, how well it drew a test scene and how long it is likely to last.

Measured on 2026-12-27 through OpenRouter's `/api/v1/chat/completions`, the endpoint DejaDrew
uses. Prices change; check [OpenRouter](https://openrouter.ai/models?output_modalities=image).

> [!CAUTION]
> ## 🛑 Two models retire within three months. Do not start a project with them.
>
> | Model | Stops working | Move to |
> |---|---|---|
> | **`openai/gpt-5.4-image-2`** | **2027-02-10** | `google/gemini-nano-banana-2.1`, or `sourceful/riverflow-v2.7-pro` for the closest quality |
> | **`google/gemini-2.5-flash-image`** | **2027-03-15** | `google/gemini-nano-banana-2.1` |
>
> A style is tied to its model: changing the model changes the look and makes every image drawn so far stale.
> **OpenAI's date is for `gpt-image-2`**, the model `gpt-5.4-image-2` draws with; OpenRouter may switch it to
> a newer one instead of removing it, but then the look can change without warning.

> [!WARNING]
> **Likely to go during 2027** (estimates): `gemini-3.1-flash-image`, `seedream-4.5`, `flux.2-pro`, `flux.2-flex`
> and `flux.2-max`. Fine for a short job, a poor choice for a series that has to go on. See [Lifetime](#lifetime).

## Which model to use

| You need | Use | Why |
|---|---|---|
| The default choice | **`google/gemini-nano-banana-2.1`** | 94 of 100 for $0.045, and new enough to last |
| Large volume, checked only by the agent | **`bytedance-seed/seedream-5-0-flash`** | 91 of 100 for $0.018, and draws 2K at that price |
| The best image, whatever the price | **`sourceful/riverflow-v2.7-pro`** | 95 of 100; $0.16 or $0.31, up to about 140 seconds an image, small maker |
| A new viewpoint of a known place | **`sourceful/riverflow-v2.5-pro`** or **`google/gemini-3-pro-image`** | they redraw the background instead of copying its reference |

Do not use for scenes with several references: every FLUX.2 model, `riverflow-v2.5-fast`,
`gemini-3.1-flash-image`, `gemini-3.1-flash-lite-image` and `seedream-5-0-lite`. Each failed the test scene.

## Ranking: what a usable image costs

A bad image has no value: it is thrown away and drawn again. So the models are ranked by what it costs to
get **one image good enough to keep**, counting the failed attempts and the work of checking each one:

    cost of a usable image = (price of a draw + cost of checking it) / chance that it is usable

| # | Model | Score | Chance usable | Price of a draw | **Usable image, checked by a person** | Usable image, checked by the agent only | Works until |
|---|---|---|---|---|---|---|---|
| 1 | `google/gemini-nano-banana-2.1` | 94 | 77% | $0.045 | **$0.71** | $0.12 | ~ spring 2028 |
| 2 | `bytedance-seed/seedream-5-0-flash` | 91 | 65% | $0.018 | **$0.80** | $0.11 | ~ early 2028 |
| 3 | `openai/gpt-5.4-image-2` | 95 | 80% | $0.14 to $0.18 | **$0.82** | $0.26 | 🛑 2027-02-10 |
| 4 | `bytedance-seed/seedream-5-5` | 91 | 65% | $0.066 | **$0.88** | $0.18 | ~ spring 2028 |
| 5 | `sourceful/riverflow-v2.5-pro` | 92 | 69% | $0.105 | **$0.88** | $0.22 | ~ late 2027 |
| 6 | `bytedance-seed/seedream-4.5` | 90 | 60% | $0.040 | **$0.90** | $0.15 | ⚠️ ~ mid 2027 |
| 7 | `google/gemini-nano-banana-3` | 90 | 60% | $0.045 | **$0.91** | $0.16 | ~ mid 2028 |
| 8 | `sourceful/riverflow-v2.7-pro` | 95 | 80% | $0.16 or $0.31 | **$0.92** | $0.36 | ~ mid 2028 |
| 9 | `google/gemini-3-pro-image` | 92 | 69% | $0.143 | **$0.93** | $0.28 | ~ late 2027 |
| 10 | `sourceful/riverflow-v2.6-pro` | 92 | 69% | $0.16 or $0.30 | **$1.06** | $0.41 | ~ early 2028 |
| 11 | `google/gemini-2.5-flash-image` | 86 | 40% | $0.039 | **$1.34** | $0.22 | 🛑 2027-03-15 |
| 12 | `bytedance-seed/seedream-5-0-pro` | 85 | 35% | $0.098 | **$1.69** | $0.42 | ~ early 2028 |
| 13 | `bytedance-seed/seedream-5-0-lite` | 78 | 12% | $0.035 | **$4.49** | $0.71 | ~ late 2027 |
| 14 | `google/gemini-3.1-flash-image` | 73 | 5% | $0.068 | **over $10** | $2.49 | ⚠️ ~ autumn 2027 |
| 15 | `black-forest-labs/flux.2-max` | 74 | 6% | $0.248 | **over $10** | $5.20 | ⚠️ ~ late 2027 |
| 16 | `black-forest-labs/flux.2-pro` | 70 | 3% | $0.104 | **over $10** | $5.79 | ⚠️ ~ late 2027 |
| 17 | `google/gemini-3.1-flash-lite-image` | 69 | 2% | $0.035 | **over $10** | $3.88 | ~ late 2027 |
| 18 | `black-forest-labs/flux.2-flex` | 71 | 3% | $0.297 | **over $10** | over $10 | ⚠️ ~ late 2027 |
| 19 | `black-forest-labs/flux.2-klein-4b` | 18 | under 1% | $0.021 | **over $10** | over $10 | ~ 2028 |
| 20 | `sourceful/riverflow-v2.5-fast` | 12 | under 1% | $0.07 to $0.105 | **over $10** | over $10 | ~ late 2027 |

How the numbers are made, so you can put in your own:

* **Score** is measured, on one image per model: see [Scores](#scores).
* **Chance usable** is an assumption, an S-curve of the score: 1 / (1 + e^((88 - score) / 5)). A score of
  95 is 80%, 90 is 60%, 85 is 35%, 80 is 17%, 70 is 3%, 50 is under 1%. So quality near the top is worth a lot and a 50 is worth nothing. The only
  repeated draws there are fit it roughly: `gemini-3-pro-image` (92) gave 18 good images of 33 in the wording trials
  (`tests/test_drawing/runs/log.md`), 2 of 3 with the wording kept; the curve says 69%.
* **Checking a draw** is an assumption too: $0.50 for a person (a minute at $30 an hour), $0.05 for the agent's tokens.
* **What it tells you**: once a person looks at the images, their time costs more than the drawing, and the better
  model wins over the cheaper one. Only when nobody looks does the lowest price win.
* Prices that vary are taken at the middle. Ranks a few cents apart are ties. Of 18 variants tried (gentler and
  stricter curves, both checking costs), `gemini-nano-banana-2.1` was first or second in all and `seedream-5-0-flash` in 15:
  it drops to third or fourth when the demands are strict and a person checks.

## Lifetime

Dates in bold are announced. Those with "~" are **our estimates**, made on 2026-12-27 from how long the same maker's
earlier image models lasted: Google about 17 months, OpenAI 10 to 18 and getting shorter, ByteDance roughly 7 to 19,
Black Forest Labs about 15. They can be wrong by half a year either way.

| Model | Released | Works until | Why |
|---|---|---|---|
| `openai/gpt-5.4-image-2` | 2026-04-21 | **2027-02-10** | Announced: OpenAI shuts down `gpt-image-2`, which this model draws with. OpenRouter shows no date of its own yet. |
| `google/gemini-2.5-flash-image` | 2025-08-26 (final 2025-10-02) | **2027-03-15** | Announced by Google and OpenRouter. |
| `google/gemini-3.1-flash-image` | 2026-02-26 (final 2026-05-28) | ~ autumn 2027 | Google promises it until 2027-05-28 only, and already names Nano Banana 3 as its replacement. |
| `bytedance-seed/seedream-4.5` | 2025-12-03 | ~ mid 2027 | No date announced. The oldest Seedream here, with four newer ones out. |
| `black-forest-labs/flux.2-pro` | 2025-11-25 | ~ mid to late 2027 | No date announced, but FLUX 3 is out since October 2026, and Black Forest Labs gave only 4 weeks' notice for FLUX.1 Pro 1.0. |
| `black-forest-labs/flux.2-flex` | 2025-11-25 | ~ mid to late 2027 | As `flux.2-pro`. |
| `black-forest-labs/flux.2-max` | 2025-12-16 | ~ mid to late 2027 | As `flux.2-pro`. |
| `google/gemini-3-pro-image` | 2025-11-20 (final 2026-05-28) | ~ late 2027 | Google promises it until 2027-05-28; no date announced. |
| `google/gemini-3.1-flash-lite-image` | 2026-06-30 | ~ late 2027 | Google promises it until 2027-06-28; no date announced. |
| `bytedance-seed/seedream-5-0-lite` | 2026-02 | ~ late 2027 | No date announced. ByteDance still names it as the replacement for older models. |
| `sourceful/riverflow-v2.5-fast` | 2026-06-04 | ~ late 2027 | No date announced. A small maker with a new version every few months: the least certain estimates. |
| `sourceful/riverflow-v2.5-pro` | 2026-06-04 | ~ late 2027 | As `riverflow-v2.5-fast`. |
| `bytedance-seed/seedream-5-0-pro` | 2026-07-08 | ~ early 2028 | No date announced. |
| `bytedance-seed/seedream-5-0-flash` | 2026-09 | ~ early 2028 | No date announced. |
| `google/gemini-nano-banana-2.1` | 2026-10-06 | ~ spring 2028 | No date announced. |
| `sourceful/riverflow-v2.6-pro` | 2026-10-29 | ~ early 2028 | As `riverflow-v2.5-fast`. |
| `bytedance-seed/seedream-5-5` | 2026-11-09 | ~ spring 2028 | No date announced. |
| `google/gemini-nano-banana-3` | 2026-12-08 | ~ mid 2028 | No date announced; the newest Google model. |
| `sourceful/riverflow-v2.7-pro` | 2026-12-21 | ~ mid 2028 | As `riverflow-v2.5-fast`. |
| `black-forest-labs/flux.2-klein-4b` | 2026-01-15 | ~ 2028 | Its weights are open, so anyone can go on hosting it. |

Check for news before a long project: [Google](https://ai.google.dev/gemini-api/docs/deprecations) and its
[guaranteed dates](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/model-versions),
[OpenAI](https://platform.openai.com/docs/deprecations), [ByteDance](https://docs.byteplus.com/en/docs/ModelArk/1350667),
[Black Forest Labs](https://docs.bfl.ai/release-notes).

"Released" is when the maker first offered the model ("final" is the end of the preview). The dates are the makers' own
for Google and FLUX, OpenRouter's listing for Riverflow, press reports for OpenAI and third-party reports for Seedream,
where 5.0 Lite (13 or 24 February) and 5.0 Flash (on OpenRouter from 2026-10-01) are sure only to the month.

## Scores

**One image per model**, drawn on 2026-12-27 by `tests/test_drawing` (seed 1, 16:9, default tier): a
hedgehog on a log offers a toadstool to a fox, in the `monochrome_sketch` style, with four references.
Claude scored each image by eye with the criteria of `dejadrew/rules/quality.md`; the overall score is the
geometric mean of the four. Another seed can score differently: a few points mean nothing.

❌ marks a score under the default threshold (80, technical 70), which the quality gate would reject.

| Model | Style | Elements | Technical | Scene | Overall | What the image showed |
|---|---|---|---|---|---|---|
| `openai/gpt-5.4-image-2` | 94 | 94 | 97 | 97 | **95** | The best image: a new viewpoint of the same place, a clear gesture, no defect found. |
| `sourceful/riverflow-v2.7-pro` | 95 | 93 | 94 | 97 | **95** | Close second to GPT: soft pencil, the right place, the fox really leans down to the toadstool. |
| `google/gemini-nano-banana-2.1` | 95 | 94 | 92 | 96 | **94** | Everything asked for, in the right line. Only the end of the log fades out behind the fox. |
| `sourceful/riverflow-v2.5-pro` | 91 | 88 | 93 | 97 | **92** | Exactly the scene, clean anatomy. Slightly busier hatching; the moss looks like fern and the fox's tail has no white tip. |
| `google/gemini-3-pro-image` | 93 | 87 | 92 | 95 | **92** | The most delicate pencil work, airy as the style asks. Only a few trees are left of the forest. |
| `sourceful/riverflow-v2.6-pro` | 93 | 87 | 94 | 96 | **92** | Clean and well staged. The forest is reduced to a few trunks and the fox's legs are paler. |
| `bytedance-seed/seedream-5-0-flash` | 95 | 93 | 90 | 87 | **91** | Same pencil line as the references. The hedgehog holds the toadstool to its chest instead of holding it out; the fox's tail disappears behind a tree. |
| `bytedance-seed/seedream-5-5` | 86 | 93 | 90 | 96 | **91** | Very good staging and likeness, on light grey paper instead of white. The tail is hidden behind a tree. |
| `bytedance-seed/seedream-4.5` | 85 | 90 | 92 | 94 | **90** | Clear, well-staged scene. The moss is pale green in a style without colour, and the shading is a little smooth. |
| `google/gemini-nano-banana-3` | 92 | 92 | 92 | 86 | **90** | Strong likeness. The hedgehog offers the toadstool with one paw, the fox hardly lowers its head, and is shaded more smoothly than the trees. |
| `google/gemini-2.5-flash-image` | 92 | 86 | 78 | 87 | **86** | Good line and place. The fox is hardly larger than the hedgehog, hides its legs behind its tail and looks past the toadstool. |
| `bytedance-seed/seedream-5-0-pro` | 87 | 87 | 78 | 88 | **85** | Rich but darker and denser than the style. The toadstool's stem is bent away from its cap, a few mushrooms are malformed, and it is not really held out. |
| `bytedance-seed/seedream-5-0-lite` | 60 ❌ | 85 | 80 | 93 | **78** | Right scene, wrong hand: thick black contours and solid black fills, more ink than pencil. Oversized toadstool. |
| `black-forest-labs/flux.2-max` | 62 ❌ | 76 ❌ | 74 | 88 | **74** | Looks like a scan of old paper: grey grain, specks, smudges. The toadstool touches the hedgehog's nose and the end of the log makes no sense. |
| `google/gemini-3.1-flash-image` | 94 | 58 ❌ | 60 ❌ | 88 | **73** | Excellent animals in the wrong place: the key art's trees and mushrooms, with the roots of its stump left under the log. |
| `black-forest-labs/flux.2-flex` | 64 ❌ | 56 ❌ | 82 | 86 | **71** | Hard, dark digital lines with a blurred halo, and no forest at all. |
| `black-forest-labs/flux.2-pro` | 88 | 58 ❌ | 55 ❌ | 85 | **70** | No trees. One front leg of the fox runs into the end of the log and the other is missing; the fox scowls. |
| `google/gemini-3.1-flash-lite-image` | 86 | 56 ❌ | 55 ❌ | 86 | **69** | Good animals, but the key art's tree stump stands in front of the log, its mushrooms are left as caps without stems, and the forest is gone. |
| `black-forest-labs/flux.2-klein-4b` | 90 | 5 ❌ | 85 | 3 ❌ | **18** | Copied the key art: rabbit, badger, squirrel and owl, no fox, no log. |
| `sourceful/riverflow-v2.5-fast` | 70 ❌ | 10 ❌ | 8 ❌ | 4 ❌ | **12** | Four small separate pictures instead of the scene, with fused and deformed animals. |

What went wrong most often:

* **The key art leaked into the scene**: `flux.2-klein-4b`, `gemini-3.1-flash-image`, `gemini-3.1-flash-lite-image`.
* **The forest was dropped**: `flux.2-pro`, `flux.2-flex`, `gemini-3.1-flash-lite-image`.
* **The line changed**: `seedream-5-0-lite` (ink), `flux.2-flex` (digital), `flux.2-max` (old paper).
* Not counted as a fault: both Nano Banana 2.1 and 3, Gemini 2.5, Seedream 5.0 Flash and 5.5, and Riverflow 2.7
  kept the background reference's own viewpoint almost line for line. For a new angle, GPT, Gemini 3 Pro and
  Riverflow 2.5 and 2.6 were freer.

## Prices and reference limits

"Extra for 4 references" is what the `tests/test_drawing` request (four references and a long
prompt) added to the price of the image. "Max refs" is the limit OpenRouter lists. A request over it,
or over `max_reference_images` (8 by default), is refused before anything is sent.

The total size of the references matters too, and it is not published. On 2026-12-27
`seedream-5-0-flash` drew from 5.8 MB of files and refused 6.6 MB (with "Unsupported image URL scheme"),
while `gemini-nano-banana-2.1` drew from 19.7 MB. When a large request is refused, DejaDrew sends it again with compact copies.

| Model | Max refs | Extra for 4 references | Full charge, 16:9, default tier |
|---|---|---|---|
| `bytedance-seed/seedream-5-0-flash` | 14 | none | $0.018 |
| `black-forest-labs/flux.2-klein-4b` | 4 | $0.004 to $0.006 | $0.021 |
| `bytedance-seed/seedream-5-0-lite` | 14 | none | $0.035 |
| `google/gemini-3.1-flash-lite-image` | 14 | $0.001 | $0.035 |
| `google/gemini-2.5-flash-image` | 3 (4 worked) | under $0.001 | $0.039 |
| `bytedance-seed/seedream-4.5` | 14 | none | $0.040 |
| `google/gemini-nano-banana-2.1` | 14 | $0.011 | $0.045 |
| `google/gemini-nano-banana-3` | 14 | $0.012 | $0.045 |
| `bytedance-seed/seedream-5-5` | 10 | $0.032 | $0.066 |
| `google/gemini-3.1-flash-image` | 14 | $0.001 | $0.068 |
| `sourceful/riverflow-v2.5-fast` | 4 | $0.05 to $0.09 | $0.07 to $0.105 |
| `bytedance-seed/seedream-5-0-pro` | 14 | $0.009 | $0.098 |
| `black-forest-labs/flux.2-pro` | 8 | $0.059 | $0.104 |
| `sourceful/riverflow-v2.5-pro` | 10 | $0.057 | $0.105 |
| `google/gemini-3-pro-image` | 14 | $0.005 to $0.008 | $0.143 |
| `openai/gpt-5.4-image-2` | 16 | $0.02 to $0.05 | $0.14 to $0.18 |
| `sourceful/riverflow-v2.6-pro` | 10 | $0.09 or $0.24 | $0.16 or $0.30 |
| `sourceful/riverflow-v2.7-pro` | 10 | $0.09 or $0.24 | $0.16 or $0.31 |
| `black-forest-labs/flux.2-max` | 8 | $0.119 | $0.248 |
| `black-forest-labs/flux.2-flex` | 8 | $0.198 | $0.297 |

## Sizes and prices per model

* **The price is for the image alone.** Reference images cost extra: see the table above, where the
  last column is the full charge for a real request.
* **`width` and `height` in `config.json` must be one of the sizes listed for the model.** DejaDrew
  never resizes or crops an image, so any other size is an error, before anything is charged.
* The rows are aspect ratios and the columns size tiers (`image_config.image_size`). DejaDrew asks
  for the ratio and tier that give your size. "Default" is what the model draws when no tier is asked for.
* With `bg_removal`, an image can have at most 16.8 megapixels: the removal model takes no more.
* Sizes and prices are measured, except: Google's come from its
  [size tables](https://ai.google.dev/gemini-api/docs/image-generation) and prices, checked on 30 draws;
  portrait sizes are the landscape ones turned, checked on one model per provider; and most 2K and 4K
  sizes of Riverflow 2.6 and 2.7 are the 1K ones times 2 and 4, checked on several.

## Google

The price depends on the tier, not on the ratio.

### `google/gemini-nano-banana-3`

| Ratio | **1K, $0.034** (default) | 2K, $0.050 | 4K, $0.113 | 8K, $0.340 |
|---|---|---|---|---|
| 1:1 | 1024x1024 | 2048x2048 | 4096x4096 | 8192x8192 |
| 5:4 | 1120x895 | 2272x1817 | 4544x3634 | 9088x7268 |
| 4:5 | 895x1120 | 1817x2272 | 3634x4544 | 7268x9088 |
| 4:3 | 1152x864 | 2336x1752 | 4672x3504 | 9344x7008 |
| 3:4 | 864x1152 | 1752x2336 | 3504x4672 | 7008x9344 |
| 3:2 | 1248x832 | 2496x1664 | 4992x3328 | 9984x6656 |
| 2:3 | 832x1248 | 1664x2496 | 3328x4992 | 6656x9984 |
| 16:9 | 1344x756 | 2720x1530 | 5440x3060 | 10880x6120 |
| 9:16 | 756x1344 | 1530x2720 | 3060x5440 | 6120x10880 |
| 21:9 | 1493x640 | 3061x1312 | 6122x2624 | 12244x5248 |

### `google/gemini-nano-banana-2.1`, `gemini-3.1-flash-image` and `gemini-3.1-flash-lite-image`

The same sizes, at these prices:

| Model | **1K** (default) | 2K | 4K |
|---|---|---|---|
| `google/gemini-nano-banana-2.1` | **$0.034** | $0.050 | $0.113 |
| `google/gemini-3.1-flash-image` | **$0.067** | $0.101 | $0.151 |
| `google/gemini-3.1-flash-lite-image` | **$0.034** | no | no |

| Ratio | **1K** (default) | 2K | 4K |
|---|---|---|---|
| 1:1 | 1024x1024 | 2048x2048 | 4096x4096 |
| 5:4 | 1152x928 | 2304x1856 | 4608x3712 |
| 4:5 | 928x1152 | 1856x2304 | 3712x4608 |
| 4:3 | 1200x896 | 2400x1792 | 4800x3584 |
| 3:4 | 896x1200 | 1792x2400 | 3584x4800 |
| 3:2 | 1264x848 | 2528x1696 | 5056x3392 |
| 2:3 | 848x1264 | 1696x2528 | 3392x5056 |
| 16:9 | 1376x768 | 2752x1536 | 5504x3072 |
| 9:16 | 768x1376 | 1536x2752 | 3072x5504 |
| 21:9 | 1584x672 | 3168x1344 | 6336x2688 |

`gemini-3.1-flash-image` also lists a 512 tier, which the chat endpoint refuses.

### `google/gemini-3-pro-image`

| Ratio | **1K, $0.134** (default) | 2K, $0.134 |
|---|---|---|
| 1:1 | 1024x1024 | 2048x2048 |
| 5:4 | 1152x928 | 2304x1856 |
| 4:5 | 928x1152 | 1856x2304 |
| 4:3 | 1200x896 | 2400x1792 |
| 3:4 | 896x1200 | 1792x2400 |
| 3:2 | 1264x848 | 2528x1696 |
| 2:3 | 848x1264 | 1696x2528 |
| 16:9 | 1376x768 | 2752x1536 |
| 9:16 | 768x1376 | 1536x2752 |
| 21:9 | 1584x672 | 3168x1344 |

It also lists 4K, which the chat endpoint refuses.

### `google/gemini-2.5-flash-image`

> [!CAUTION]
> **🛑 Stops working on 2027-03-15.**

One tier.

| Ratio | **$0.039** |
|---|---|
| 1:1 | 1024x1024 |
| 5:4 | 1152x896 |
| 4:5 | 896x1152 |
| 4:3 | 1184x864 |
| 3:4 | 864x1184 |
| 3:2 | 1248x832 |
| 2:3 | 832x1248 |
| 16:9 | 1344x768 |
| 9:16 | 768x1344 |
| 21:9 | 1536x672 |

## OpenAI: `openai/gpt-5.4-image-2`

> [!CAUTION]
> **🛑 OpenAI shuts down the model behind it, `gpt-image-2`, on 2027-02-10.**

The price depends on the tier and the ratio. `config.json` must have a `quality`, but it made no
difference to the price: a square image cost $0.222 at both low and medium.

| Ratio | **1K** (default) | 2K |
|---|---|---|
| 1:1 | 1024x1024, $0.222 | 2048x2048, $0.467 |
| 5:4 | 1120x896, $0.178 | 2240x1792, $0.371 |
| 4:5 | 896x1120, $0.178 | 1792x2240, $0.371 |
| 4:3 | 1152x864, $0.167 | 2304x1728, $0.348 |
| 3:4 | 864x1152, $0.167 | 1728x2304, $0.348 |
| 3:2 | 1248x832, $0.152 | 2496x1664, $0.323 |
| 2:3 | 832x1248, $0.152 | 1664x2496, $0.323 |
| 16:9 | 1280x720, $0.125 | 2560x1440, $0.257 |
| 9:16 | 720x1280, $0.125 | 1440x2560, $0.257 |
| 21:9 | 1568x672, $0.103 | 3024x1296, $0.214 |

## ByteDance Seedream

The price is the same for every ratio, and for 2K and 4K where there is a 4K.

| Model | Price | Tiers |
|---|---|---|
| `bytedance-seed/seedream-5-0-flash` | $0.018 | 2K |
| `bytedance-seed/seedream-5-0-lite` | $0.035 | 2K, 4K |
| `bytedance-seed/seedream-5-5` | $0.035 | 2K |
| `bytedance-seed/seedream-4.5` | $0.040 | 2K, 4K |
| `bytedance-seed/seedream-5-0-pro` | $0.089 | 2K |

| Ratio | **2K** (default) | 4K (5-0-lite and 4.5 only) |
|---|---|---|
| 1:1 | 2048x2048 | 4096x4096 |
| 5:4 | 2250x1800 | 4096x3277 |
| 4:5 | 1800x2250 | 3277x4096 |
| 4:3 | 2304x1728 | 4096x3072 |
| 3:4 | 1728x2304 | 3072x4096 |
| 3:2 | 2496x1664 | 4096x2730 |
| 2:3 | 1664x2496 | 2730x4096 |
| 16:9 | 2560x1440 | 4096x2304 |
| 9:16 | 1440x2560 | 2304x4096 |
| 21:9 | 3024x1296 | 4096x1756 |

In the test scene 5.5 drew on light grey paper, and 4.5 coloured the moss green (an earlier draw of 4.5
dropped most of the background).

## Black Forest Labs FLUX.2

One tier: `image_size` is ignored. The price depends on the ratio.

| Ratio | klein-4b, pro and flex size | klein-4b | pro | flex | max size | max |
|---|---|---|---|---|---|---|
| 1:1 | 1920x1920 | $0.017 | $0.074 | $0.198 | 2048x2048 | $0.158 |
| 5:4 | 1920x1536 | $0.016 | $0.059 | $0.148 | 2048x1632 | $0.158 |
| 4:5 | 1536x1920 | $0.016 | $0.059 | $0.148 | 1632x2048 | $0.158 |
| 4:3 | 1920x1440 | $0.016 | $0.059 | $0.148 | 2048x1536 | $0.158 |
| 3:4 | 1440x1920 | $0.016 | $0.059 | $0.148 | 1536x2048 | $0.158 |
| 3:2 | 1920x1280 | $0.016 | $0.059 | $0.148 | 2048x1360 | $0.129 |
| 2:3 | 1280x1920 | $0.016 | $0.059 | $0.148 | 1360x2048 | $0.129 |
| 16:9 | 1920x1072 | $0.015 | $0.045 | $0.099 | 2048x1136 | $0.129 |
| 9:16 | 1072x1920 | $0.015 | $0.045 | $0.099 | 1136x2048 | $0.129 |
| 21:9 | 1920x816 | $0.015 | $0.045 | $0.099 | 2048x880 | $0.099 |

* `black-forest-labs/flux.2-klein-4b` answers, but mixed up which reference is which and copied the
  key art instead of drawing the scene.
* `black-forest-labs/flux.2-max` drew on grainy, stained paper; an earlier draw dropped the background and added a
  signature.

## Sourceful Riverflow

These models plan before they draw, so the price of the same request varies a little.

### `sourceful/riverflow-v2.5-fast`

| Ratio | **1K** (default) | 2K |
|---|---|---|
| 1:1 | 1024x1024, $0.030 | 2048x2048, $0.032 |
| 5:4 | 960x768, $0.023 | 1920x1536, $0.023 |
| 4:5 | 768x960, $0.023 | 1536x1920, $0.023 |
| 4:3 | 1024x768, $0.023 | 2048x1536, $0.024 |
| 3:4 | 768x1024, $0.024 | 1536x2048, $0.024 |
| 3:2 | 1152x768, $0.025 | 2304x1536, $0.027 |
| 2:3 | 768x1152, $0.026 | 1536x2304, $0.027 |
| 16:9 | 1024x576, $0.019 | 2048x1152, $0.021 |
| 9:16 | 576x1024, $0.019 | 1152x2048, $0.021 |
| 21:9 | 1344x576, $0.023 | 2688x1152, $0.026 |

It drew four separate small pictures instead of the test scene; an earlier draw dropped the background.

### `sourceful/riverflow-v2.5-pro`

| Ratio | **1K** (default) | 2K | 4K |
|---|---|---|---|
| 1:1 | 1024x1024, $0.085 | 2048x2048, $0.170 | 2880x2880, $0.277 |
| 5:4 | 1120x896, $0.067 | 2240x1792, $0.131 | 3200x2560, $0.218 |
| 4:5 | 896x1120, $0.067 | 1792x2240, $0.131 | 2560x3200, $0.218 |
| 4:3 | 1152x864, $0.064 | 2304x1728, $0.124 | 3264x2448, $0.203 |
| 3:4 | 864x1152, $0.064 | 1728x2304, $0.124 | 2448x3264, $0.203 |
| 3:2 | 1248x832, $0.057 | 2496x1664, $0.113 | 3504x2336, $0.184 |
| 2:3 | 832x1248, $0.058 | 1664x2496, $0.113 | 2336x3504, $0.184 |
| 16:9 | 1280x720, $0.048 | 2560x1440, $0.089 | 3840x2160, $0.157 |
| 9:16 | 720x1280, $0.048 | 1440x2560, $0.089 | 2160x3840, $0.157 |
| 21:9 | 1456x624, $0.038 | 3024x1296, $0.073 | 3808x1632, $0.099 |

### `sourceful/riverflow-v2.6-pro` and `sourceful/riverflow-v2.7-pro`

$0.06 to $0.07 for the image alone, whatever the tier and ratio. With four references a draw cost
either about $0.16 or about $0.31, at any tier: plan for the higher. They are slow, up to about 140
seconds an image.

| Ratio | **1K** (default) | 2K | 4K |
|---|---|---|---|
| 1:1 | 1024x1024 | 2048x2048 | 4096x4096 |
| 5:4 | 1120x896 | 2240x1792 | 4480x3584 |
| 4:5 | 896x1120 | 1792x2240 | 3584x4480 |
| 4:3 | 1152x864 | 2304x1728 | 4608x3456 |
| 3:4 | 864x1152 | 1728x2304 | 3456x4608 |
| 3:2 | 1248x832 | 2496x1664 | 4992x3328 |
| 2:3 | 832x1248 | 1664x2496 | 3328x4992 |
| 16:9 | 1280x720 | 2560x1440 | 5120x2880 |
| 9:16 | 720x1280 | 1440x2560 | 2880x5120 |
| 21:9 | 1512x648 | 3024x1296 | 6048x2592 |

## Models that do not work

* **Not served on chat completions** (404, nothing charged): `openai/gpt-image-2`, `gpt-image-2.5-*`
  and `gpt-image-2.6-*`; `black-forest-labs/flux-3-image`, `flux-3-image-klein` and
  `flux-3-1-image`; `qwen/qwen-image-*`; `meta/muse-image*`; `minimax/minimax-h3-image*`;
  `krea/*`; `tencent/hy-image-v3.5-preview`. OpenRouter serves them only on `/api/v1/images`,
  which takes one prompt and a separate list of images, so a description cannot sit next to its image.
* **One reference image per request**: `microsoft/mai-image-*` and `recraft/*`.
* **Three reference images at most**: `x-ai/grok-imagine-image-2.0`.
* **Not tested**: `sourceful/riverflow-v2-pro` and `riverflow-v2-fast` (listed at $0.20 per
  reference image), and the `:batch` variants.
