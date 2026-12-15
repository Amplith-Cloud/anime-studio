# AniMe Studio

A local editor and animation library for the **AniMe Vision** LED lid on the ASUS ROG Strix SCAR 18 (G835). Draw frames, make scrolling text and effects, or import a video or GIF, then save GIFs that Armoury Crate can play on the lid.

![Animated lid preview: "Amplithian Foundry" scrolls along the slash, chased by a chomper](docs/demo-foundry.gif)

It runs on your own PC. A small Python server listens on `127.0.0.1:8735` only, and the editor opens in your browser. Nothing is uploaded anywhere.

> This is an independent project, not made or endorsed by ASUS. ASUS, ROG, Strix, AniMe Vision and Armoury Crate are trademarks of ASUSTeK Computer Inc.

## Requirements

- Windows 10 or 11 with Armoury Crate (to put animations on the lid)
- Python 3.9 or later
- Pillow: `pip install pillow`

The editor itself works in any modern browser. Without Armoury Crate you can still draw and export GIFs, and the **Import** tab just won't list ASUS's built-in animations.

## Start it

Double-click **`Start AniMe Studio.cmd`**, or run:

```
python animestudio.py
```

Your browser opens at http://127.0.0.1:8735. Close the console window (or press Ctrl+C) to stop it. Add `--no-browser` to start the server without opening a tab.

Saved animations go in a `library` folder next to the script.

## The editor

![The AniMe Studio editor](docs/editor.png)

| Area | What it does |
|---|---|
| **Top bar** | Name the animation, **Save to library** (Ctrl+S), **New**, Undo (Ctrl+Z), Redo (Ctrl+Y). |
| **Left: Draw** | Pen (B), Eraser (E), Line (L), Box (R), Fill (G). Pick brightness with the slider or swatches. Alt-click an LED to pick up its brightness. |
| **Left: Nudge frame** | Shift the frame along or across the slash, invert it or clear it. Tick **Apply to all frames** to change every frame at once. |
| **Centre** | The big view is where you draw. The small one below always shows the other view. **Ghost previous frame** shows the last frame faintly, for lining up motion. |
| **Right: Library** | Your saved animations. Click to open, or remove (it goes to `library/.trash`, not deleted). |
| **Right: Create** | Text (scrolling or still, in a choice of fonts, including ROG fonts if Armoury Crate installed them) and effects: diagonal wave, light sweep, breathing, sparkle, rain. **Replace animation** or **Add to end**. |
| **Right: Import** | Drop in a video, GIF or picture and fit it to the lid. Also lists the ASUS animations already on this PC, including ones made for other ROG devices. |
| **Right: Send to lid** | The short how-to below. |
| **Bottom: Timeline** | Play/Pause (Space), frame rate, add (N), duplicate (D), reorder and delete frames. |

## How the lid is laid out

![Lid view and slash view of the same frame](docs/lid-and-slash-view.png)

The lid has **810 white LEDs** in a diagonal band. The editor shows them two ways:

- **Lid view** puts each LED where it physically sits. Use it to see what the lid will really look like.
- **Slash view** straightens the band into 15 lines, each running along the slash. The top line has 68 LEDs and each line below is one LED shorter at both ends. Use it for text and anything that should follow the slash.

Both views edit the same frame, so you can switch at any time.

## Importing video and pictures

1. Open the **Import** tab and drop a file on the box (or click it to choose one).
2. For video, set the **Start**, **Length** and **Frames/sec**, then **Re-read clip**.
3. Choose a **Placement**:
   - **Upright on the lid**: the picture stays level, as you'd see it on the closed lid.
   - **Along the slash**: the picture is laid along the diagonal band.
   - **Strix GIF, as is** / **Strix editor GIF, as is**: for GIFs already made for this lid, copied LED for LED.
4. Adjust **Zoom**, **Move**, **Brightness**, **Hard cutoff** (anything darker than the cutoff turns off) and **Invert** until it looks right.
5. **Use as new animation** or **Add to end**.

An animation holds up to 600 frames; anything past that is cut off.

## Putting an animation on the lid

1. Click **Save to library**. Each save writes the GIFs into the animation's folder (**Library → Open library folder**).
2. In Armoury Crate, open **AniMe Vision**, choose **Animation**, and add a GIF from your PC.
3. Pick **`Name_STRIX.gif`**.

## What gets saved

![The two GIF layouts](docs/gif-layouts.png)

Each animation gets its own folder in `library/`:

| File | What it is |
|---|---|
| `Name_STRIX.gif` | 680×340, one 10×10 block per LED. The same layout ASUS's online pixel editor downloads for this lid. **Use this one.** |
| `Name_NB.gif` | 68×49, the layout of the animations that came with the laptop (the slash unrolled into rows). Try it if the first one shows up in the wrong place. |
| `project.json` | Every frame, so you can reopen and keep editing. |
| `preview.gif` | The thumbnail shown in the library. |

## Privacy

- The server only accepts connections from this PC (`127.0.0.1` / `localhost`) and refuses requests from other web pages.
- It reads Armoury Crate's own folders only to list ASUS animations in the Import tab. It never changes them.
- `library/` is in `.gitignore`, so your animations stay out of the repo.

## License

[MIT](LICENSE)
