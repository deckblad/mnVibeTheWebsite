"""Make the background's truchet tile (mnvibe/core/static/img/bg-arcs.svg) and its grid for js/bg-floor.js.

A 10x10 grid of 32px cells (320px), each holding two quarter circles round opposite corners: "a" round the top-left and
bottom-right corners, "b" round the top-right and bottom-left. The tile repeats across the floor, so a path leaving
one side carries on into the next copy. Most paths close into loops; an endless one runs across the whole floor and
never comes back. The four light racers ride the endless ones, one each, so the grid is picked (by trying seeds) to
have exactly ENDLESS of them. An even grid always has an even number (each line parts the two colors of a
checkerboard, and going once round the tile has to land back on the same color), an odd one an odd number. With four,
the endless paths run straight across the tile, not diagonally; turned a quarter (ROTATE), they run side to side, so
every racer crosses the whole floor, and the floor's slow flight moves them nearer over time.

    python scripts/truchet_tile.py              # the floor's tile: seed 52162, turned: four endless paths, 86% of
                                                # the lines, the rest five small loops
    python scripts/truchet_tile.py --seed 42    # another seed, whatever it has (not turned)
    python scripts/truchet_tile.py --search     # the first seed from 1 with ENDLESS endless paths

It prints the grid for bg-floor.js (GRID): N x N letters, row by row from the top left.
"""

import random
import sys
from pathlib import Path

N, CELL, WIDTH, ENDLESS, SEED, ROTATE = 10, 32, 2, 4, 52162, True
SVG = Path(__file__).resolve().parent.parent / "mnvibe/core/static/img/bg-arcs.svg"
# Sides: 0 top, 1 right, 2 bottom, 3 left. Which side each one's arc leads to, for each kind of cell.
TURN = {"a": {0: 3, 3: 0, 2: 1, 1: 2}, "b": {0: 1, 1: 0, 2: 3, 3: 2}}
STEP = {0: (0, -1), 1: (1, 0), 2: (0, 1), 3: (-1, 0)}


def grid(seed, rotate=False):
    rnd = random.Random(seed)
    cells = "".join("a" if rnd.random() < 0.5 else "b" for _ in range(N * N))
    if rotate:  # a quarter turn clockwise: each cell moves round, and its arcs swap corners ("a" and "b" trade)
        cells = "".join({"a": "b", "b": "a"}[cells[(N - 1 - col) * N + row]] for row in range(N) for col in range(N))
    return cells


def paths(cells):
    """Each path as (arcs, how far one round of it moves in cells): (0, 0) for a closed loop."""
    seen, found = set(), []
    for start_cell in range(N * N):
        for start_side in range(4):
            if (start_cell, frozenset((start_side, TURN[cells[start_cell]][start_side]))) in seen:
                continue
            x, y, side, arcs = start_cell % N, start_cell // N, start_side, 0
            while True:
                kind = cells[(y % N) * N + x % N]
                out = TURN[kind][side]
                seen.add(((y % N) * N + x % N, frozenset((side, out))))
                arcs += 1
                dx, dy = STEP[out]
                x, y, side = x + dx, y + dy, (out + 2) % 4
                if (x % N, y % N, side) == (start_cell % N, start_cell // N, start_side):
                    break
            found.append((arcs, (x - start_cell % N, y - start_cell // N)))
    return found


def svg(cells):
    r, parts = CELL / 2, []
    for j in range(N):
        for i in range(N):
            x, y = i * CELL, j * CELL
            if cells[j * N + i] == "a":
                parts.append(f"M{x + r} {y}A{r} {r} 0 0 1 {x} {y + r}")
                parts.append(f"M{x + CELL - r} {y + CELL}A{r} {r} 0 0 1 {x + CELL} {y + CELL - r}")
            else:
                parts.append(f"M{x + CELL - r} {y}A{r} {r} 0 0 0 {x + CELL} {y + r}")
                parts.append(f"M{x + r} {y + CELL}A{r} {r} 0 0 0 {x} {y + CELL - r}")
    size = N * CELL
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">'
            f'<path d="{"".join(parts)}" fill="none" stroke="#fff" stroke-width="{WIDTH}" stroke-linecap="butt"/></svg>')


if __name__ == "__main__":
    seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else SEED
    if "--search" in sys.argv:
        seed = next(s for s in range(1, 100000) if sum(1 for _, d in paths(grid(s)) if d != (0, 0)) == ENDLESS)
    cells = grid(seed, rotate=ROTATE and seed == SEED)
    found = paths(cells)
    SVG.write_text(svg(cells), encoding="utf-8", newline="\n")
    print(f"seed {seed}: {sum(1 for _, d in found if d == (0, 0))} loops, endless: "
          f"{[(arcs, d) for arcs, d in found if d != (0, 0)]}")
    print(f'GRID = "{cells}"')
