"""Pure-Python ISO/IEC 18004 QR Code encoder (Byte mode, ECC Level M, Versions 1-10).

Zero external QR dependencies — renders high-contrast PNG bytes via Pillow so both
Android and Web can display scannable pairing QR codes offline and behind private networks.
"""
from __future__ import annotations

import base64
import io

from PIL import Image

# GF(256) tables for primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11D)
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]

# Version table for ECC Level M (versions 1..10):
# version -> (total_data_codewords, ec_per_block, blocks_spec [(num_blocks, data_cw_per_block), ...], align_centers)
_VERSION_M: dict[int, tuple[int, int, list[tuple[int, int]], list[int]]] = {
    1: (16, 10, [(1, 16)], []),
    2: (28, 16, [(1, 28)], [6, 18]),
    3: (44, 26, [(1, 44)], [6, 22]),
    4: (64, 18, [(2, 32)], [6, 26]),
    5: (86, 24, [(2, 43)], [6, 30]),
    6: (108, 16, [(4, 27)], [6, 34]),
    7: (124, 18, [(4, 31)], [6, 22, 38]),
    8: (154, 22, [(2, 38), (2, 39)], [6, 24, 42]),
    9: (182, 22, [(3, 36), (2, 37)], [6, 26, 46]),
    10: (216, 26, [(4, 43), (1, 44)], [6, 28, 50]),
}

# Version info 18-bit BCH(18,6) strings for versions 7..10
_VERSION_INFO_BITS: dict[int, int] = {
    7: 0x07C94,
    8: 0x085BC,
    9: 0x09A99,
    10: 0x0A4D3,
}

# Format info 15-bit strings for ECC Level M (bits 00) + mask 0..7, already XORed with 0x5412
_FORMAT_INFO_M: list[int] = [
    0x5412,
    0x5125,
    0x5E7C,
    0x5B4B,
    0x45F9,
    0x40CE,
    0x4F97,
    0x4AA0,
]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, root)
        poly = nxt
    return poly


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator(ec_len)
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        factor = rem[i]
        if factor != 0:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], factor)
    return rem[len(data):]


def _select_version(byte_len: int) -> int:
    for v in range(1, 11):
        total_data_cw = _VERSION_M[v][0]
        count_bits = 8 if v <= 9 else 16
        capacity_bits = total_data_cw * 8
        needed_bits = 4 + count_bits + byte_len * 8
        if needed_bits <= capacity_bits:
            return v
    raise ValueError(f"QR payload too long ({byte_len} bytes; max supported is 213 bytes)")


def _encode_data_codewords(payload: bytes, version: int) -> list[int]:
    total_data_cw = _VERSION_M[version][0]
    capacity_bits = total_data_cw * 8
    count_bits = 8 if version <= 9 else 16

    bits: list[int] = []

    def append_bits(val: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((val >> shift) & 1)

    # Byte mode indicator = 0100
    append_bits(0b0100, 4)
    append_bits(len(payload), count_bits)
    for b in payload:
        append_bits(b, 8)

    # Terminator (up to 4 zero bits)
    term = min(4, capacity_bits - len(bits))
    append_bits(0, term)

    # Pad to byte boundary
    while len(bits) % 8 != 0:
        bits.append(0)

    codewords: list[int] = []
    for i in range(0, len(bits), 8):
        byte = 0
        for j in range(8):
            byte = (byte << 1) | bits[i + j]
        codewords.append(byte)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(codewords) < total_data_cw:
        codewords.append(pad_bytes[pad_idx % 2])
        pad_idx += 1
    return codewords


def _interleave_blocks(data_cw: list[int], version: int) -> list[int]:
    _, ec_len, blocks_spec, _ = _VERSION_M[version]
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    offset = 0
    for count, block_data_len in blocks_spec:
        for _ in range(count):
            blk = data_cw[offset : offset + block_data_len]
            offset += block_data_len
            data_blocks.append(blk)
            ec_blocks.append(_rs_remainder(blk, ec_len))

    result: list[int] = []
    max_data = max(len(b) for b in data_blocks)
    for i in range(max_data):
        for blk in data_blocks:
            if i < len(blk):
                result.append(blk[i])
    for i in range(ec_len):
        for ec in ec_blocks:
            result.append(ec[i])
    return result


def _make_base_matrix(version: int) -> tuple[list[list[int]], list[list[bool]]]:
    size = 17 + 4 * version
    mat = [[0] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(r: int, c: int, val: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            mat[r][c] = val
            is_func[r][c] = True

    def draw_finder(top: int, left: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    border = dr in (0, 6) or dc in (0, 6)
                    center = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_func(r, c, 1 if (border or center) else 0)
                else:
                    set_func(r, c, 0)

    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)

    # Alignment patterns
    centers = _VERSION_M[version][3]
    for r0 in centers:
        for c0 in centers:
            if is_func[r0][c0]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    val = 1 if (max(abs(dr), abs(dc)) != 1) else 0
                    set_func(r0 + dr, c0 + dc, val)

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        if not is_func[6][i]:
            set_func(6, i, val)
        if not is_func[i][6]:
            set_func(i, 6, val)

    # Dark module
    set_func(4 * version + 9, 8, 1)

    # Reserve format info areas
    for i in range(9):
        if i != 6:
            is_func[8][i] = True
            is_func[i][8] = True
    for i in range(8):
        is_func[8][size - 1 - i] = True
    for i in range(7):
        is_func[size - 1 - i][8] = True

    # Version info for versions >= 7
    if version >= 7:
        vbits = _VERSION_INFO_BITS[version]
        for i in range(18):
            bit = (vbits >> i) & 1
            a = size - 11 + (i % 3)
            b = i // 3
            set_func(a, b, bit)
            set_func(b, a, bit)

    return mat, is_func


def _place_codewords(mat: list[list[int]], is_func: list[list[bool]], codewords: list[int]) -> None:
    size = len(mat)
    bits: list[int] = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            bits.append((cw >> shift) & 1)

    bit_idx = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    mat[r][c] = bits[bit_idx] if bit_idx < len(bits) else 0
                    bit_idx += 1
        upward = not upward
        col -= 2


def _mask_bit(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask_id == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _apply_format_info(mat: list[list[int]], mask_id: int) -> None:
    size = len(mat)
    fmt = _FORMAT_INFO_M[mask_id]
    # Bits 0..14 from LSB to MSB
    for i in range(6):
        mat[i][8] = (fmt >> i) & 1
    mat[7][8] = (fmt >> 6) & 1
    mat[8][8] = (fmt >> 7) & 1
    mat[8][7] = (fmt >> 8) & 1
    for i in range(9, 15):
        mat[8][14 - i] = (fmt >> i) & 1

    for i in range(8):
        mat[8][size - 1 - i] = (fmt >> i) & 1
    for i in range(8, 15):
        mat[size - 15 + i][8] = (fmt >> i) & 1


def _penalty_score(mat: list[list[int]]) -> int:
    size = len(mat)
    penalty = 0

    # Rule 1: runs of >= 5 same-colored modules in rows and columns
    for r in range(size):
        run_color = mat[r][0]
        run_len = 1
        for c in range(1, size):
            if mat[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = mat[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    for c in range(size):
        run_color = mat[0][c]
        run_len = 1
        for r in range(1, size):
            if mat[r][c] == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_color = mat[r][c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    # Rule 2: 2x2 blocks
    for r in range(size - 1):
        for c in range(size - 1):
            v = mat[r][c]
            if v == mat[r][c + 1] == mat[r + 1][c] == mat[r + 1][c + 1]:
                penalty += 3

    # Rule 3: finder-like pattern 10111010000 or 00001011101
    pat1 = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)
    pat2 = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
    for r in range(size):
        row = mat[r]
        for c in range(size - 10):
            seg = tuple(row[c : c + 11])
            if seg == pat1 or seg == pat2:
                penalty += 40
    for c in range(size):
        for r in range(size - 10):
            seg = tuple(mat[r + k][c] for k in range(11))
            if seg == pat1 or seg == pat2:
                penalty += 40

    # Rule 4: dark ratio balance
    dark = sum(sum(row) for row in mat)
    pct = (dark * 100) / (size * size)
    penalty += int(abs(pct - 50) // 5) * 10
    return penalty


def encode_qr_matrix(text: str) -> list[list[int]]:
    """Encode UTF-8 text into a 2D QR module matrix (1 = dark, 0 = light)."""
    payload = text.encode("utf-8")
    version = _select_version(len(payload))
    data_cw = _encode_data_codewords(payload, version)
    all_cw = _interleave_blocks(data_cw, version)
    base_mat, is_func = _make_base_matrix(version)
    _place_codewords(base_mat, is_func, all_cw)

    size = len(base_mat)
    best_mat: list[list[int]] | None = None
    best_score = 10**9
    for mask_id in range(8):
        cand = [row[:] for row in base_mat]
        for r in range(size):
            for c in range(size):
                if not is_func[r][c] and _mask_bit(mask_id, r, c):
                    cand[r][c] ^= 1
        _apply_format_info(cand, mask_id)
        score = _penalty_score(cand)
        if score < best_score:
            best_score = score
            best_mat = cand
    assert best_mat is not None
    return best_mat


def generate_qr_png_bytes(text: str, scale: int = 8, border: int = 4) -> bytes:
    """Render a scannable high-contrast PNG QR code for `text`."""
    mat = encode_qr_matrix(text)
    size = len(mat)
    dim = (size + border * 2) * scale
    img = Image.new("L", (dim, dim), color=255)
    px = img.load()
    for r in range(size):
        for c in range(size):
            if mat[r][c]:
                y0 = (r + border) * scale
                x0 = (c + border) * scale
                for dy in range(scale):
                    for dx in range(scale):
                        px[x0 + dx, y0 + dy] = 24  # crisp dark ink
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def generate_qr_data_uri(text: str, scale: int = 8, border: int = 4) -> str:
    """Return a `data:image/png;base64,...` URI for direct embedding in Web/Android."""
    b64 = base64.b64encode(generate_qr_png_bytes(text, scale=scale, border=border)).decode("ascii")
    return f"data:image/png;base64,{b64}"
