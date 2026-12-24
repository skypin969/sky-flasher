"""Split an image into parts the way fastboot does, so that the number of parts can be
compared with the ROM's CRC list.

fastboot re-splits an image that is larger than the device's max-download-size
(libsparse sparse_file_resparse). This module follows the same rules.
"""

import bisect
import struct
import zlib
from pathlib import Path

SPARSE_MAGIC = 0xED26FF3A
FILE_HDR = 28
CHUNK_HDR = 12
TYPE_RAW = 0xCAC1
TYPE_FILL = 0xCAC2
TYPE_DONT_CARE = 0xCAC3
TYPE_CRC32 = 0xCAC4
RAW = "raw"
FILL = "fill"
RESPARSE_LIMIT = 1 << 30
# Room kept for the file header, the trailing don't-care chunk and a CRC chunk.
PART_OVERHEAD = FILE_HDR + 2 * CHUNK_HDR + 4
RAW_BLOCK = 4096
RAW_READ = 1 << 20
LIST_HEADER = "SPARSECRC-LIST"


class Entry:
    """A run of blocks. RAW: src is the byte offset in the image. FILL: src is the 32-bit value."""

    __slots__ = ("block", "nbytes", "kind", "src")

    def __init__(self, block, nbytes, kind, src):
        self.block = block
        self.nbytes = nbytes
        self.kind = kind
        self.src = src


def _nblocks(entry, blk):
    return (entry.nbytes + blk - 1) // blk


def _chunk_size(entry, blk):
    if entry.kind == RAW:
        return CHUNK_HDR + _nblocks(entry, blk) * blk
    return CHUNK_HDR + 4


def _append(entries, entry, blk):
    """Adds a run the way libsparse queue_bb merges neighbours (merge_bb): the same kind,
    adjacent blocks, and contiguous source (file offset for RAW, same value for FILL)."""
    if entries:
        last = entries[-1]
        if last.kind == entry.kind and last.block + last.nbytes // blk == entry.block:
            if entry.kind == RAW and last.src + last.nbytes == entry.src:
                last.nbytes += entry.nbytes
                return
            if entry.kind == FILL and last.src == entry.src:
                last.nbytes += entry.nbytes
                return
    entries.append(entry)


def read_image(path):
    """Returns (block_size, length, entries) for a sparse or a raw image."""
    with open(path, "rb") as f:
        head = f.read(FILE_HDR)
        if len(head) == FILE_HDR and struct.unpack_from("<I", head)[0] == SPARSE_MAGIC:
            return _read_sparse(f, head)
        f.seek(0, 2)
        size = f.tell()
        return _read_raw(f, size)


def _read_sparse(f, head):
    (_magic, _major, _minor, file_hdr, chunk_hdr, blk, total_blks, total_chunks, _crc) = struct.unpack(
        "<IHHHHIIII", head
    )
    if blk == 0 or chunk_hdr < CHUNK_HDR or file_hdr < FILE_HDR:
        raise ValueError("unsupported sparse image header")
    entries = []
    cur = 0
    pos = file_hdr
    for _ in range(total_chunks):
        f.seek(pos)
        ctype, _reserved, chunk_sz, total_sz = struct.unpack("<HHII", f.read(CHUNK_HDR))
        data_pos = pos + chunk_hdr
        data_size = total_sz - chunk_hdr
        nbytes = chunk_sz * blk
        if ctype == TYPE_RAW:
            if data_size != nbytes:
                raise ValueError("bad raw chunk size")
            _append(entries, Entry(cur, nbytes, RAW, data_pos), blk)
        elif ctype == TYPE_FILL:
            if data_size != 4:
                raise ValueError("bad fill chunk size")
            f.seek(data_pos)
            _append(entries, Entry(cur, nbytes, FILL, struct.unpack("<I", f.read(4))[0]), blk)
        elif ctype in (TYPE_DONT_CARE, TYPE_CRC32):
            pass
        else:
            raise ValueError("unknown sparse chunk type")
        cur += chunk_sz
        pos = data_pos + data_size
    if cur != total_blks:
        raise ValueError("sparse image block count does not match its header")
    return blk, total_blks * blk, entries


def _read_raw(f, size):
    # Same as libsparse for a non-sparse file: each 4 KiB block is queued on its own
    # (a block made of one repeated 32-bit value becomes a fill), and queueing merges
    # neighbours, so runs of ordinary blocks end up as single RAW entries.
    entries = []
    f.seek(0)
    off = 0
    block = 0
    while off < size:
        n = min(RAW_BLOCK, size - off)
        data = f.read(n)
        if n == RAW_BLOCK and data == data[:4] * (RAW_BLOCK // 4):
            _append(entries, Entry(block, RAW_BLOCK, FILL, struct.unpack("<I", data[:4])[0]), RAW_BLOCK)
        else:
            _append(entries, Entry(block, n, RAW, off), RAW_BLOCK)
        off += n
        block += 1
    return RAW_BLOCK, size, entries


def _split(entry, max_len, blk):
    """Port of backed_block_split: the head keeps at most max_len bytes (aligned down to a block)."""
    if max_len < 0:
        return entry, None
    max_len -= max_len % blk
    if entry.nbytes <= max_len:
        return entry, None
    head = Entry(entry.block, max_len, entry.kind, entry.src)
    tail_src = entry.src + max_len if entry.kind == RAW else entry.src
    tail = Entry(entry.block + max_len // blk, entry.nbytes - max_len, entry.kind, tail_src)
    return head, tail


def sparse_size(entries, blk):
    """Bytes the entries take in a sparse file: their chunks, with a header for each gap
    between runs, not counting the file header. plan_parts keeps every part within its
    size, so the parts of one split take at least this much together."""
    total = 0
    last_block = 0
    for entry in entries:
        if entry.block > last_block:
            total += CHUNK_HDR
        last_block = entry.block + _nblocks(entry, blk)
        total += _chunk_size(entry, blk)
    return total


def plan_parts(entries, blk, max_size):
    """Port of libsparse sparse_file_resparse: returns a list of parts, each a list of Entry."""
    limit = max_size - PART_OVERHEAD
    parts = []
    pos = 0
    total = len(entries)
    pending = None
    while pending is not None or pos < total:
        part = []
        file_len = 0
        last_block = 0
        while True:
            if pending is not None:
                entry, pending = pending, None
            elif pos < total:
                entry = entries[pos]
                pos += 1
            else:
                break
            count = CHUNK_HDR if entry.block > last_block else 0
            last_block = entry.block + _nblocks(entry, blk)
            count += _chunk_size(entry, blk)
            if file_len + count > limit:
                file_len += CHUNK_HDR
                if not part or limit - file_len > limit // 8:
                    head, tail = _split(entry, limit - file_len, blk)
                    part.append(head)
                    pending = tail
                else:
                    pending = entry
                break
            file_len += count
            part.append(entry)
        parts.append(part)
    return parts


def part_crc(part, f, blk):
    """CRC32 of one part the way libsparse computes it when fastboot sends CRC.

    Only data is counted: a RAW chunk counts its bytes and zero padding, and a FILL
    chunk counts one block of its pattern (libsparse write_sparse_fill_chunk).
    Chunk headers are not counted.
    """
    crc = 0
    for entry in part:
        if entry.kind == RAW:
            f.seek(entry.src)
            remaining = entry.nbytes
            while remaining:
                data = f.read(min(remaining, RAW_READ))
                if not data:
                    raise ValueError("image ends before its data")
                crc = zlib.crc32(data, crc)
                remaining -= len(data)
            pad = _nblocks(entry, blk) * blk - entry.nbytes
            if pad:
                crc = zlib.crc32(b"\0" * pad, crc)
        else:
            crc = zlib.crc32(struct.pack("<I", entry.src) * (blk // 4), crc)
    return crc


def part_crcs(part, f, blk):
    """(data-only CRC, CRC with chunk headers) of one part, from one read of its data.

    The first is the same value part_crc gives. The second also counts each chunk's
    12-byte header, a don't-care header for each gap before a chunk, and a fill chunk's
    4-byte value (not one block of it). Chunk headers are written as fastboot sends them.
    """
    data_crc = 0
    wire_crc = 0
    last_block = 0
    for entry in part:
        if entry.block > last_block:
            gap = struct.pack("<HHII", TYPE_DONT_CARE, 0, entry.block - last_block, CHUNK_HDR)
            wire_crc = zlib.crc32(gap, wire_crc)
        nblk = _nblocks(entry, blk)
        last_block = entry.block + nblk
        if entry.kind == RAW:
            wire_crc = zlib.crc32(struct.pack("<HHII", TYPE_RAW, 0, nblk, CHUNK_HDR + nblk * blk), wire_crc)
            f.seek(entry.src)
            remaining = entry.nbytes
            while remaining:
                data = f.read(min(remaining, RAW_READ))
                if not data:
                    raise ValueError("image ends before its data")
                data_crc = zlib.crc32(data, data_crc)
                wire_crc = zlib.crc32(data, wire_crc)
                remaining -= len(data)
            pad = nblk * blk - entry.nbytes
            if pad:
                zeros = b"\0" * pad
                data_crc = zlib.crc32(zeros, data_crc)
                wire_crc = zlib.crc32(zeros, wire_crc)
        else:
            value = struct.pack("<I", entry.src)
            data_crc = zlib.crc32(value * (blk // 4), data_crc)
            header = struct.pack("<HHII", TYPE_FILL, 0, nblk, CHUNK_HDR + 4)
            wire_crc = zlib.crc32(header + value, wire_crc)
    return data_crc, wire_crc


def cumulative_sizes(entries, blk):
    """cum[i] is the number of bytes the first i entries take in a sparse file, with chunk
    headers and gap headers counted as plan_parts counts them for a part from the start."""
    cum = [0]
    total = 0
    last_block = 0
    for entry in entries:
        if entry.block > last_block:
            total += CHUNK_HDR
        last_block = entry.block + _nblocks(entry, blk)
        total += _chunk_size(entry, blk)
        cum.append(total)
    return cum


def first_part_cut(cum, entries, blk, max_size):
    """Where the first part of plan_parts ends, by the same rules. Returns (index of the entry
    that ends the part, bytes of that entry kept in the part), or (index, None) when the part
    ends before that entry. Kept bytes equal to the entry's size mean the whole entry is kept."""
    limit = max_size - PART_OVERHEAD
    index = bisect.bisect_right(cum, limit) - 1
    if index >= len(entries):
        return len(entries), None
    file_len = cum[index] + CHUNK_HDR
    if index == 0 or limit - file_len > limit // 8:
        head, _tail = _split(entries[index], limit - file_len, blk)
        return index, head.nbytes
    return index, None


def data_states(entries, blk, f, upto):
    """Reads the first `upto` entries once. Returns (before, blocks): before[i] is the data-only
    CRC state before entry i (before[upto] is the state after the last one), and blocks[i] lists
    the state after each block of RAW entry i. A state is a value zlib.crc32 returns."""
    before = []
    blocks = {}
    state = 0
    for i in range(upto):
        entry = entries[i]
        before.append(state)
        if entry.kind == RAW:
            marks = []
            f.seek(entry.src)
            remaining = entry.nbytes
            while remaining:
                data = f.read(min(remaining, RAW_READ))
                if not data:
                    raise ValueError("image ends before its data")
                for start in range(0, len(data), blk):
                    state = zlib.crc32(data[start:start + blk], state)
                    marks.append(state)
                remaining -= len(data)
            pad = _nblocks(entry, blk) * blk - entry.nbytes
            if pad:
                state = zlib.crc32(b"\0" * pad, state)
            blocks[i] = marks
        else:
            state = zlib.crc32(struct.pack("<I", entry.src) * (blk // 4), state)
    before.append(state)
    return before, blocks


def first_part_crc(cut, entries, before, blocks, blk):
    """Data-only CRC of the first part whose end is `cut` (from first_part_cut). Gives the same
    value as part_crc on that part, using the states from data_states."""
    index, kept = cut
    if kept is None:
        return before[index]
    entry = entries[index]
    if entry.kind == RAW:
        if kept == entry.nbytes:
            return before[index + 1]
        whole = kept // blk
        return blocks[index][whole - 1] if whole else before[index]
    return zlib.crc32(struct.pack("<I", entry.src) * (blk // 4), before[index])


class Split:
    """How fastboot sends one image to a device with the given max-download-size."""

    def __init__(self, path, max_download):
        self.path = Path(path)
        self.limit = min(max_download, RESPARSE_LIMIT)
        self.whole = self.path.stat().st_size <= max_download
        self._parts = None
        self.blk = None
        if not self.whole:
            blk, _length, entries = read_image(self.path)
            self.blk = blk
            self._parts = plan_parts(entries, blk, self.limit)

    def count(self):
        return 1 if self.whole else len(self._parts)


class ImageParts:
    """Part counts of one image for any split size. The image's headers are read once."""

    def __init__(self, path):
        self.path = Path(path)
        self.size = self.path.stat().st_size
        self._blk = None
        self._entries = None

    def _load(self):
        if self._entries is None:
            self._blk, _length, self._entries = read_image(self.path)

    def parts(self, max_download):
        self._load()
        return plan_parts(self._entries, self._blk, min(max_download, RESPARSE_LIMIT))

    def count(self, max_download):
        if self.size <= max_download:
            return 1
        return len(self.parts(max_download))

    def crcs_match(self, max_download, want, first_only=False):
        """True when the parts at this split size have the CRCs in want, in order (data-only
        CRC, see part_crc). first_only checks just the first part, which is quick to try
        at many split sizes."""
        parts = self.parts(max_download)
        if len(parts) != len(want):
            return False
        checked = parts[:1] if first_only else parts
        with open(self.path, "rb") as f:
            return all(part_crc(part, f, self._blk) == crc for part, crc in zip(checked, want))

    def sparse_bytes(self):
        """Bytes the image's chunks take as a sparse file, without the file header."""
        self._load()
        return sparse_size(self._entries, self._blk)


def read_sparse_list(text):
    """Parses sparsecrclist.txt: returns {name: (count, [crc, ...])}."""
    rows = {}
    for line in text.splitlines():
        tok = line.split()
        if not tok or tok[0] == LIST_HEADER:
            continue
        count = int(tok[1])
        crcs = [int(t, 0) for t in tok[2:]]
        if len(crcs) != count:
            raise ValueError("sparse CRC list has a bad line: " + tok[0])
        rows[tok[0]] = (count, crcs)
    return rows

