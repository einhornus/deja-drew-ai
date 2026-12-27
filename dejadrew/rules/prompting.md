# Writing prompts

You write only the content: what the picture shows. The server adds a titled block right
before each reference image, the rules (no text in images, unless the style allows it), the type rules (character
sheet, empty background, draw elements as in their images), and the style paragraph. So a prompt never describes
the style, and a scene prompt never describes how an element looks.

Use `preview_request` to see the full request a prompt ends up in.

## Element prompts (`add_element`)

An image model will draw the element many times, in different scenes, and must keep it
the same. Write its generic appearance: the default look, not a moment from a story.

* A few plain sentences that are easy to draw. Cover the big facts a viewer notices at a
  glance, and leave out the rest. The goal is to make the drawing easier, not to specify
  every feature.
* For a character, keep what stays the same from picture to picture and reads from across
  the room: a broad age (a child, a young woman, an old man), the build when it shows
  (tall and thin, small and round), hair or coat colour and its simple shape, the few
  usual clothes and their colours, and a mark only when it identifies them (a red cloak,
  a long white beard, a wooden leg, the colour of a horse). When the source is silent,
  infer only those large facts from role, rank, era and country.
* Omit small details and anything that changes over time or from scene to scene: exact
  age, measurements, the shape of eyes, brows, nose, mouth or ears, skin texture, how the
  hair is parted, fabric, stitching, cut, condition, footwear, moles, rings, small tools,
  dirt, tears, wounds, an expression, whatever they happen to hold. A plain face needs no
  inventory.
* No pose, setting, action or artistic style.
* For a background, describe the place: what it is, its main features and layout, what it
  is made of, the time of day if it matters. It has no characters in it.
* Name a colour or a shape only when a second drawing would otherwise get that big fact
  wrong.

## Scene prompts (`add_scene`)

A detailed description of the scene itself, and nothing else:

* who is there, what each one is doing, where they are, the objects that matter, and how
  the moment is arranged in the frame. As long as the moment needs, and no longer;
* name the elements exactly as their reference titles name them: the slug with `_` and
  `-` read as spaces and a capital first letter (`fox_winter` is "Fox winter");
* name only the elements that are visible, and list exactly those in `elements`.
  Mentioned-only or offstage characters stay out; a picture of a place or an object may
  list none;
* do not describe how any element looks: its image is attached;
* no style clue of any kind: no artistic style, medium, palette, line, texture, rendering
  or "in the style of". The style is attached; a style word here fights it;
* keep the picture simple and clean: few things, a calm uncluttered background, one
  light. A clean picture matters more than a literal one. Drop what an image model draws
  badly (crowds, many hands, distant faces, machinery, reflections, writing, intricate
  patterns). This does not mean a short prompt: describe what remains in detail.

## Key art prompt (`set_key_art`)

The key art is a showcase of the project's elements: the one picture that shows its main
characters, and its main place when it has one, together in the style. Every scene takes
its look from it, so it must hold the elements that matter.

* Pick an iconic moment a viewer would recognise as this project's image: a key scene, a
  gathering, a departure. Put in as many main characters as it can honestly hold in one
  clear setting with one action, each large enough to read: two to four is usually right.
* Show each character whole or nearly whole and clearly seen, face visible, not cut by
  the frame or hidden behind another; the scenes will copy how they look here.
* Write it like a scene prompt (above): name the elements exactly as their reference titles do,
  list exactly the visible ones in `elements`, and do not describe how they look: their
  images are attached.
* Draw it after its elements are accepted.

## Boards

A board holds no order or story: you keep that context.

* Read the earlier scene prompts of the board (`prompt.md` files) before writing a new
  one. Do not describe a moment already drawn.
* Vary nearby scenes. When two scenes are close in the story and their texts are similar,
  a small change is not enough: change the viewpoint, the distance, the arrangement or
  what the picture emphasizes, so the pictures do not look like variants of one shot. The
  closer the scenes, the more they should differ.
* One scene per chapter or page for a book, comic or article.

## Props and variants

There are no prop or variant types. A prop that recurs and must look the same is a
`character` element. A one-off prop is described in the scene prompt or drawn in its
sketch. A variant (another outfit, an older version) is a separate element (`fox`,
`fox_winter`), or is handled by the scene prompt or sketch.

## Monochrome styles

When `get_style` shows `"monochrome": true` (the style's reference has no colour), element
and scene prompts must suit a monochromatic image: name no colours or hues, describe shape,
light and dark, and texture only.

## No text

Never ask for text in an image: no titles, captions, speech bubbles, signs or labels.
Image models draw text badly, and the request forbids it anyway. Add text afterwards.

The exception is an image whose `config.json` settings have `"no_text": false` (from the
style, or overridden for its board or itself): the request then does not
forbid text, and a prompt may ask for short text, quoted exactly as it should read.

## Background removal

When the `config.json` settings of an image have `"bg_removal": true`, its background is
made transparent after it is drawn. Only the main subject stays: lettering, scenery and
loose small things around it may be cleared too. Describe the subject only: no setting, ground,
sky or cast shadow, and keep the whole subject inside the frame.

## Refusals

Image models refuse prompts that look violent, gory or sexual, that put minors in danger,
or that name real people or trademarked characters. When a draw returns `blocked`, tell
the same moment by suggestion and mood instead: the moment before or after, a reaction
instead of the act, a shadow or an aftermath. Do not repeat what got it refused.
