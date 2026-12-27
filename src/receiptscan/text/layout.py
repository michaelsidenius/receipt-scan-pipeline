"""Puts pieces of text into the lines in which they were printed."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TypeVar

Piece = TypeVar("Piece")


def lines(pieces: Iterable[Piece], box_of: Callable[[Piece], tuple[float, float, float, float]]) -> list[list[Piece]]:
    """Lines from top to bottom, each from left to right.

    ``box_of`` gives left, top, right and bottom of a piece. A piece belongs to a line if its middle
    lies within the height of the first piece of that line. Pieces without height are lines of their own.
    """

    def middle(piece: Piece) -> float:
        _, top, _, bottom = box_of(piece)
        return (top + bottom) / 2

    found: list[list[Piece]] = []
    for piece in sorted(pieces, key=middle):
        if found:
            _, top, _, bottom = box_of(found[-1][0])
            if top < middle(piece) < bottom:
                found[-1].append(piece)
                continue
        found.append([piece])
    for line in found:
        line.sort(key=lambda piece: box_of(piece)[0])
    return found
