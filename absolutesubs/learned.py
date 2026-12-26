"""What has been learned of the voice lines, kept in a file. Learning them takes half a minute of a weak processor's time
and thousands of small reads just while the game is starting: from the second start on this file is read instead."""
import json
import mmap
import os
import struct
import zlib

import numpy as np

from .native import Bank

KIND = 1                         # another number whenever something else is kept, or it is made in another way
HEAD = struct.Struct("<8sIII")   # what this file is, the size of the list at its beginning, that list's checksum and the rest's
MARK = b"AbSubs\0\0"


def _round(n):
    return (n + 63) // 64 * 64


def save(path, of, parts):
    """of: what it depends on, to be compared by load(); parts: {name: a bank, or whole numbers}"""
    plan, pieces, at = {}, [], 0
    try:
        for name, part in parts.items():
            bank = isinstance(part, Bank)
            plan[name] = [at, [part.n, part.lx, part.size, part.half] if bank else list(part.shape)]
            for piece in part.made() if bank else [np.ascontiguousarray(part, dtype=np.int32).reshape(-1)]:
                piece = memoryview(piece).cast("B")
                pieces.append((at, piece))
                at += len(piece)
            at = _round(at)
        table, check, end = json.dumps([KIND, of, plan, at]).encode(), 0, 0
        first = _round(HEAD.size + len(table))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "wb") as fh:
            fh.seek(first)
            for at, piece in pieces + [(at, b"")]:
                gap = bytes(at - end)
                check, end = zlib.crc32(piece, zlib.crc32(gap, check)), at + len(piece)
                fh.write(gap)
                fh.write(piece)
            fh.seek(0)
            fh.write(HEAD.pack(MARK, len(table), zlib.crc32(table), check) + table)
        os.replace(path + ".new", path)
    except Exception as e:           # a full disk, or no memory left: then the lines are learned again next time
        print(f"   (couldn't keep what has been learned: {e!r})")
        try:
            os.remove(path + ".new")
        except OSError:
            pass


def load(path, of, copy=False):
    """{name: part} as it was saved, or None if there is nothing, or something else has been learned since (a game update,
    another voice language). copy: into memory, so that the file can be written anew."""
    try:
        with open(path, "rb") as fh:
            data = fh.read() if copy else mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
        mark, size, table_check, check = HEAD.unpack_from(data)
        table, first = data[HEAD.size:HEAD.size + size], _round(HEAD.size + size)
        if mark != MARK or zlib.crc32(table) != table_check:
            return None
        kind, was, plan, end = json.loads(table)
        if kind != KIND or was != json.loads(json.dumps(of)) or len(data) != first + end:
            return None
        whole = np.frombuffer(data, dtype=np.uint8, offset=first)
        if zlib.crc32(whole) != check:
            return None
        out = {}
        for name, (at, shape) in plan.items():
            if len(shape) == 4:
                out[name] = Bank(*shape, made=whole[at:])
            else:
                out[name] = whole[at:at + 4 * int(np.prod(shape))].view(np.int32).reshape(shape)
        return out
    except Exception:                # whatever is wrong with it: the lines can be learned again
        return None
