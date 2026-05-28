// clownify-skins — apply the inhouse lobby's equipped skins on spawn.
//
// Flow (mirrors how matchzy gets its config, design D9):
//   1. After cs2-server scale-up, the api Pod RCONs
//        clownify_skins_url "http://api.../api/inhouse/lobbies/{id}/loadout?token=<hmac>"
//   2. The cvar's change handler GETs that URL (in-cluster) and caches a
//        steamid -> (weapon defindex -> skin) map.
//   3. We paint each rostered player's equipped skins onto their weapons as
//        the weapon entities spawn (covers spawn loadout, buys, pickups), and
//        swap knife models to the chosen knife. Gloves are applied separately
//        on spawn (they aren't weapon entities — see ApplyGloves). Non-rostered
//        / unequipped players keep defaults.
//
// This file is the protocol-volatile spot for the skin feature — the same
// role gc-bridge plays for the Steam GC. Valve/CSS schema churn (the
// m_nFallbackPaintKit / m_iItemIDHigh field dance below) is the most likely
// thing to need patching after a game update; look here first when skins
// stop rendering. The field-setting technique is the established
// WeaponPaints approach.

using System.Text.Json;
using System.Text.Json.Serialization;
using CounterStrikeSharp.API;
using CounterStrikeSharp.API.Core;
using CounterStrikeSharp.API.Core.Attributes.Registration;
using CounterStrikeSharp.API.Modules.Cvars;
using CounterStrikeSharp.API.Modules.Memory.DynamicFunctions;
using CounterStrikeSharp.API.Modules.Timers;
using Microsoft.Extensions.Logging;

namespace ClownifySkins;

public sealed class SkinItem
{
    [JsonPropertyName("weapon_defindex")] public ushort WeaponDefindex { get; set; }
    [JsonPropertyName("paint_kit_id")] public int PaintKitId { get; set; }
    [JsonPropertyName("wear")] public float Wear { get; set; }
    [JsonPropertyName("seed")] public int Seed { get; set; }
    [JsonPropertyName("stattrak")] public bool StatTrak { get; set; }
}

public sealed class PlayerLoadout
{
    [JsonPropertyName("steamid")] public string SteamId { get; set; } = "";
    [JsonPropertyName("items")] public List<SkinItem> Items { get; set; } = new();
}

public sealed class LoadoutResponse
{
    [JsonPropertyName("players")] public List<PlayerLoadout> Players { get; set; } = new();
}

public sealed class ClownifySkins : BasePlugin
{
    public override string ModuleName => "ClownifySkins";
    public override string ModuleVersion => "0.1.0";
    public override string ModuleAuthor => "clownify";
    public override string ModuleDescription => "Applies inhouse lobby skins to weapons, knives, and gloves.";

    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(10) };

    // steamid64 -> (weapon defindex -> skin)
    private readonly Dictionary<ulong, Dictionary<ushort, SkinItem>> _loadouts = new();

    // Ever-increasing fake item id stamped on each painted weapon. A *constant*
    // id (the old 16384-for-everything) can fail to override a weapon the player
    // genuinely owns — the engine keeps the real GC item. WeaponPaints increments
    // a unique id per weapon instead; we mirror that. Starts above real ids.
    private static ulong _nextItemId = 16384;

    // RCON-set by the api Pod after scale-up. Empty until then → no skins.
    // MUST be public: CounterStrikeSharp's RegisterFakeConVars scans plugin
    // fields with BindingFlags.Public only — a private FakeConVar is silently
    // never registered, so `clownify_skins_url` would be an unknown command
    // and the RCON push a no-op (the match still launches; skins just stay
    // default). Same "look here first" volatility note as the field dance below.
    public readonly FakeConVar<string> UrlCvar = new(
        "clownify_skins_url", "Signed URL of the lobby skin loadout", "");

    // Native engine fn that sets an econ-item attribute by name. Gloves aren't
    // weapons, so FallbackPaintKit doesn't reach them — their finish is applied
    // by writing the "set item texture prefab/seed/wear" attributes directly via
    // this fn. Resolved from a byte signature (gamedata/clownify_skins.json), so
    // it's the most CS2-update-brittle piece. Nullable + resolved in Load under
    // try/catch: if the signature drifts, gloves are skipped but weapons/knives
    // (which don't need it) keep working.
    private MemoryFunctionVoid<nint, string, float>? _setItemAttr;

    public override void Load(bool hotReload)
    {
        UrlCvar.ValueChanged += (_, url) => _ = FetchLoadoutAsync(url);
        // Paint each weapon the instant its entity is created. This is the
        // moment a SPAWN weapon gets painted reliably (proven working), and it
        // is the only reliable hook for BOUGHT / picked-up weapons too: an
        // item_purchase event fires before the weapon entity settles, so a
        // re-apply there loses the race and the engine keeps the player's real
        // GC skin. OnEntitySpawned catches every weapon at the right tick.
        RegisterListener<Listeners.OnEntitySpawned>(OnEntitySpawned);

        try
        {
            _setItemAttr = new MemoryFunctionVoid<nint, string, float>(
                GameData.GetSignature("CAttributeList_SetOrAddAttributeValueByName"));
        }
        catch (Exception ex)
        {
            _setItemAttr = null;
            Logger.LogWarning(
                $"clownify-skins: glove attribute native unavailable ({ex.Message}); "
                + "gloves will not be skinned (weapons + knives unaffected)");
        }
    }

    private async Task FetchLoadoutAsync(string url)
    {
        if (string.IsNullOrWhiteSpace(url))
        {
            return;
        }

        try
        {
            var json = await Http.GetStringAsync(url);
            var parsed = JsonSerializer.Deserialize<LoadoutResponse>(json);
            if (parsed is null)
            {
                return;
            }

            var next = new Dictionary<ulong, Dictionary<ushort, SkinItem>>();
            foreach (var p in parsed.Players)
            {
                if (!ulong.TryParse(p.SteamId, out var sid))
                {
                    continue;
                }

                var byWeapon = new Dictionary<ushort, SkinItem>();
                foreach (var item in p.Items)
                {
                    byWeapon[item.WeaponDefindex] = item;
                }

                next[sid] = byWeapon;
            }

            // Hop back to the main thread to swap the cache + re-apply to
            // anyone already alive (e.g. URL pushed mid-warmup).
            Server.NextFrame(() =>
            {
                _loadouts.Clear();
                foreach (var kv in next)
                {
                    _loadouts[kv.Key] = kv.Value;
                }

                foreach (var player in Utilities.GetPlayers())
                {
                    ApplyToPlayer(player);
                    ApplyGloves(player);
                }

                Logger.LogInformation($"clownify-skins: loaded loadouts for {next.Count} player(s)");
            });
        }
        catch (Exception ex)
        {
            Logger.LogError($"clownify-skins: failed to fetch loadout: {ex.Message}");
        }
    }

    [GameEventHandler]
    public HookResult OnPlayerSpawn(EventPlayerSpawn ev, GameEventInfo info)
    {
        var player = ev.Userid;
        // Gloves only. Weapons are painted by OnEntitySpawned, which catches
        // spawn / bought / picked-up weapons at the right tick (see its
        // docstring) — re-painting them here re-ran every spawn weapon's
        // schema-write a second time on the same frame, a needless game-thread
        // cost at round start. Gloves aren't weapon entities, so OnEntitySpawned
        // never sees them; they must be applied from this spawn hook.
        Server.NextFrame(() => ApplyGloves(player));
        return HookResult.Continue;
    }

    private void OnEntitySpawned(CEntityInstance entity)
    {
        // No active loadout → nothing to paint. Bail before reading
        // DesignerName: this listener fires for EVERY entity spawned
        // server-wide (projectiles, inferno fire, decals…), and the name read
        // marshals a managed string each call. Skipping it when idle keeps the
        // per-entity game-thread cost near zero (the cluster sits in warmup with
        // no loadout pushed for most of a lobby's life).
        if (_loadouts.Count == 0)
        {
            return;
        }

        var name = entity.DesignerName;
        if (string.IsNullOrEmpty(name) || !name.StartsWith("weapon_"))
        {
            return;
        }

        // Defer one frame: a freshly-spawned weapon has no owner yet, and its
        // AttributeManager isn't populated until the next tick.
        var weapon = new CBasePlayerWeapon(entity.Handle);
        Server.NextFrame(() =>
        {
            if (!weapon.IsValid)
            {
                return;
            }

            var player = OwnerController(weapon);
            if (player is not null)
            {
                ApplyToWeapon(player, weapon);
            }
        });
    }

    private void ApplyToPlayer(CCSPlayerController? player)
    {
        if (player is null || !player.IsValid || player.IsBot || player.IsHLTV)
        {
            return;
        }

        var weaponServices = player.PlayerPawn.Value?.WeaponServices;
        if (weaponServices is null)
        {
            return;
        }

        foreach (var handle in weaponServices.MyWeapons)
        {
            var weapon = handle.Value;
            if (weapon is not null && weapon.IsValid)
            {
                ApplyToWeapon(player, weapon);
            }
        }
    }

    private void ApplyToWeapon(CCSPlayerController player, CBasePlayerWeapon weapon)
    {
        if (player.IsBot || player.IsHLTV)
        {
            return;
        }

        if (!_loadouts.TryGetValue(player.SteamID, out var byWeapon) || byWeapon.Count == 0)
        {
            return; // not rostered / nothing equipped → default skins
        }

        var current = (ushort)weapon.AttributeManager.Item.ItemDefinitionIndex;

        // Knives are special: the held entity is the *default* knife (42/59),
        // but the equipped skin is keyed under the real knife defindex (e.g.
        // 526 Kukri). A plain by-defindex lookup misses. Find the loadout's
        // knife and swap the weapon's model (ChangeSubclass + defindex) before
        // painting, so the chosen knife both shows and carries its finish.
        if (IsKnifeDefindex(current))
        {
            var knife = FindKnife(byWeapon);
            if (knife is null)
            {
                return;
            }

            weapon.AcceptInput("ChangeSubclass", value: knife.WeaponDefindex.ToString());
            weapon.AttributeManager.Item.ItemDefinitionIndex = knife.WeaponDefindex;
            ApplyPaint(player, weapon, knife);
            return;
        }

        if (byWeapon.TryGetValue(current, out var skin))
        {
            ApplyPaint(player, weapon, skin);
        }
    }

    // Resolve the player controller that owns a weapon entity: weapon → owner
    // pawn → controller. Returns null for unowned (ground/map) weapons.
    private static CCSPlayerController? OwnerController(CBasePlayerWeapon weapon)
    {
        var owner = weapon.OwnerEntity?.Value;
        if (owner is null || !owner.IsValid)
        {
            return null;
        }

        var pawn = new CCSPlayerPawn(owner.Handle);
        var controller = pawn.Controller?.Value;
        if (controller is null || !controller.IsValid)
        {
            return null;
        }

        return new CCSPlayerController(controller.Handle);
    }

    private static SkinItem? FindKnife(Dictionary<ushort, SkinItem> byWeapon)
    {
        foreach (var kv in byWeapon)
        {
            if (IsKnifeDefindex(kv.Key))
            {
                return kv.Value;
            }
        }

        return null;
    }

    // Default knives (42 CT / 59 T) plus the skinnable knife defindex band
    // (500–530). Gloves (4700+) and guns (1–64) fall outside, so no overlap.
    private static bool IsKnifeDefindex(ushort d) => d == 42 || d == 59 || (d >= 500 && d <= 530);

    // --- gloves: not weapons, so a separate path (WeaponPaints technique) ---
    // Gloves live on pawn.EconGloves and carry their finish via econ-item
    // attributes, not FallbackPaintKit. We wipe the current glove attrs +
    // bounce the loadout, then a beat later stamp the chosen glove defindex and
    // texture attributes and toggle a bodygroup to force the arms to re-render.
    private void ApplyGloves(CCSPlayerController? player)
    {
        if (_setItemAttr is null)
        {
            return; // glove native unavailable → skip (weapons/knives still paint)
        }

        if (player is null || !player.IsValid || player.IsBot || player.IsHLTV || !player.PawnIsAlive)
        {
            return;
        }

        if (!_loadouts.TryGetValue(player.SteamID, out var byWeapon) || byWeapon.Count == 0)
        {
            return;
        }

        var glove = FindGlove(byWeapon);
        if (glove is null)
        {
            return; // no glove equipped → keep default
        }

        var pawn = player.PlayerPawn.Value;
        if (pawn is null || !pawn.IsValid)
        {
            return;
        }

        // Phase 1: clear the current glove attributes + bounce the active weapon
        // so the engine releases the old item, then apply on a short delay.
        var gloves = pawn.EconGloves;
        gloves.NetworkedDynamicAttributes.Attributes.RemoveAll();
        gloves.AttributeList.Attributes.RemoveAll();
        player.ExecuteClientCommand("lastinv");

        AddTimer(0.08f, () =>
        {
            if (!player.IsValid || !player.PawnIsAlive)
            {
                return;
            }

            var p = player.PlayerPawn.Value;
            if (p is null || !p.IsValid)
            {
                return;
            }

            var g = p.EconGloves;
            g.ItemDefinitionIndex = glove.WeaponDefindex;

            var itemId = _nextItemId++;
            g.ItemID = itemId;
            g.ItemIDLow = (uint)(itemId & 0xFFFFFFFF);
            g.ItemIDHigh = (uint)(itemId >> 32);

            g.NetworkedDynamicAttributes.Attributes.RemoveAll();
            SetGloveTexture(g.NetworkedDynamicAttributes.Handle, glove);
            g.AttributeList.Attributes.RemoveAll();
            SetGloveTexture(g.AttributeList.Handle, glove);

            g.Initialized = true;

            // Toggle a bodygroup to force the glove/arm model to re-render.
            player.ExecuteClientCommand("lastinv");
            SetBodygroup(p, "first_or_third_person", 0);
            AddTimer(0.2f, () =>
            {
                var pp = player.PlayerPawn.Value;
                if (pp is not null && pp.IsValid)
                {
                    SetBodygroup(pp, "first_or_third_person", 1);
                }
            }, TimerFlags.STOP_ON_MAPCHANGE);
        }, TimerFlags.STOP_ON_MAPCHANGE);
    }

    private void SetGloveTexture(nint attrList, SkinItem glove)
    {
        _setItemAttr!.Invoke(attrList, "set item texture prefab", glove.PaintKitId);
        _setItemAttr!.Invoke(attrList, "set item texture seed", glove.Seed);
        _setItemAttr!.Invoke(attrList, "set item texture wear", glove.Wear);
    }

    private static SkinItem? FindGlove(Dictionary<ushort, SkinItem> byWeapon)
    {
        foreach (var kv in byWeapon)
        {
            if (IsGloveDefindex(kv.Key))
            {
                return kv.Value;
            }
        }

        return null;
    }

    // Glove item-definition indices sit well above weapons (1–64) and knives
    // (≤530); 4000+ cleanly separates them.
    private static bool IsGloveDefindex(ushort d) => d >= 4000;

    private static void SetBodygroup(CCSPlayerPawn pawn, string group, int value)
        => pawn.AcceptInput("SetBodygroup", value: $"{group},{value}");

    // --- volatile: CS2 entity-schema field dance (WeaponPaints technique) ---
    private static void ApplyPaint(CCSPlayerController player, CBasePlayerWeapon weapon, SkinItem skin)
    {
        var item = weapon.AttributeManager.Item;

        // Mark the item as a "fallback" custom item and stamp the owner so the
        // engine renders our paint kit instead of the default. Use a unique id
        // per weapon (see _nextItemId) so the override beats an owned item.
        var itemId = _nextItemId++;
        item.ItemID = itemId;
        item.ItemIDLow = (uint)(itemId & 0xFFFFFFFF);
        item.ItemIDHigh = (uint)(itemId >> 32);
        item.AccountID = (uint)(player.SteamID & 0xFFFFFFFF);

        weapon.FallbackPaintKit = skin.PaintKitId;
        weapon.FallbackSeed = skin.Seed;
        weapon.FallbackWear = skin.Wear;
        weapon.FallbackStatTrak = skin.StatTrak ? 0 : -1;

        // Network the change so the new paint kit replicates to clients.
        Utilities.SetStateChanged(weapon, "CEconEntity", "m_OriginalOwnerXuidLow");
        Utilities.SetStateChanged(weapon, "CEconEntity", "m_nFallbackPaintKit");
        Utilities.SetStateChanged(weapon, "CEconEntity", "m_nFallbackSeed");
        Utilities.SetStateChanged(weapon, "CEconEntity", "m_flFallbackWear");
    }
}
