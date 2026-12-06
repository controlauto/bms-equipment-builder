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
