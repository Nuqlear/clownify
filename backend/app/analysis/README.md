# `app.analysis` — demo → DB pipeline

```
  .dem file
      │
      ▼
  [Stage 1] parsing/        produces ParsedDemo (sole awpy / demoparser2 consumer)
      │
      ▼
  [Stage 2] rounds/         ─┐
            stats/           ├── independent extractions over ParsedDemo
            highlights/      ─┘
      │
      ▼
  [Stage 3] badges/         aggregate PlayerStats → list[BadgeType]
      │
      ▼
  [Stage 4] persistence/    write everything to Postgres
```

## Dependency rule

- `core/` depends on nothing inside `analysis/`.
- `parsing/` depends only on `core/`.
- Stage 2 packages (`rounds/`, `stats/`, `highlights/`) depend on `core/`
  and `parsing/` only. They never import each other; cross-stage data
  flows through arguments (e.g. `stats` takes `list[RoundMeta]` as a
  parameter, not as an import).
- `badges/` depends on `core/` only (consumes a `BadgeInput` built by the
  caller from aggregate `PlayerStats`).
- `persistence/` depends on everything (it's the sink).

## Packages

- **`core/`** — Foundation. Vocabulary (`Side`, `WeaponKind`, `MatchType`,
  `RoundWinType`, `BombEvent`, `GrenadeType`, `AwpyColumn`, `AwpyFrame`,
  `AwpyEvent`) and mechanics (`pick_col`, coercion helpers, classifiers).
- **`parsing/`** — `.dem` → `ParsedDemo`. The only consumer of awpy /
  demoparser2.
- **`rounds/`** — `ParsedDemo` → `list[RoundMeta]` + per-round rosters.
- **`stats/`** — `ParsedDemo` + rounds → `dict[steam_id, PlayerStats]`.
  Each computer is a `StatComputer` subclass; `registry.ALL_COMPUTERS`
  defines run order. `parser_worker` builds a `ComputeContext` and calls
  `run_all_computers(ctx)`.
- **`highlights/`** — `ParsedDemo` + rounds → highlight candidates.
  Mirrors the stats shape (`Detector` ABC + `DetectionContext` +
  `detectors/orchestrator.ALL_DETECTORS`).
- **`badges/`** — Aggregate `BadgeInput` → list of qualifying `BadgeType`.
- **`persistence/`** — Single-transaction write of everything above to
  Postgres.
