# Radar map images

The Map tab on the match-detail page overlays kill/grenade/etc. positions on
the official overhead radar PNG for each map. Vite serves this directory at
`GET /maps/<map>.png` in dev, and its contents end up in `dist/maps/` in
production builds.

We deliberately don't check the PNGs into git: they're large, Valve owns the
copyright, and they're trivially refetched on first deploy.

## Quick install

```bash
make maps
```

That runs `awpy get maps` inside the api container, then copies the nine
current Premier-rotation PNGs plus the calibration data into this directory:

```
de_ancient.png  de_anubis.png  de_dust2.png  de_inferno.png  de_mirage.png
de_nuke.png     de_overpass.png  de_train.png  de_vertigo.png
map-data.json   (pos_x/pos_y/scale per map — see transform section below)
```

awpy fetches the official Valve radar PNGs at 1024×1024 (the same scale CS2
itself uses) and the constants Valve ships in each `<map>_radar.txt`,
normalized into one JSON. Re-run `make maps` after a Valve map update to
refresh both.

When Valve rotates the active duty pool, update `PREMIER_MAPS` in the
top-level `Makefile`.

## Alternative sources

If `make maps` doesn't fit your setup, either of these works as a drop-in:

1. **Extract from your local CS2 install** with
   [`Source 2 Viewer`](https://github.com/ValveResourceFormat/ValveResourceFormat).
   Game data lives under
   `<Steam>/steamapps/common/Counter-Strike Global Offensive/game/csgo/pak01_dir.vpk`;
   extract `panorama/images/overheadmaps/<map>_radar.png` and rename to
   `<map>.png`.

2. **[SimpleRadar](https://readtldr.gg/simpleradar)** — a community-redrawn
   radar set, redistributed with permission. Drop-in at the same resolution
   and filename convention.

The frontend hides the `<img>` on 404, so a missing map degrades to a plain
background rather than crashing.

## World ↔ image coordinate transform

Radar PNGs aren't the same scale as in-game world coordinates. The match
detail payload returns event positions in world space; the Map tab maps them
to pixels using the per-map `pos_x`, `pos_y`, and `scale` constants from
`map-data.json`. The transform (matching `awpy.plot.utils.game_to_pixel`) is:

```
pixel_x = (world_x - pos_x) / scale
pixel_y = (pos_y - world_y) / scale     # Y is inverted
```

Result is in 1024px radar-native space; the SVG overlay rescales to its own
canvas. `rotate` and `zoom` fields exist in the JSON but awpy itself ignores
them for the overhead view, and so do we. If a map isn't in `map-data.json`
(workshop demos, etc.) the Map tab falls back to an auto-fit projection.
