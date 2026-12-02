from collections.abc import Iterable

from seams.history import SeamRecord


def build_adjacency(seams: Iterable[SeamRecord]) -> dict[str, set[str]]:
    neighbors: dict[str, set[str]] = {}
    for seam in seams:
        hold = seam.hold.fragment_id
        attach = seam.attach.fragment_id
        neighbors.setdefault(hold, set()).add(attach)
        neighbors.setdefault(attach, set()).add(hold)
    return neighbors


def connected_fragments(neighbors: dict[str, set[str]], fragment_id: str) -> set[str]:
    members = {fragment_id}
    pending = [fragment_id]
    while pending:
        current = pending.pop()
        for other in neighbors.get(current, ()):
            if other not in members:
                members.add(other)
                pending.append(other)
    return members
