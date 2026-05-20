# Radar map images

The Map tab on the match-detail page overlays kill/grenade/etc. positions on
the official overhead radar PNG for each map. This directory is the asset
root the backend serves at `GET /static/maps/<map>.png`.

## Required files

One PNG per map currently in the Premier rotation. As of 2026:

- `de_ancient.png`
- `de_anubis.png`
- `de_dust2.png`
- `de_inferno.png`
- `de_mirage.png`
- `de_nuke.png`
- `de_overpass.png`
- `de_train.png`
- `de_vertigo.png`

Each PNG should be the standard 1024×1024 overhead radar at native game scale.

## Where to source them

Valve ships the radar images inside the CS2 game files. Two reasonable paths:

1. **Extract from your local CS2 install** with the
   [`Source 2 Viewer`](https://github.com/ValveResourceFormat/ValveResourceFormat)
   tool. Game data lives under
   `<Steam>/steamapps/common/Counter-Strike Global Offensive/game/csgo/pak01_dir.vpk`;
   extract `panorama/images/overheadmaps/<map>_radar.png` and rename to
   `<map>.png`.

2. **Use a community mirror** such as
   [`SimpleRadar`](https://readtldr.gg/simpleradar) — these are redistributed
   with permission and ship as drop-in PNGs at the same resolution.

We deliberately do not check radar images into git: they're large, Valve owns
the copyright, and they're trivially fetched on first deploy. The backend
falls back to a 404 if a map's radar is missing; the frontend should show a
plain background in that case rather than crash.

## World ↔ image coordinate transform

Radar PNGs are not the same scale as in-game world coordinates. The match
detail payload returns event positions in world space; the frontend maps them
to pixels using the per-map `pos_x`, `pos_y`, and `scale` constants from the
public `<map>_radar.txt` (also shipped inside `pak01_dir.vpk` under
`resource/overviews/`). Those constants are stable across CS2 updates within
a map version; cache them client-side.
