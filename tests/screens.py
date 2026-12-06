"""Test helper: dashboard elements as a desktop screen shows them."""


def desktop(elements):
    """Drop the label groups meant for other screens and flatten the desktop one."""
    out = []
    for e in elements:
        conds = e.get("conditions") or []
        if e.get("type") == "conditional" and conds and conds[0].get("condition") == "screen":
            query = conds[0]["media_query"]
            if query.startswith("(min-width: 870px)") and "max-width" not in query:
                out.extend(e["elements"])
            continue
        out.append(e)
    return out


def grid_cards(card):
    """Cards of a responsive layout (a grid, or a stack of grids with no empty cells)."""
    if card["type"] == "grid":
        return list(card["cards"])
    return [c for grid in card["cards"] for c in grid["cards"]]


def layouts(cards):
    """(media query, max columns, cards) of every responsive tile layout in a card list."""
    out = []
    for c in cards:
        if c.get("type") == "conditional" and "card" in c:
            inner = c["card"]
            cols = inner["columns"] if inner["type"] == "grid" else inner["cards"][0]["columns"]
            out.append((c["conditions"][0]["media_query"], cols, grid_cards(inner)))
    return out


def desktop_tiles(cards):
    return [
        t
        for q, _cols, tiles in layouts(cards)
        if q.startswith("(min-width: 1280px)")
        for t in tiles
    ]
