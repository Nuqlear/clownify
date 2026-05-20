// Friend filter — multi-select over the global friends list. Thin wrapper
// around PlayerMultiSelect. Used in Feed and the player profile filter row.
//
// AND semantics: matches that contain every selected friend (the popover
// header reminds the user of that).

import { PlayerMultiSelect } from "./PlayerMultiSelect.jsx";
import { usePlayers } from "../api/queries.js";

export function FriendFilter({ selected, onChange, align = "right" }) {
  const players = usePlayers();
  const list = (players.data ?? []).filter((p) => p.is_friend !== false);
  return (
    <PlayerMultiSelect
      players={list}
      selected={selected}
      onChange={onChange}
      emptyLabel="all friends"
      popoverHeader="matches with all of"
      align={align}
    />
  );
}
