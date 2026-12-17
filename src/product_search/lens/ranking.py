"""Deterministic adaptive 9+1 ranking over compatible full product orders."""


def rank(fragment, nails, full, category, *, fallback=False, stopped=False):
    if stopped:
        raise ValueError("RESOURCE_STOP")
    if not full or len(set(full)) != len(full):
        raise ValueError("INVALID_ORDER")
    if fallback:
        return list(full), dict.fromkeys(full, "full-fallback")
    if category not in ("NAILS", "ACCESSORY") or any(
        len(s) != len(set(s)) or set(s) != set(full) for s in (fragment, nails)
    ):
        raise ValueError("INCOMPATIBLE_PROFILE")
    positions = [{p: i for i, p in enumerate(s, 1)} for s in (fragment, nails, full)]
    # The historical tail reorders only fragment positions 6..30, using local ranks.
    window = fragment[5:30]
    local_n = {p: i for i, p in enumerate(sorted(window, key=positions[1].get), 1)}
    local_f = {p: i for i, p in enumerate(window, 1)}
    tail = (
        fragment[:5]
        + sorted(window, key=lambda p: (60 * local_f[p] + 40 * local_n[p], local_f[p]))
        + fragment[30:]
    )
    head = []
    origins = {}
    for source, count, label in zip(
        (fragment, nails, full),
        (6, 2, 2) if category == "NAILS" else (2, 2, 6),
        ("fragment", "nails", "full"),
    ):
        for p in (p for p in source if p not in head):
            if count == 0:
                break
            head.append(p)
            origins[p] = label
            count -= 1
    adaptive = list(dict.fromkeys(head + tail + full))
    rrf = sorted(
        full, key=lambda p: (-sum(1 / (60 + pos[p]) for pos in positions), positions[0][p], p)
    )
    selected = adaptive[:9]
    selected += next(([p] for p in rrf if p not in selected), [])
    origins.update({p: "adaptive-tail" for p in adaptive if p not in origins})
    if len(selected) > 9:
        origins[selected[9]] = "rrf"
    return list(dict.fromkeys(selected + adaptive)), origins
