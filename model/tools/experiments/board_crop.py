"""Board auto crop as of the 11-30 firmware (camera_capture.ino findChange), for the PC.

Same as synth_trap.find_change up to the kept cells (median offset, |diff - offset| > 20, 4-neighbour rule,
>= 3 cells). Then: 4-connected blobs of kept cells, the bottom FLOOR_SKIP_ROWS rows left out of the blobs,
crop around the blob with the largest summed |diff - offset|; if only floor rows changed, around those cells.
Box + 3 cells margin -> square 160..240 px. Returns (x, y, side) or None (empty).
"""
import numpy as np

W, H, CELL = 320, 240, 8
TW, TH = W // CELL, H // CELL
CELL_DIFF, MIN_CELLS, MARGIN, MIN_ROI, MAX_ROI, FLOOR_SKIP_ROWS = 20, 3, 3, 160, 240, 3


def find_change(thumb, base):
    diff = thumb.astype(int) - base.astype(int)
    offset = int(np.sort(diff.ravel())[diff.size // 2])  # board: first d with cumulative count > half
    dev = np.abs(diff - offset)
    on = dev > CELL_DIFF
    p = np.pad(on, 1)
    keep = on & (p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:])
    if keep.sum() < MIN_CELLS:
        return None
    cand = keep.copy()
    cand[TH - FLOOR_SKIP_ROWS:] = False
    seen = np.zeros_like(cand)
    best, box = -1, None
    for sy, sx in zip(*np.nonzero(cand)):  # row-major start order, like the board
        if seen[sy, sx]:
            continue
        stack, score, ys, xs = [(sy, sx)], 0, [], []
        seen[sy, sx] = True
        while stack:
            cy, cx = stack.pop()
            score += int(dev[cy, cx])
            ys.append(cy)
            xs.append(cx)
            for ny, nx in ((cy, cx - 1), (cy, cx + 1), (cy - 1, cx), (cy + 1, cx)):
                if 0 <= ny < TH and 0 <= nx < TW and cand[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        if score > best:  # strict: the first blob wins ties, as on the board
            best, box = score, (min(xs), min(ys), max(xs), max(ys))
    if box is None:  # only floor rows changed: every changed (not only kept) floor cell
        ys, xs = np.nonzero(on[TH - FLOOR_SKIP_ROWS:])
        box = (xs.min(), ys.min() + TH - FLOOR_SKIP_ROWS, xs.max(), ys.max() + TH - FLOOR_SKIP_ROWS)
    x0, y0, x1, y1 = box
    px0, px1 = max(0, x0 - MARGIN) * CELL, min(TW, x1 + 1 + MARGIN) * CELL
    py0, py1 = max(0, y0 - MARGIN) * CELL, min(TH, y1 + 1 + MARGIN) * CELL
    side = int(np.clip(max(px1 - px0, py1 - py0), MIN_ROI, MAX_ROI))
    x = int(np.clip((px0 + px1) // 2 - side // 2, 0, W - side))
    y = int(np.clip((py0 + py1) // 2 - side // 2, 0, H - side))
    return x, y, side
