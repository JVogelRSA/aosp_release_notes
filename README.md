# SolOS release notes

Customer-facing release notes that Software Updater shows when someone taps **Release Notes**.
The app reads them straight from this public repo, so anything merged to `main` is visible on
devices within a few minutes. GitHub's raw CDN caches files for about 5 minutes.

## Where the app looks

```
https://raw.githubusercontent.com/makedaylight/aosp_release_notes/main/v1/<device>/<channel>.json
```

- `<device>` is the device's `ro.product.device` (for example `jagar`).
- `<channel>` is `alpha` when the running build is an alpha or internal tag (`1.0.18-alpha.…`,
  `1.0.18-internal.…`) or on the beta line (`1.0.19-beta.…` and later, from Daylight Updates
  1.6.4), otherwise `stable`. There is no `internal.json` or `beta.json`. The older betas
  (`1.0.10-beta.…`) were customer builds and read `stable`.

If the file is missing or broken, the app shows "Couldn't load release notes" and a retry button.
It keeps the last good copy, so devices that loaded the notes once can still see them offline.

## File format (v1)

`schema/release-notes.v1.schema.json` is the full schema. In short:

```json
{
  "schemaVersion": 1,
  "product": "SolOS",
  "device": "jagar",
  "channel": "alpha",
  "updatedAt": "2026-10-19",
  "releases": [
    {
      "version": "1.0.18-alpha.10.12",
      "date": "2026-10-15",
      "sections": [
        { "type": "new", "title": "What's New", "items": ["…"] },
        { "type": "improvements", "title": "Improvements", "items": ["…"] },
        { "type": "fixes", "title": "Bug Fixes", "items": ["…"] }
      ]
    }
  ]
}
```

- **`releases`** go newest first. The app marks the release whose version matches the
  installed build as **Installed**, and leads with the release of the update that is waiting,
  else the installed build's, else the newest. It matches the exact version, so an internal
  build needs its own release (`1.0.18-internal.10.46`), placed right under the alpha or beta
  release with the same number (`1.0.19-internal.10.47` under `1.0.19-beta.10.47`); otherwise
  an internal tablet leads with some other release.
- **`version`** is the build's `ro.mediatek.version.release` without the trailing firmware
  build number: `1.0.18-alpha.10.12`, not `1.0.18-alpha.10.12-1407`.
- **Section types:** `important`, `new`, `improvements` and `fixes` are shown in that order.
  Any other type is shown after them, under its own `title`, so you can add one without an app
  update. Leave out sections that would be empty.
- **`title`** on a release is optional. When set, it's shown under the version. On a release
  with `features` (below) it becomes the heading of the Release notes window, with the version
  and date as the small line under it: give one there, 40 characters or fewer ("What's new in
  10.35").
- **`media`** on a section is optional: pictures shown in that section, read by Software
  Updater from 10.35 (older apps ignore it). An animated WebP plays and a tap pauses it; a GIF,
  PNG or JPEG works too. Put the files under `media/<release>/` in this repo and give the path,
  or give an https URL. Keep each under 8 MB, and use a new file name for a changed picture
  (devices cache by URL). An animation is 1024 px or smaller each way (the app plays it at its
  own size; a larger one is shrunk and smears when it moves).

  ```json
  { "type": "new", "title": "What's New",
    "items": ["Note Overlay: pull the corner down to write a note", "…"],
    "media": [{ "url": "media/10.35/note-overlay.webp", "type": "webp",
                "alt": "Pulling the corner down", "after_item": 0, "width": 800, "height": 600 }] }
  ```

  `after_item` is the 0-based item the picture follows (leave it out to put it last). `width`
  and `height` (both or neither) keep its space free while it loads. At most 4 per section.
  Media goes beside `items`, never inside it: older apps read items as plain strings and would
  drop the words of an item written as an object.
- **`features`** on a release is optional: the top 1 to 6 things in that build, shown as
  **cards** at the top of the Release notes window. A card is a square looping picture, a short
  name and one sentence; a tap opens it large. Software Updater shows them from the build that
  carries the cards; older apps ignore the field and show the plain list.

  ```json
  "features": [
    { "title": "Quick menu",
      "text": "Pull down near the top-right corner to open it.",
      "more": "Find it in Customization.",
      "covers": "Pull down near the top-right corner of the screen to open the quick menu.",
      "media": { "url": "media/10.35/quick-menu-3fa9c1d2.webp", "type": "webp",
                 "alt": "A finger pulls down from the top-right corner and the quick menu opens",
                 "width": 800, "height": 800 } }
  ]
  ```

  - `title`: the card's name, 2 or 3 words, 24 characters or fewer.
  - `text`: one sentence, 60 characters or fewer.
  - `more` (optional): one more line, shown only when the card is opened. 160 characters or fewer.
  - `covers`: the **exact text** of the one line in `sections` that this card stands for.
    `sections` stay complete, so older apps show that line; the cards window leaves it out of
    the list under the cards. The validator fails when `covers` matches no line or two cards
    cover the same line, so a reworded line is caught.
  - `media`: one picture (not a list), with `url`, `width` and `height`; `type` and `alt` as for
    section pictures. `"invert_in_dark": false` keeps a photo or screenshot as it is in dark
    mode; left out, the app flips black on white to white on black.
  - The cards go to the update that is waiting on the tablet, else the installed build, else
    the newest release. Other releases show as plain lists.
  - **Timing:** the app on the tablet before the update is the one that shows the notes before
    install. The first build that carries the cards therefore shows its own cards only after
    it is installed.

  **The picture** (rules for whoever makes one). It is a short loop of the feature being
  used: the real screen recorded from a tablet, or a line drawing. The validator reads the
  file's header and frame times only: square, the size the entry says and 1024 px or smaller,
  saved to loop forever, 1 MB or less (4 MB a release), 3 to 8 seconds, no frame under 50 ms,
  150 frames at most. It cannot see the picture. The tool that makes the loops checks what a
  script can of the rest (800 x 800, grey only, first frame = last frame) before a file comes
  here; everything else is checked by eye.
  - Animated WebP, **800 x 800**, saved to loop forever. 1 MB or less; 4 MB for all the cards
    of one release.
  - One idea per loop, **3 to 8 seconds** (4 to 6 is best). No frame shorter than 50 ms and
    150 frames at most. Make it at 15 frames a second (67 ms a frame), or 12 (83 ms) when most
    of the picture moves.
  - **Three loops in a release at most; two is safer.** Every loop on screen is decoded on one
    shared thread in the app, which plays slow rather than skipping frames. Keep the moving
    part to about 2 seconds. A held frame costs nothing: the encoder stores a hold as one long
    frame.
  - **Grey only, no colour:** the DC-1's screen is monochrome. A recording of the real screen
    keeps its greys; a drawing is black lines 10 px or thicker on white. Add no words on top
    of a recording; in a drawing, few words, 80 px or taller.
  - **Crop tight to the control: 400 to 480 of the tablet's screen pixels across the picture.**
    Never a whole screen shrunk down: a card draws the picture as small as 270 px wide, and
    a wider crop cannot be read there. The view does not move during the loop.
  - **It starts and ends on the finished state.** Hold the finished state about 0.3 seconds,
    cut back to before, play the action, end on the finished state and hold it about a second.
    The first and the last frame are the same picture. The first frame shows before the loop
    plays and with animations off; the last is where a loop rests (after a minute; 20 seconds
    on Battery Saver). It has to say what the feature is by itself: keep the pen, the finger
    or its mark in it.
  - A round play mark sits in the bottom-right corner (about 140 x 140 px) of a picture that
    is not moving. Keep the control the card is about out of that corner.
  - **Dark mode:** the app flips the picture, black on white to white on black. Keep any
    empty background exact white, so it flips to exact black. Set `"invert_in_dark": false`
    only when a wallpaper or a photo is in the picture, or the picture is a shaded 3D render:
    those turn into a negative when flipped.
  - **Name the file after its content:** `media/<release>/<name>-<hash>.webp`, where the hash is
    the first 8 characters of the file's SHA-256 (`shasum -a 256 card.webp | cut -c1-8`). A
    tablet never fetches a file name it already has, so a changed picture under an old name
    is never seen.
  - **Nothing private on screen.** This repo is public, and every frame of a recording is
    published with it, for good: deleting the file later leaves it in the repo's history.
    Record on a tablet set up for it, with no real notifications, names, messages, calendar
    entries, Wi-Fi names or photos in view, and look at every frame before the pull request.
  - To encode from numbered PNG frames, with `img2webp` from the `webp` tools:
    `img2webp -loop 0 -mixed -d 67 -q 75 -m 4 frame-*.png -o card.webp`. `-mixed` picks
    lossless or lossy for each frame; `-d` is the time a frame stays up, in ms. Number the
    frames with leading zeros (`frame-000.png`), or frame 10 sorts before frame 2.
  - A release with nothing to show needs no `features`: it is the plain list.
- **Compatibility:** adding optional fields or new section types keeps `schemaVersion` 1. A
  change that old apps can't read goes in a new `v2/` folder; leave `v1/` in place for devices
  that haven't updated.

## Adding a release

`AGENTS.md` has the full process for turning raw notes (commit logs, tickets, an engineering
changelog) into published entries: what to keep, what to drop and how to word it. It's written
so an LLM can follow it: hand the raw notes to Claude Code or another agent in this repo and it
picks the guide up automatically. People can follow the same steps by hand.

1. Put raw notes under `drafts/` (ignored by git) or paste them into the chat.
2. Add the release to `v1/<device>/<channel>.json` as `AGENTS.md` describes.
3. Run `scripts/validate.py`. CI runs it on every pull request and on `main`. After a change
   to the validator itself, run `scripts/test_validate.py` too; CI runs that as well.
4. Open a pull request and get it reviewed, including the list of dropped items. Merging
   publishes it.

Builds pulled before or after release aren't listed. For example, 1.0.18-alpha.10.6 was
superseded by 1.0.18-alpha.10.7, and 1.0.18-alpha.8.1 by 1.0.18-alpha.8.2.

Builds never offered to testers aren't listed either, even when Daylight's own tablets ran
them; the next build the testers get covers their changes. 1.0.18-alpha.10.23 covers
everything since 10.17 (builds 10.18 to 10.22), 1.0.18-alpha.10.26 covers 10.24 and
10.25, and 1.0.18-alpha.10.32 covers 10.29 to 10.31 (10.31 was listed for a few hours on
16 Nov 2026 and then replaced by 10.32 before any tester got it).
