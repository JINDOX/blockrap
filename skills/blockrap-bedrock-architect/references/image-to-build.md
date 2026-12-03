# From a reference image to a Minecraft build

First decide WHAT KIND of image it is - the method is completely different.

| Image is... | Method | Tool |
|---|---|---|
| logo, flag, sprite, portrait, mural, QR-like art, map | **mosaic** (one block per pixel) | `pixel_art()` / `img2build.py pixel` |
| heightmap, photo of terrain, logo as 3D relief, topo map | **relief** (brightness -> height) | `relief()` / `img2build.py relief` |
| building, scene, vehicle, creature, concept art, screenshot of a build | **reconstruction** (model it with shapes) | blueprint + `mcb` code (the usual case) |

## A. Mosaic (pixel art)

1. `python scripts/img2build.py analyze image.png` -> dominant colours + nearest blocks per palette group.
2. Choose width: sprite 16-48, logo/flag 48-96, portrait/painting 96-160 (every pixel = 1 block; 128x128 = 16,384 blocks).
   Height follows the aspect ratio unless forced.
3. Palette: `concrete` (clean, flat, best for logos/flags), `wool` (softer), `terracotta` (earthy), `colorful` (all three,
   most accurate), `natural` / `all` for photos. Matching is done in CIE-Lab, so results are perceptually close.
4. Dither (`--no-dither` to disable): ON for photos/gradients, OFF for logos/flat colours/text.
5. Transparent PNG pixels stay **void** (the world is untouched) - cut out the background first for clean shapes.
6. `plane wall`: stands upright, readable when you look at it from the **south** (x = left to right). `plane floor`: lies flat,
   image top = north. `--depth N` extrudes it.
7. Preview (`*_preview.png`) -> `view` it; check text readability; if colours look off try another palette group.

## B. Relief

`relief(path, width, max_height, palette)`: luminance -> column height, colour -> top block, columns filled with the same
block (or pass `fill_below="stone"`). Use `invert=True` for "dark = high". Good for logos in 3D, stylised terrain and maps.

## C. Reconstruction (the professional path for buildings/scenes)

An image gives you ONE view. Your job is to infer the rest like an architect and then build it with proper craft.

1. **Look carefully** (`view` the image). Write a list: main masses, repeated elements (windows, towers, arches), focal point,
   foreground/background, time of day, mood, materials, colours, number of floors, roof types, ornament.
2. **Measure by proportion.** Pick a reference unit (e.g. tower width = 1 U) and estimate heights/widths in U. Convert to blocks:
   decide the build width in blocks for the main subject (see design-playbook.md scale table), then `blocks = U * scale`.
3. **Palette**: `analyze_image` for dominant colours, then map by *material* (stone/wood/roof/accent) and colour using
   blocks-bedrock.md palettes (`Mix` for texture). Do not copy noise.
4. **Plan view**: sketch the footprint in ASCII (rows = z north->south, columns = x west->east) and a list of heights per mass.
   Infer hidden sides from architectural logic (symmetry, courtyard, buttresses). State your assumptions.
5. **Build order**: terrain -> large masses -> secondary masses -> roofs -> openings -> details -> landscaping -> lighting.
   Use recipes (`tower`, `wall_segment`, `house`, `dome_hall`...) and primitives; parametrise everything (W, H, seed).
6. **Compare**: `render_compare(b, "reference.png", "compare.png", rot=0)` puts the reference next to your isometric render.
   `view` it, list 3 biggest differences (proportion, silhouette, colour, missing feature), fix, repeat at least twice.
   Try `rot=1..3` to match the photo's camera side.
7. **Deliver** with the usual verification (validator + sheet). Tell the user what was inferred vs visible, and offer variants.

### Scale cheat-sheet for image-driven builds
* Single building/statue: longest side 40-80 blocks. Castle/fortress from a wide shot: 100-160. City panorama: 200-300 (tile).
* Big source image with fine detail -> increase scale rather than simplifying away the details you can see.
* Terrain in the picture: generate it with `mountain_heightmap` peaks placed where the picture shows mountains, then build on top.

### Reading screenshots of existing Minecraft builds
Blocks are cubes with known sizes: count blocks along edges to get exact dimensions, identify block types by texture/colour,
then rebuild with the same dimensions. Mention anything you could not identify.

### Multiple images
Treat them as front/side/top/detail views: derive dimensions from the orthographic-looking ones, details from the close-ups.

## D. Sanity checks before delivering an image-driven build

* Does the silhouette match at the same camera angle? Are the main proportions within ~10%?
* Is the dominant colour balance right (e.g. 60% grey stone, 25% brown roof, 10% green)?
* Is the focal feature at the right place and size? Is the mood (lighting, vegetation, weathering) right?

## E. When the image cannot be attached (some apps block images while a skill is active)

Never refuse or stall. In this order:

1. **Look for the file/image first**: it may already be in the conversation, or on disk in the folder where the user attached it.
2. **Two-message trick**: ask the user to send the picture in a *separate normal message* (no skill selected) and then write
   "ابني هذا" / "build this" - the image stays in the conversation and the skill still triggers from your reply.
3. **Text brief**: if the image still can't reach you, ask the user to paste a brief. They can get one by sending the image to
   any normal chat with this prompt (give it to them verbatim, they just paste it next to the image):

> حلّل هذه الصورة كمهندس بناء في ماينكرافت (Bedrock) وأعطني "ملخص بناء" بهذه الحقول فقط:
> 1) الموضوع والطراز 2) النِّسَب (العرض:العمق:الارتفاع) 3) الكتل الرئيسية (الاسم، الشكل، الحجم النسبي، المكان، ترتيب الارتفاع)
> 4) الأسقف (النوع واللون) 5) المواد والألوان لكل جزء 6) العناصر المتكررة (نوافذ/أقواس/أبراج) مع العدد 7) التناظر وزاوية التصوير
> 8) المحيط (تضاريس/ماء/أشجار/طرق/جو) 9) تفاصيل خاصة (أعلام/فوانيس/تماثيل/خراب/توهّج) 10) الحجم المطلوب (صغير/متوسط/كبير/ضخم)

   The same prompt in English, for users who write English:

> Analyse this picture as a Minecraft (Bedrock) architect and give me a build brief with these fields only:
> 1) subject and style 2) proportions (width:depth:height) 3) main masses (name, shape, relative size, position, height rank)
> 4) roofs (type and colour) 5) materials and colours for each part 6) repeated elements (windows, arches, towers) with counts
> 7) symmetry and camera angle 8) surroundings (terrain, water, trees, roads, mood) 9) special details (flags, lanterns, statues,
> ruins, glow) 10) wanted size (small, medium, large, huge)

4. **Build from the brief exactly like a reconstruction** (section C steps 2-7): convert proportions to blocks, choose the palette from
   the colours named, write the blueprint, build, verify. Without a reference picture, skip `render_compare` and instead
   check the render against each line of the brief. State your assumptions for anything the brief leaves open.
5. A one-line description or a famous landmark name is enough to start: use what you know, choose sensible proportions, say so, and
   offer to adjust once the user sees the result.

Brief fields (for your own reference): subject+style - proportions W:D:H - main masses (shape, relative size, position, height rank) -
roofs - materials/colours per part - repeated elements with counts - symmetry+viewpoint - surroundings - special details - size wish.
