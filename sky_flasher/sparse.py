"""Split an image into parts the way fastboot does, and CRC32 each part.

fastboot re-splits an image that is larger than the device's max-download-size
(libsparse sparse_file_resparse). Each part is a sparse file, and the bootloader
checks each part against the CRC list in the ROM. This module follows the same
rules so that the CRC list can be rebuilt for this device's part sizes.
"""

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
RAW_READ = 1 << 20
RAW_BLOCK = 4096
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


def _part_chunks(part, f, blk, total_blocks):
    """Yields the bytes of one part as fastboot sends it (sparse format, no CRC chunk)."""
    nchunks = 0
    last = 0
    for entry in part:
        if entry.block > last:
            nchunks += 1
        nchunks += 1
        last = entry.block + _nblocks(entry, blk)
    if last < total_blocks:
        nchunks += 1

    yield struct.pack("<IHHHHIIII", SPARSE_MAGIC, 1, 0, FILE_HDR, CHUNK_HDR, blk, total_blocks, nchunks, 0)
    last = 0
    for entry in part:
        if entry.block > last:
            yield struct.pack("<HHII", TYPE_DONT_CARE, 0, entry.block - last, CHUNK_HDR)
        nb = _nblocks(entry, blk)
        if entry.kind == RAW:
            yield struct.pack("<HHII", TYPE_RAW, 0, nb, CHUNK_HDR + nb * blk)
            f.seek(entry.src)
            remaining = entry.nbytes
            while remaining:
                data = f.read(min(remaining, RAW_READ))
                if not data:
                    raise ValueError("image ends before its data")
                yield data
                remaining -= len(data)
            if nb * blk > entry.nbytes:
                yield b"\0" * (nb * blk - entry.nbytes)
        else:
            yield struct.pack("<HHII", TYPE_FILL, 0, nb, CHUNK_HDR + 4)
            yield struct.pack("<I", entry.src)
        last = entry.block + nb
    if last < total_blocks:
        yield struct.pack("<HHII", TYPE_DONT_CARE, 0, total_blocks - last, CHUNK_HDR)


class Split:
    """How fastboot sends one image to a device with the given max-download-size."""

    def __init__(self, path, max_download):
        self.path = Path(path)
        self.limit = min(max_download, RESPARSE_LIMIT)
        self.whole = self.path.stat().st_size <= max_download
        self._parts = None
        self.blk = None
        self.total_blocks = None
        if not self.whole:
            blk, length, entries = read_image(self.path)
            self.blk = blk
            self.total_blocks = (length + blk - 1) // blk
            self._parts = plan_parts(entries, blk, self.limit)

    def count(self):
        return 1 if self.whole else len(self._parts)

    def crcs(self):
        """CRC32 of each part as it is sent."""
        with open(self.path, "rb") as f:
            if self.whole:
                return [_crc_of(f)]
            out = []
            for part in self._parts:
                crc = 0
                for chunk in _part_chunks(part, f, self.blk, self.total_blocks):
                    crc = zlib.crc32(chunk, crc)
                out.append(crc)
            return out


def _crc_of(f):
    f.seek(0)
    crc = 0
    while True:
        data = f.read(RAW_READ)
        if not data:
            return crc
        crc = zlib.crc32(data, crc)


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


def format_sparse_list(rows):
    """Writes the same layout as sparsecrclist.txt. rows: [(name, [crc, ...]), ...]."""
    lines = [LIST_HEADER]
    for name, crcs in rows:
        lines.append(" ".join([name, str(len(crcs))] + ["0x%x" % c for c in crcs]))
    return "\n".join(lines) + "\n"
