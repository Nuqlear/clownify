// Inline player chip: avatar + display name (alias preferred).
// Used in feed cards, match detail, leaderboard, etc.
//
// Pass `side` ("T" | "CT") to render the Valve side logo before the avatar —
// callers in MatchDetail/{Rounds,Kills,Nades} use this to show which side
// each player was on at the time of the event (via lib/teams.playerSideAt).

import { Link } from "react-router-dom";
import { SideIcon } from "./ui/SideIcon.jsx";
import { displayName } from "../lib/format.js";

export function PlayerName({ player, size = "sm", linkable = true, side = null }) {
  if (!player) return <span className="muted">—</span>;
  const name = displayName(player);
  const avatarClass = size === "lg" ? "avatar avatar-lg" : size === "sm" ? "avatar avatar-sm" : "avatar";
  const content = (
    <span className="row-tight">
      {side && <SideIcon side={side} size={14} />}
      {player.avatar_url ? (
        <img src={player.avatar_url} alt="" className={avatarClass} />
      ) : null}
      <span>{name}</span>
    </span>
  );
  if (linkable && player.is_friend !== false && player.steam_id) {
    return <Link to={`/players/${player.steam_id}`}>{content}</Link>;
  }
  return content;
}
