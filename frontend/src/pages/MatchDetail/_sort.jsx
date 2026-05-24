// Shared sort header + hook for MatchDetail tables.
//
// Every table follows the same convention: click a header to sort by that
// column; click again to flip direction; the active column shows a ▲ / ▼
// arrow. Columns declare a `valueOf(row, ctx)` that returns a sortable
// scalar (number or string). Columns with `sortable: false` render as
// plain headers (e.g. action columns).
//
// Pass `paramKey` to back the sort state with a URL query param so it
// survives refresh and link sharing. The param shape is `key:dir`
// (e.g. `?k_sort=round_number:asc`); the default state is omitted from
// the URL. Without `paramKey`, behavior is unchanged (local state).

import { useState } from "react";
import { useSearchParams } from "react-router-dom";

export function useSort(initial = { key: null, direction: "asc" }) {
  const { paramKey, ...defaults } = initial;
  return paramKey ? useUrlSort(paramKey, defaults) : useLocalSort(defaults);
}

function useLocalSort(initial) {
  const [key, setKey] = useState(initial.key);
  const [direction, setDirection] = useState(initial.direction);

  const setSort = (nextKey) => {
    if (nextKey === key) {
      setDirection((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setKey(nextKey);
      setDirection("asc");
    }
  };

  return buildResult({ key, direction, setSort });
}

function useUrlSort(paramKey, initial) {
  const [search, setSearch] = useSearchParams();
  const raw = search.get(paramKey);
  const parsed = parseSortParam(raw);
  const key = parsed?.key ?? initial.key;
  const direction = parsed?.direction ?? initial.direction;

  const setSort = (nextKey) => {
    let next;
    if (nextKey === key) {
      next = { key, direction: direction === "asc" ? "desc" : "asc" };
    } else {
      next = { key: nextKey, direction: "asc" };
    }
    setSearch(
      (prev) => {
        const sp = new URLSearchParams(prev);
        if (next.key === initial.key && next.direction === initial.direction) {
          sp.delete(paramKey);
        } else {
          sp.set(paramKey, `${next.key}:${next.direction}`);
        }
        return sp;
      },
      { replace: true },
    );
  };

  return buildResult({ key, direction, setSort });
}

function parseSortParam(raw) {
  if (!raw) return null;
  const [key, direction] = raw.split(":");
  if (!key) return null;
  return { key, direction: direction === "asc" ? "asc" : "desc" };
}

function buildResult({ key, direction, setSort }) {
  const apply = (rows, columns, ctx = {}) => {
    if (!key) return rows;
    const col = columns.find((c) => c.key === key);
    if (!col || col.sortable === false || !col.valueOf) return rows;
    const sign = direction === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => compare(col.valueOf(a, ctx), col.valueOf(b, ctx)) * sign);
  };

  return { key, direction, setSort, apply };
}

function compare(a, b) {
  if (a == null && b == null) return 0;
  if (a == null) return -1;
  if (b == null) return 1;
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b));
}

export function SortHeader({ column, sort, align = "left", style = {} }) {
  const sortable = column.sortable !== false;
  const isActive = sortable && sort.key === column.key;
  const arrow = isActive ? (sort.direction === "asc" ? " ▲" : " ▼") : "";
  // Compose the title: prefer the column's tooltip (a fuller description of
  // what the stat means), and append the sort hint when applicable. A
  // browser tooltip that ALSO reminds the user the header is clickable is
  // less helpful than one that explains the abbreviation.
  const title = column.title
    ? (sortable ? `${column.title} · click to sort` : column.title)
    : (sortable ? "click to sort" : undefined);
  return (
    <th
      onClick={sortable ? () => sort.setSort(column.key) : undefined}
      style={{
        textAlign: align,
        padding: "8px 12px",
        fontFamily: "var(--font-mono)",
        fontSize: 10,
        color: isActive ? "var(--fg-1)" : "var(--fg-3)",
        textTransform: "uppercase",
        letterSpacing: "0.08em",
        fontWeight: 500,
        borderBottom: "1px solid var(--border)",
        cursor: sortable ? "pointer" : "default",
        userSelect: "none",
        whiteSpace: "nowrap",
        ...style,
      }}
      title={title}
    >
      {column.label}{arrow}
    </th>
  );
}
