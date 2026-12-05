"""Tests for the scripts of the Bedrock world, command-block and city skills.

`bdb.py` reads and writes the LevelDB database of a Bedrock world, so a mistake in it can damage a world.
These tests write small databases with the module's own writer, read them back, check the checksums, and damage a
file on purpose to see that the checks notice it. The scripts built on top of it (world inspection and
verification, command-block extraction, the tick scheduler, the palette library) run on small worlds that the tests
build themselves. Nothing here needs a game, and the fixtures are written for this project.

The editing helpers use numpy. Their tests are skipped when numpy is missing. Set BLOCKRAP_REQUIRE_NUMPY=1 to make
a missing numpy a failure instead (the CI job that installs numpy does this).
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import random
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from typing import Dict, List

from tests.quickfail import QuickFailureCase
from tests.scripthelp import no_bytecode

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
WORLD_SCRIPTS = SKILLS / "blockrap-bedrock-world" / "scripts"
COMMAND_SCRIPTS = SKILLS / "blockrap-bedrock-commandblocks" / "scripts"
CITY_SCRIPTS = SKILLS / "blockrap-bedrock-city" / "scripts"
SCRIPT_FOLDERS = (WORLD_SCRIPTS, COMMAND_SCRIPTS, CITY_SCRIPTS)
CACHES_EXISTED = [(folder / "__pycache__").exists() for folder in SCRIPT_FOLDERS]     # looked at once, before any test runs

try:
    import numpy
    HAS_NUMPY = True
except ImportError:  # the tests that need numpy are skipped
    numpy = None
    HAS_NUMPY = False
REQUIRE_NUMPY = os.environ.get("BLOCKRAP_REQUIRE_NUMPY") == "1"

# The scripts import the database module as `bdb`, and the standard library has a module with that name as well.
# While these tests run, the skill's module takes the name. setUpModule and tearDownModule put everything back.
bdb = world_blocks = inspect_world = verify_world_db = extract_command_blocks = None
wheel_scheduler = build_palette_library = helpers = None
_saved: Dict[str, object] = {}
_LOADED = ("bdb", "world_blocks", "inspect_world", "verify_world_db", "extract_command_blocks", "wheel_scheduler",
           "build_palette_library", "world_edit_helpers")


def load_script(folder: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, str(folder / (name + ".py")))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    with no_bytecode():
        spec.loader.exec_module(module)
    return module


def setUpModule() -> None:
    global bdb, world_blocks, inspect_world, verify_world_db, extract_command_blocks
    global wheel_scheduler, build_palette_library, helpers
    _saved["path"] = list(sys.path)
    _saved["modules"] = {name: sys.modules.pop(name, None) for name in _LOADED}
    bdb = load_script(WORLD_SCRIPTS, "bdb")
    world_blocks = load_script(WORLD_SCRIPTS, "world_blocks")
    inspect_world = load_script(WORLD_SCRIPTS, "inspect_world")
    verify_world_db = load_script(WORLD_SCRIPTS, "verify_world_db")
    extract_command_blocks = load_script(COMMAND_SCRIPTS, "extract_command_blocks")
    wheel_scheduler = load_script(COMMAND_SCRIPTS, "wheel_scheduler")
    build_palette_library = load_script(CITY_SCRIPTS, "build_palette_library")
    if HAS_NUMPY:
        helpers = load_script(WORLD_SCRIPTS, "world_edit_helpers")


def tearDownModule() -> None:
    sys.path[:] = _saved["path"]
    for name, module in _saved["modules"].items():
        if module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module


# --------------------------------------------------------------------------------------------------- fixtures
def put_op(key: bytes, value: bytes) -> bytes:
    return b"\x01" + bdb.enc_varint(len(key)) + key + bdb.enc_varint(len(value)) + value


def delete_op(key: bytes) -> bytes:
    return b"\x00" + bdb.enc_varint(len(key)) + key


def write_batch(seq: int, *ops: bytes) -> bytes:
    return struct.pack("<QI", seq, len(ops)) + b"".join(ops)


def palette_entry(name: str, **states) -> bytes:
    """The raw NBT of one palette entry, written the way the game writes it."""
    kinds = {k: ((3, v) if isinstance(v, int) else (8, v)) for k, v in states.items()}
    return bdb.w_root({"name": (8, name), "states": (10, kinds), "version": (3, 18153475)})


def pack_indices(idx: List[int], bits: int) -> bytes:
    per = 32 // bits
    words = []
    for start in range(0, 4096, per):
        word = 0
        for j, value in enumerate(idx[start:start + per]):
            word |= value << (j * bits)
        words.append(word)
    return struct.pack("<%dI" % len(words), *words)


def storage(idx: List[int], raws: List[bytes], bits: int) -> bytes:
    return bytes([bits << 1]) + pack_indices(idx, bits) + struct.pack("<i", len(raws)) + b"".join(raws)


def uniform_storage(raw: bytes) -> bytes:
    return bytes([0]) + raw


def subchunk(storages: List[bytes], version: int = 9, y: int = 0) -> bytes:
    head = bytes([version, len(storages)]) + (struct.pack("<b", y) if version == 9 else b"")
    return head + b"".join(storages)


def cell(x: int, y: int, z: int) -> int:
    """Where a block sits in the index list of a storage: x, then z, then y."""
    return (x * 16 + z) * 16 + y


def write_db(db_dir: Path, items: Dict[bytes, bytes]) -> None:
    db_dir.mkdir(parents=True, exist_ok=True)
    size, smallest, largest, nxt = bdb.write_table(str(db_dir / "000003.ldb"), sorted(items.items()))
    (db_dir / "000004.log").write_bytes(b"")
    bdb.write_manifest(str(db_dir / "MANIFEST-000002"), "leveldb.BytewiseComparator", 4, 5, nxt - 1,
                       [(0, 3, size, smallest, largest)])
    (db_dir / "CURRENT").write_text("MANIFEST-000002\n")


def run_quietly(func, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        result = func(*args)
    return result, out.getvalue()


class TempDirCase(QuickFailureCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


# ---------------------------------------------------------------------------------------- numbers and tables
class ChecksumTests(QuickFailureCase):
    def test_crc32c_matches_the_published_test_vectors(self):
        self.assertEqual(bdb.crc32c(b""), 0)
        self.assertEqual(bdb.crc32c(b"123456789"), 0xE3069283)
        self.assertEqual(bdb.crc32c(b"\x00" * 32), 0x8A9136AA)
        self.assertEqual(bdb.crc32c(b"\xff" * 32), 0x62A8AB43)
        self.assertEqual(bdb.crc32c(bytes(range(32))), 0x46DD794E)
        self.assertEqual(bdb.crc32c(bytes(range(31, -1, -1))), 0x113FDB5C)

    def test_crc32c_can_be_continued_from_a_earlier_value(self):
        self.assertEqual(bdb.crc32c(b"6789", bdb.crc32c(b"12345")), bdb.crc32c(b"123456789"))

    def test_the_stored_checksum_is_masked_the_leveldb_way(self):
        self.assertEqual(bdb.mask_crc(0), 0xA282EAD8)
        self.assertLessEqual(bdb.mask_crc(0xFFFFFFFF), 0xFFFFFFFF)

    def test_varints_round_trip(self):
        for value in (0, 1, 127, 128, 300, 16383, 16384, 2 ** 32 + 5, 2 ** 63):
            encoded = bdb.enc_varint(value)
            self.assertEqual(bdb.varint(encoded + b"tail", 0), (value, len(encoded)))
        self.assertEqual(bdb.enc_varint(300), bytes([0xAC, 0x02]))


class TableTests(TempDirCase):
    def items(self, count: int = 200):
        return [(b"key%04d" % i, (b"value-%d-" % i) * 7) for i in range(count)]

    def test_a_table_reads_back_what_was_written(self):
        path = str(self.dir / "000003.ldb")
        items = self.items()
        size, smallest, largest, nxt = bdb.write_table(path, items, block_size=512)
        self.assertEqual(os.path.getsize(path), size)
        self.assertEqual(nxt, 201)
        rows = list(bdb.read_ldb(path))
        self.assertEqual([(k, v) for k, _seq, _kind, v in rows], items)
        self.assertEqual([seq for _k, seq, _kind, _v in rows], list(range(1, 201)))
        self.assertTrue(all(kind == 1 for _k, _seq, kind, _v in rows))
        self.assertEqual(smallest[:-8], items[0][0])
        self.assertEqual(largest[:-8], items[-1][0])

    def test_the_check_counts_blocks_and_entries(self):
        path = str(self.dir / "t.ldb")
        bdb.write_table(path, self.items(), block_size=512)
        blocks, entries = bdb.verify_ldb(path)
        self.assertEqual(entries, 200)
        self.assertGreater(blocks, 1)

    def test_repetitive_values_are_stored_compressed_and_noise_is_stored_raw(self):
        rng = random.Random(5)
        repetitive = [(b"a%04d" % i, b"x" * 200) for i in range(40)]
        noise = [(b"n%04d" % i, bytes(rng.randrange(256) for _ in range(60))) for i in range(40)]
        for label, items, compressed in (("repetitive", repetitive, True), ("noise", noise, False)):
            with self.subTest(label):
                path = str(self.dir / (label + ".ldb"))
                bdb.write_table(path, items)
                stats: Dict[int, int] = {}
                self.assertEqual([(k, v) for k, _s, _t, v in bdb.read_ldb(path, stats)], items)
                self.assertEqual(4 in stats, compressed)

    def test_a_table_without_compression_reads_back(self):
        path = str(self.dir / "plain.ldb")
        bdb.write_table(path, self.items(30), ctype=0)
        stats: Dict[int, int] = {}
        self.assertEqual(len(list(bdb.read_ldb(path, stats))), 30)
        self.assertEqual(set(stats), {0})

    def test_items_must_arrive_in_key_order(self):
        with self.assertRaises(AssertionError):
            bdb.write_table(str(self.dir / "t.ldb"), [(b"b", b"1"), (b"a", b"2")])
        with self.assertRaises(AssertionError):
            bdb.write_table(str(self.dir / "t.ldb"), [(b"a", b"1"), (b"a", b"2")])

    def test_a_flipped_byte_is_caught_by_the_checksum_check(self):
        path = self.dir / "t.ldb"
        bdb.write_table(str(path), self.items(100), block_size=512, ctype=0)
        data = bytearray(path.read_bytes())
        data[10] ^= 0xFF
        path.write_bytes(bytes(data))
        with self.assertRaises(AssertionError) as caught:
            bdb.verify_ldb(str(path))
        self.assertIn("CRC", str(caught.exception))

    def test_the_footer_is_48_bytes_and_ends_with_the_leveldb_magic_number(self):
        # The magic number is written out by hand on purpose. If the writer and the reader ever changed it together,
        # the round trip tests would still pass, but a real game would refuse the table.
        path = self.dir / "t.ldb"
        bdb.write_table(str(path), self.items(20))
        data = path.read_bytes()
        self.assertEqual(data[-8:], bytes.fromhex("57fb808b247547db"))
        footer = data[-48:]
        handles, at = [], 0
        for _ in range(4):
            value, at = bdb.varint(footer, at)
            handles.append(value)
        self.assertEqual(footer[at:40], b"\x00" * (40 - at))         # two block handles, padded to 40 bytes
        meta_offset, meta_size, index_offset, index_size = handles
        self.assertLess(meta_offset, index_offset)
        self.assertLessEqual(index_offset + index_size + 5, len(data) - 48)   # a block is followed by a 5 byte trailer

    def test_a_damaged_footer_is_caught(self):
        path = self.dir / "t.ldb"
        bdb.write_table(str(path), self.items(20))
        data = bytearray(path.read_bytes())
        data[-1] ^= 0x01
        path.write_bytes(bytes(data))
        for check in (bdb.verify_ldb, lambda p: list(bdb.read_ldb(p))):
            with self.assertRaises(AssertionError) as caught:
                check(str(path))
            self.assertIn("magic", str(caught.exception))

    def test_every_compression_type_has_a_decoder_or_a_clear_error(self):
        self.assertEqual(bdb._decomp(b"abc", 0), b"abc")
        raw_deflate = zlib.compressobj(6, zlib.DEFLATED, -15)
        packed = raw_deflate.compress(b"hello") + raw_deflate.flush()
        self.assertEqual(bdb._decomp(packed, 4), b"hello")
        self.assertEqual(bdb._decomp(zlib.compress(b"hello"), 2), b"hello")
        self.assertEqual(bdb._decomp(packed, 2), b"hello")
        with self.assertRaises(ValueError):
            bdb._decomp(b"", 9)


class LogAndManifestTests(TempDirCase):
    def test_a_write_batch_is_parsed_into_puts_and_deletes(self):
        batch = write_batch(10, put_op(b"k", b"v"), delete_op(b"x"))
        self.assertEqual(list(bdb.parse_batch(batch)), [(10, 1, b"k", b"v"), (11, 0, b"x", None)])

    def test_log_records_are_read_back(self):
        path = self.dir / "000004.log"
        path.write_bytes(bdb._log_record(b"first") + bdb._log_record(b"second"))
        self.assertEqual(list(bdb.read_log_records(str(path))), [b"first", b"second"])

    def test_a_manifest_that_spans_several_log_blocks_reads_back(self):
        files = [(0, n, 1000 + n, b"a%06d" % n + b"\x01" + bytes(7), b"b%06d" % n + b"\x01" + bytes(7))
                 for n in range(3, 1203)]
        path = self.dir / "MANIFEST-000002"
        bdb.write_manifest(str(path), "leveldb.BytewiseComparator", 4, 1204, 5000, files)
        self.assertGreater(path.stat().st_size, 32768)
        state = bdb.read_manifest(str(path))
        self.assertEqual(sorted(state["files"]), [f[1] for f in files])
        self.assertEqual(state["files"][10], (0, 1010, files[7][3], files[7][4]))
        self.assertEqual((state["comparator"], state["log"], state["next"], state["last_seq"]),
                         ("leveldb.BytewiseComparator", 4, 1204, 5000))
        self.assertEqual(state["edits"], 1)

    def test_an_unknown_manifest_tag_is_refused(self):
        path = self.dir / "MANIFEST-000009"
        path.write_bytes(bdb._log_record(bdb.enc_varint(99)))
        with self.assertRaises(ValueError):
            bdb.read_manifest(str(path))


class DatabaseTests(TempDirCase):
    def build(self, log_batches=(), older_log=None) -> Path:
        db = self.dir / "db"
        db.mkdir()
        items = [(b"a", b"1"), (b"b", b"2"), (b"c", b"3")]
        size, smallest, largest, nxt = bdb.write_table(str(db / "000003.ldb"), items)
        bdb.write_manifest(str(db / "MANIFEST-000002"), "leveldb.BytewiseComparator", 4, 6, nxt - 1,
                           [(0, 3, size, smallest, largest)])
        (db / "CURRENT").write_text("MANIFEST-000002\n")
        (db / "000004.log").write_bytes(b"".join(bdb._log_record(b) for b in log_batches))
        if older_log is not None:
            (db / "000002.log").write_bytes(bdb._log_record(older_log))
        return db

    def test_the_table_alone_is_loaded(self):
        values, manifest = bdb.load_db(str(self.build()))
        self.assertEqual(values, {b"a": b"1", b"b": b"2", b"c": b"3"})
        self.assertEqual(manifest["log"], 4)

    def test_the_log_overrides_the_table_and_a_delete_removes_a_key(self):
        batch = write_batch(10, put_op(b"b", b"22"), delete_op(b"c"), put_op(b"d", b"4"))
        values, _ = bdb.load_db(str(self.build([batch])))
        self.assertEqual(values, {b"a": b"1", b"b": b"22", b"d": b"4"})

    def test_an_older_sequence_never_overrides_a_newer_one(self):
        stale = write_batch(1, delete_op(b"a"), put_op(b"c", b"STALE"))   # sequence 1 and 2: both older than the table's
        values, _ = bdb.load_db(str(self.build([stale])))
        self.assertEqual(values, {b"a": b"1", b"b": b"2", b"c": b"3"})

    def test_a_log_older_than_the_manifest_is_ignored(self):
        old = write_batch(50, put_op(b"a", b"OLD"))
        values, _ = bdb.load_db(str(self.build(older_log=old)))
        self.assertEqual(values[b"a"], b"1")

    def test_a_table_with_the_sst_name_is_found_too(self):
        db = self.build()
        os.rename(str(db / "000003.ldb"), str(db / "000003.sst"))
        values, _ = bdb.load_db(str(db))
        self.assertEqual(values[b"b"], b"2")

    def test_a_table_the_manifest_lists_but_the_folder_lacks_is_skipped(self):
        db = self.build()
        os.remove(str(db / "000003.ldb"))
        values, manifest = bdb.load_db(str(db))
        self.assertEqual(values, {})
        self.assertEqual(sorted(manifest["files"]), [3])


# ------------------------------------------------------------------------------------- NBT, keys and subchunks
class NbtTests(QuickFailureCase):
    SAMPLE = {
        "byte": (1, 200), "short": (2, -2), "int": (3, -70000), "long": (4, 2 ** 40), "float": (5, 0.5),
        "double": (6, -2.25), "text": (8, "blöck ✓"), "numbers": (9, (3, [1, 2, 3])),
        "names": (9, (8, ["a", "b"])),
        "inner": (10, {"x": (3, 1), "deep": (10, {"y": (8, "z")})}),
        "objects": (9, (10, [{"id": (8, "Chest")}, {"id": (8, "Sign")}])),
    }

    def test_the_writer_produces_the_documented_bytes(self):
        data = bdb.w_root({"a": (3, 1)}, "r")
        self.assertEqual(data, b"\x0a" + b"\x01\x00r" + b"\x03" + b"\x01\x00a" + b"\x01\x00\x00\x00" + b"\x00")

    def test_a_document_reads_back_as_written(self):
        name, value = bdb.NBTReader(bdb.w_root(self.SAMPLE, "root")).root()
        self.assertEqual(name, "root")
        self.assertEqual(value["byte"], 200)
        self.assertEqual((value["short"], value["int"], value["long"]), (-2, -70000, 2 ** 40))
        self.assertEqual((value["float"], value["double"]), (0.5, -2.25))
        self.assertEqual(value["text"], "blöck ✓")
        self.assertEqual((value["numbers"], value["names"]), ([1, 2, 3], ["a", "b"]))
        self.assertEqual(value["inner"], {"x": 1, "deep": {"y": "z"}})
        self.assertEqual(value["objects"], [{"id": "Chest"}, {"id": "Sign"}])

    def test_typed_reading_keeps_the_tag_types(self):
        reader = bdb.NBTReader(bdb.w_root(self.SAMPLE))
        tag = reader.u8()
        reader.s()
        typed = reader.typed_payload(tag)
        self.assertEqual(typed["int"], (3, -70000))
        self.assertEqual(typed["numbers"], (9, (3, [1, 2, 3])))
        self.assertEqual(typed["inner"], (10, {"x": (3, 1), "deep": (10, {"y": (8, "z")})}))

    def test_consecutive_documents_are_split(self):
        data = bdb.w_root({"id": (8, "A")}) + bdb.w_root({"id": (8, "B")}) + bdb.w_root({"id": (8, "C")})
        self.assertEqual([d["id"] for d in bdb.parse_nbt_list(data)], ["A", "B", "C"])
        self.assertEqual(bdb.parse_nbt_list(b""), [])

    def test_unknown_tags_are_refused_on_both_sides(self):
        with self.assertRaises(ValueError):
            bdb.NBTReader(bytes([13, 0, 0])).root()
        with self.assertRaises(ValueError):
            bdb.w_payload(7, b"x")


class KeyTests(QuickFailureCase):
    def test_keys_are_built_the_way_the_game_builds_them(self):
        self.assertEqual(bdb.make_key(1, -2, 0, 47, 3), struct.pack("<ii", 1, -2) + b"\x2f\x03")
        self.assertEqual(bdb.make_key(1, -2, 2, 47, -4), struct.pack("<iii", 1, -2, 2) + b"\x2f\xfc")
        self.assertEqual(bdb.make_key(7, 8, 0, 44), struct.pack("<ii", 7, 8) + b"\x2c")

    def test_chunk_keys_round_trip(self):
        for x, z in ((0, 0), (5, -7), (-1, 1), (2 ** 20, -2 ** 20)):
            for dim in (0, 1, 2):
                for tag in (43, 44, 49, 54, 118):
                    self.assertEqual(bdb.parse_key(bdb.make_key(x, z, dim, tag)), (x, z, dim, tag, None))
                for sub in (-4, 0, 7, 19):
                    self.assertEqual(bdb.parse_key(bdb.make_key(x, z, dim, 47, sub)), (x, z, dim, 47, sub))

    def test_keys_that_are_not_chunk_keys_are_not_parsed(self):
        for key in (b"~local_player", b"BiomeData", b"scoreboard", b"AutonomousEntities", b"mobevents",
                    b"LevelChunkMetaDataDictionary", b"digp" + bytes(8)):
            with self.subTest(key=key):
                self.assertIsNone(bdb.parse_key(key))
        self.assertIsNone(bdb.parse_key(bdb.make_key(1, 2, 0, 49) + b"\x00"), "only sub-chunks carry a y index")
        self.assertIsNone(bdb.parse_key(bdb.make_key(1, 2, 0, 47)), "a sub-chunk key needs its y index")

    def test_tag_names(self):
        self.assertEqual((bdb.TAG_NAMES[47], bdb.TAG_NAMES[49], bdb.TAG_NAMES[43]), ("SubChunk", "BlockEntity", "Data3D"))


class SubChunkTests(QuickFailureCase):
    def test_a_two_state_storage_is_read_with_x_then_z_then_y(self):
        air, stone = palette_entry("minecraft:air"), palette_entry("minecraft:stone")
        idx = [0] * 4096
        idx[cell(3, 5, 7)] = 1
        sc = bdb.SubChunk(subchunk([storage(idx, [air, stone], 1)], y=-4))
        self.assertEqual((sc.version, sc.yidx), (9, -4))
        self.assertEqual(bdb.pal_name(sc.block_at(3, 5, 7)), "minecraft:stone")
        self.assertEqual(bdb.pal_name(sc.block_at(3, 7, 5)), "minecraft:air", "y and z are not interchangeable")
        self.assertEqual(bdb.pal_name(sc.block_at(7, 5, 3)), "minecraft:air", "x and z are not interchangeable")
        self.assertEqual(sc.storages[0]["rawpal"], [air, stone])

    def test_every_bit_width_the_game_uses_is_decoded(self):
        rng = random.Random(3)
        for bits in (1, 2, 3, 4, 5, 6, 8, 16):
            kinds = min(1 << bits, 40)
            raws = [palette_entry("minecraft:b%d" % i) for i in range(kinds)]
            idx = [rng.randrange(kinds) for _ in range(4096)]
            sc = bdb.SubChunk(subchunk([storage(idx, raws, bits)]))
            self.assertEqual(sc.storages[0]["bits"], bits)
            for x, y, z in ((0, 0, 0), (15, 15, 15), (1, 2, 3), (9, 4, 12), (15, 0, 8), (0, 15, 7)):
                with self.subTest(bits=bits, at=(x, y, z)):
                    self.assertEqual(sc.block_at(x, y, z)["name"], "minecraft:b%d" % idx[cell(x, y, z)])
            self.assertEqual(sc.storages[0]["idx"], idx)

    def test_a_uniform_storage_has_one_palette_entry_and_no_index_list(self):
        sc = bdb.SubChunk(subchunk([uniform_storage(palette_entry("minecraft:stone"))], y=2))
        self.assertIsNone(sc.storages[0]["idx"])
        self.assertEqual(bdb.pal_name(sc.block_at(0, 0, 0)), "minecraft:stone")
        self.assertEqual(bdb.pal_name(sc.block_at(15, 15, 15)), "minecraft:stone")

    def test_a_second_layer_and_trailing_bytes_are_kept_apart(self):
        air, water = palette_entry("minecraft:air"), palette_entry("minecraft:water")
        first = uniform_storage(air)
        second = uniform_storage(water)
        data = subchunk([first, second]) + b"TAIL"
        sc = bdb.SubChunk(data)
        self.assertEqual(len(sc.storages), 2)
        self.assertEqual(bdb.pal_name(sc.block_at(1, 1, 1, layer=1)), "minecraft:water")
        self.assertEqual(sc.tail, b"TAIL")
        self.assertEqual(sc.hdr_end, 3)
        self.assertEqual(sc.ranges, [(3, 3 + len(first)), (3 + len(first), 3 + len(first) + len(second))])

    def test_older_subchunk_versions_are_read(self):
        stone = uniform_storage(palette_entry("minecraft:stone"))
        v8 = bdb.SubChunk(subchunk([stone], version=8))
        self.assertIsNone(v8.yidx)
        self.assertEqual(bdb.pal_name(v8.block_at(0, 0, 0)), "minecraft:stone")
        v1 = bdb.SubChunk(bytes([1]) + stone)
        self.assertEqual(bdb.pal_name(v1.block_at(2, 2, 2)), "minecraft:stone")

    def test_an_unknown_subchunk_version_is_refused(self):
        with self.assertRaises(ValueError):
            bdb.SubChunk(bytes([7, 1, 0]))


# ------------------------------------------------------------------------------------ scripts on small worlds
AIR = None
STONE = None


def sample_items() -> Dict[bytes, bytes]:
    air, stone = palette_entry("minecraft:air"), palette_entry("minecraft:stone")
    idx = [0] * 4096
    idx[cell(3, 5, 7)] = 1
    return {
        bdb.make_key(0, 0, 0, 47, 0): subchunk([storage(idx, [air, stone], 1)], y=0),
        bdb.make_key(0, 0, 0, 44): b"\x2a",
        bdb.make_key(-1, 0, 0, 47, 4): subchunk([uniform_storage(stone)], y=4),
        bdb.make_key(0, 0, 1, 47, 0): subchunk([uniform_storage(air)], y=0),
        b"~local_player": b"player-data",
        b"scoreboard": b"sb",
    }


class WorldBlocksTests(QuickFailureCase):
    def test_blocks_are_found_by_world_coordinates_also_when_they_are_negative(self):
        world = world_blocks.World(sample_items())
        self.assertEqual(world.name(0, 3, 5, 7), "stone")
        self.assertEqual(world.name(0, 3, 6, 7), "air")
        self.assertEqual(world.name(0, -1, 70, 3), "stone")      # chunk -1, y 70 is sub-chunk 4
        self.assertEqual(world.name(0, -16, 64, 0), "stone")
        self.assertIsNone(world.name(0, -17, 70, 0), "chunk -2 does not exist")
        self.assertEqual(world.name(1, 0, 0, 0), "air")
        self.assertEqual(world.states(0, 3, 5, 7), {})
        self.assertEqual(world.block(0, 3, 5, 7, layer=1), {"name": "minecraft:air"})


class WorldScriptTests(TempDirCase):
    def make_world(self, items: Dict[bytes, bytes], name: str = "world") -> Path:
        world = self.dir / name
        write_db(world / "db", items)
        return world

    def test_inspect_world_counts_keys_and_command_blocks(self):
        items = sample_items()
        items[bdb.make_key(0, 0, 0, 49)] = bdb.w_root({"id": (8, "CommandBlock"), "x": (3, 1), "y": (3, 5), "z": (3, 1)}) + \
            bdb.w_root({"id": (8, "Chest"), "x": (3, 2), "y": (3, 5), "z": (3, 2)})
        level = bdb.w_root({"LevelName": (8, "Test world"), "GameType": (3, 1)})
        world = self.make_world(items)
        (world / "level.dat").write_bytes(struct.pack("<ii", 10, len(level)) + level)
        _, out = run_quietly(inspect_world.main, str(world))
        self.assertIn("keys: 7 | tables: 1", out)
        self.assertIn("chunk columns per dimension: {0: 2, 1: 1}", out)
        self.assertIn("command blocks: 1", out)
        self.assertIn("'CommandBlock'", out)
        self.assertIn("scoreboard", out)
        self.assertIn("Test world", out)

    def test_verify_world_db_accepts_a_good_world_and_lists_differences_from_a_baseline(self):
        items = sample_items()
        good = self.make_world(items, "good")
        _, out = run_quietly(verify_world_db.main, str(good))
        self.assertIn("CRC+order OK", out)
        self.assertIn("subchunks decoded 3 | failures 0", out)
        changed = dict(items)
        changed[bdb.make_key(0, 0, 1, 47, 0)] = subchunk([uniform_storage(palette_entry("minecraft:stone"))], y=0)
        del changed[b"~local_player"]
        changed[b"extra"] = b"new"
        other = self.make_world(changed, "changed")
        _, out = run_quietly(verify_world_db.main, str(other), str(good))
        self.assertIn("('dim1 SubChunk', 'changed')", out)
        self.assertIn("removed", out)
        self.assertIn("added", out)

    def test_verify_world_db_reports_a_subchunk_that_does_not_decode(self):
        items = sample_items()
        items[bdb.make_key(5, 5, 0, 47, 1)] = bytes([7, 1, 0])
        _, out = run_quietly(verify_world_db.main, str(self.make_world(items)))
        self.assertIn("subchunk decode failure", out)
        self.assertIn("failures 1", out)

    def test_the_palette_library_keeps_the_exact_bytes_and_is_plain_json(self):
        world = self.make_world(sample_items())
        out_path = self.dir / "palette_lib.json"
        run_quietly(build_palette_library.main, str(world), str(out_path))
        data = json.loads(out_path.read_text(encoding="utf-8"))
        by_name = {e["name"]: e for e in data["entries"]}
        self.assertEqual(sorted(by_name), ["minecraft:air", "minecraft:stone"])
        self.assertEqual(bytes.fromhex(by_name["minecraft:stone"]["raw_hex"]), palette_entry("minecraft:stone"))
        self.assertEqual(by_name["minecraft:stone"]["states"], {})

    def test_extract_command_blocks_rebuilds_chains_and_classifies_the_heads(self):
        names = ["air", "repeating_command_block", "chain_command_block", "command_block", "redstone_block"]

        def entry(block, facing=0):
            states = {} if block in ("air", "redstone_block") else {"conditional_bit": 0, "facing_direction": facing}
            return palette_entry("minecraft:" + block, **states)

        blocks = {  # position -> (block, facing)
            (1, 5, 1): ("repeating_command_block", 5), (2, 5, 1): ("chain_command_block", 5),
            (3, 5, 1): ("chain_command_block", 1),      # a chain of two behind one repeating head
            (1, 5, 5): ("repeating_command_block", 2), (1, 6, 5): ("redstone_block", 0),   # powered for good
            (8, 5, 8): ("command_block", 0),             # impulse that is always active
            (12, 5, 12): ("chain_command_block", 1),     # a chain block that no head points at
        }
        raws, indexes, idx = [entry("air")], {("air", 0): 0}, [0] * 4096
        for (x, y, z), (block, facing) in blocks.items():
            if (block, facing) not in indexes:
                indexes[(block, facing)] = len(raws)
                raws.append(entry(block, facing))
            idx[cell(x, y, z)] = indexes[(block, facing)]

        def tile(x, y, z, auto, command):
            return bdb.w_root({"id": (8, "CommandBlock"), "x": (3, x), "y": (3, y), "z": (3, z), "auto": (1, auto),
                               "TickDelay": (3, 0), "Command": (8, command), "CustomName": (8, ""),
                               "ExecuteOnFirstTick": (1, 0)})

        entities = b"".join([tile(1, 5, 1, 1, "say head"), tile(2, 5, 1, 0, "say b"), tile(3, 5, 1, 0, "say c"),
                             tile(1, 5, 5, 0, "say static"), tile(8, 5, 8, 1, "say impulse"),
                             tile(12, 5, 12, 0, "say orphan")])
        items = {bdb.make_key(0, 0, 0, 47, 0): subchunk([storage(idx, raws, 3)]),
                 bdb.make_key(0, 0, 0, 49): entities}
        world = self.make_world(items)
        out_path = self.dir / "cb.json"
        run_quietly(extract_command_blocks.main, str(world), str(out_path))
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(data["summary"]["total"], 6)
        self.assertEqual(data["summary"]["heads"], 3)
        self.assertEqual(data["summary"]["chain_blocks"], 2)
        self.assertEqual(data["summary"]["orphan_chain_blocks"], 1)
        self.assertEqual(data["summary"]["classes"],
                         {"continuous": 1, "continuous-static-powered": 1, "impulse-always-on": 1})
        first = data["heads"][0]
        self.assertEqual((first["head"]["x"], first["head"]["cmd"]), (1, "say head"))
        self.assertEqual([(r["x"], r["y"], r["z"]) for r in first["chain"]], [(2, 5, 1), (3, 5, 1)])
        self.assertEqual(names[1], "repeating_command_block")


class WheelSchedulerTests(TempDirCase):
    def run_jobs(self, jobs, **kwargs):
        jobs_path = self.dir / "jobs.json"
        jobs_path.write_text(json.dumps(jobs), encoding="utf-8")
        out = self.dir / "out"
        _, text = run_quietly(wheel_scheduler.main, str(jobs_path), str(out), *kwargs.get("extra", ()))
        return out, text

    def read(self, out: Path, name: str) -> str:
        return (out / "cb" / name).read_text(encoding="utf-8")

    def test_five_jobs_every_five_ticks_share_the_wheel_evenly(self):
        jobs = [{"fn": "cb/h%03d" % i, "x": 10 + i, "y": 64, "z": 3, "gate": "air", "interval": 5} for i in range(5)]
        out, text = self.run_jobs(jobs)
        for k in range(20):
            lines = [l for l in self.read(out, "s%02d.mcfunction" % k).splitlines() if not l.startswith("#")]
            self.assertEqual(len(lines), 1, "slot %d" % k)
        self.assertIn("slots balanced: [3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3]", text)
        self.assertIn("function cb/h000", self.read(out, "s00.mcfunction"))

    def test_the_gate_uses_the_centre_of_the_block_also_for_negative_coordinates(self):
        jobs = [{"fn": "cb/neg", "x": -5, "y": -60, "z": -1, "gate": "stone", "interval": 20},
                {"fn": "cb/pos", "x": 10, "y": 64, "z": 7, "interval": 20}]
        out, _ = self.run_jobs(jobs)
        every_slot = "\n".join(self.read(out, "s%02d.mcfunction" % k) for k in range(20))
        self.assertIn("execute positioned -4.5 -59.5 -0.5 if block ~ ~ ~ stone run function cb/neg", every_slot)
        self.assertIn("execute positioned 10.5 64.5 7.5 if block ~ ~ ~ air run function cb/pos", every_slot)
        self.assertNotIn("-5.5", every_slot)

    def test_a_job_with_interval_one_runs_every_tick_and_the_tick_function_calls_everything(self):
        out, _ = self.run_jobs([{"fn": "cb/fast", "x": 1, "y": 2, "z": 3, "interval": 1}])
        self.assertIn("run function cb/fast", self.read(out, "s_every.mcfunction"))
        tick = self.read(out, "tick.mcfunction").splitlines()
        self.assertIn("function cb/s_every", tick)
        for k in range(20):
            self.assertIn("execute if score wheel cbx matches %d run function cb/s%02d" % (k, k), tick)
        self.assertEqual(json.loads((out / "tick.json").read_text(encoding="utf-8")), {"values": ["cb/tick"]})

    def test_an_interval_that_does_not_divide_twenty_is_refused(self):
        with self.assertRaises(AssertionError):
            self.run_jobs([{"fn": "cb/x", "x": 0, "y": 0, "z": 0, "interval": 3}])

    def test_jobs_in_a_cell_run_only_while_a_player_is_near(self):
        jobs = [{"fn": "cb/a", "x": 100, "y": 64, "z": 200, "cell": "plot"},
                {"fn": "cb/b", "x": 110, "y": 64, "z": 210, "cell": "plot"}]
        out, text = self.run_jobs(jobs)
        cell_file = self.read(out, "z000.mcfunction")
        self.assertIn("run function cb/a", cell_file)
        self.assertIn("run function cb/b", cell_file)
        slots = "\n".join(self.read(out, "s%02d.mcfunction" % k) for k in range(20))
        self.assertIn("execute if entity @a[x=88,y=-64,z=188,dx=35,dy=400,dz=35] run function cb/z000", slots)
        self.assertIn("cells: 1", text)

    def test_the_objective_name_can_be_chosen_and_the_files_use_unix_line_endings(self):
        out, _ = self.run_jobs([{"fn": "cb/x", "x": 0, "y": 0, "z": 0, "interval": 5}], extra=("mine",))
        self.assertIn("scoreboard objectives add mine dummy", self.read(out, "join.mcfunction"))
        self.assertIn("scoreboard players add wheel mine 1", self.read(out, "tick.mcfunction"))
        for path in (out / "cb").iterdir():
            self.assertNotIn(b"\r", path.read_bytes(), path.name)


# ----------------------------------------------------------------------------------------- editing helpers
class NoCacheFolderTests(QuickFailureCase):
    def test_loading_the_scripts_leaves_no_cache_folder_in_the_skills(self):
        # A cache folder inside skills/ fails the skill checks, and it would be published with the skill. This test
        # looks at the folders directly, so it does not depend on which test runs before the skill check.
        for folder, existed in zip(SCRIPT_FOLDERS, CACHES_EXISTED):
            with self.subTest(folder=folder.parent.name):
                self.assertTrue(existed or not (folder / "__pycache__").exists(),
                                "loading the scripts created a cache folder in " + str(folder))


class NumpyAvailabilityTests(QuickFailureCase):
    def test_numpy_is_installed_when_the_job_requires_it(self):
        if REQUIRE_NUMPY:
            self.assertTrue(HAS_NUMPY, "BLOCKRAP_REQUIRE_NUMPY=1 but numpy cannot be imported")


@unittest.skipUnless(HAS_NUMPY, "numpy is not installed")
class EditHelperTests(TempDirCase):
    def test_the_number_of_bits_follows_the_widths_the_game_uses(self):
        expected = {1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 8: 3, 9: 4, 16: 4, 17: 5, 32: 5, 33: 6, 64: 6, 65: 8, 256: 8,
                    257: 16, 65536: 16}
        for count, bits in expected.items():
            self.assertEqual(helpers.allowed_bits(count), bits, count)
        self.assertIsNone(helpers.allowed_bits(65537))

    def test_encode_storage_matches_an_independent_packer(self):
        rng = random.Random(9)
        for kinds in (2, 3, 5, 9, 17, 40, 70, 300):
            raws = [palette_entry("minecraft:b%d" % i) for i in range(kinds)]
            idx = [rng.randrange(kinds) for _ in range(4096)]
            bits = helpers.allowed_bits(kinds)
            with self.subTest(kinds=kinds):
                self.assertEqual(helpers.encode_storage(idx, raws), storage(idx, raws, bits))

    def test_a_subchunk_survives_encoding_and_decoding_for_every_palette_size(self):
        rng = random.Random(11)
        for kinds in (1, 2, 5, 9, 17, 40, 70, 300):
            raws = [palette_entry("minecraft:b%d" % i) for i in range(kinds)]
            blocks = numpy.array([rng.randrange(kinds) for _ in range(4096)], dtype=numpy.int64).reshape(16, 16, 16)
            sc = bdb.SubChunk(helpers.encode_subchunk(blocks, 3, raws))   # blocks are indexed [x][y][z]
            self.assertEqual(sc.yidx, 3)
            with self.subTest(kinds=kinds):
                for x in range(16):
                    for y in range(0, 16, 3):
                        for z in range(0, 16, 5):
                            self.assertEqual(sc.block_at(x, y, z)["name"], "minecraft:b%d" % blocks[x][y][z])

    def test_editing_a_subchunk_changes_only_what_was_asked(self):
        air, stone, glass = (palette_entry("minecraft:" + n) for n in ("air", "stone", "glass"))
        idx = [0] * 4096
        idx[cell(1, 3, 2)] = 1
        water = uniform_storage(palette_entry("minecraft:water"))
        raw = subchunk([storage(idx, [air, stone], 1), water], y=2) + b"TAIL"
        new = helpers.edit_subchunk_blocks(raw, {(4, 9, 11): glass, (1, 3, 2): air})
        sc = bdb.SubChunk(new)
        self.assertEqual(sc.block_at(4, 9, 11)["name"], "minecraft:glass")
        self.assertEqual(sc.block_at(1, 3, 2)["name"], "minecraft:air")
        names = {sc.block_at(x, y, z)["name"] for x in range(16) for y in range(16) for z in range(16)}
        self.assertEqual(names, {"minecraft:air", "minecraft:glass"})
        self.assertEqual([p["name"] for p in sc.storages[0]["pal"]], ["minecraft:air", "minecraft:glass"])
        self.assertEqual(new[:3], raw[:3], "the header is untouched")
        self.assertTrue(new.endswith(water + b"TAIL"), "the water layer and the tail are untouched")

    def test_block_entities_that_stay_are_copied_byte_for_byte(self):
        chest = bdb.w_root({"id": (8, "Chest"), "x": (3, 1), "y": (3, 2), "z": (3, 3)})
        command = bdb.w_root({"id": (8, "CommandBlock"), "x": (3, 4), "y": (3, 5), "z": (3, 6)})
        sign = bdb.w_root({"id": (8, "Sign"), "x": (3, 7), "y": (3, 8), "z": (3, 9)})
        data = chest + command + sign
        self.assertEqual([raw for raw, _ in helpers.split_entities(data)], [chest, command, sign])
        kept = helpers.drop_block_entities(data, lambda c: c.get("id") == "CommandBlock")
        self.assertEqual(kept, chest + sign)
        self.assertEqual(helpers.drop_block_entities(data, lambda c: False), data)

    def test_the_heightmap_is_z_major_and_holds_the_top_block_plus_one(self):
        column = numpy.zeros((16, 256, 16), dtype=numpy.int64)    # [x][y][z]
        column[3][10][5] = 1
        column[3][200][5] = 7
        column[0][0][0] = 1
        heights = struct.unpack("<256H", helpers.heightmap_bytes(column))
        self.assertEqual(heights[5 * 16 + 3], 201)
        self.assertEqual(heights[0], 1)
        self.assertEqual(sum(1 for h in heights if h), 2)
        self.assertEqual(heights[3 * 16 + 5], 0, "x and z are not interchangeable")

    def test_the_heightmap_follows_the_height_of_the_column_it_is_given(self):
        column = numpy.zeros((16, 128, 16), dtype=numpy.int64)    # a Nether-sized column
        column[2][100][4] = 1
        heights = struct.unpack("<256H", helpers.heightmap_bytes(column))
        self.assertEqual(heights[4 * 16 + 2], 101)

    def test_the_end_column_values_carry_the_expected_keys(self):
        heightmap = helpers.heightmap_bytes(numpy.zeros((16, 256, 16), dtype=numpy.int64))
        values = helpers.end_column_values(heightmap, b"hash8byt")
        self.assertEqual(sorted(values), [43, 44, 54, 63, 64, 65])
        self.assertEqual(values[43], heightmap + helpers.END_BIOME_TAIL)
        self.assertEqual(len(helpers.END_BIOME_TAIL), 32)
        self.assertEqual(values[44], b"\x2a")
        self.assertEqual(values[54], struct.pack("<i", 2))
        self.assertEqual(values[63], b"hash8byt")

    def test_an_objective_is_added_once_and_the_rest_of_the_scoreboard_is_kept(self):
        old = {"Criteria": (8, "dummy"), "DisplayName": (8, "old"), "Name": (8, "old"), "Scores": (9, (0, []))}
        scoreboard = bdb.w_root({"DisplayObjectives": (9, (10, [])), "Objectives": (9, (10, [old]))})
        new, added = helpers.add_objective(scoreboard, "cbx")
        self.assertTrue(added)
        objectives = bdb.NBTReader(new).root()[1]["Objectives"]
        self.assertEqual([o["Name"] for o in objectives], ["old", "cbx"])
        self.assertEqual((objectives[1]["Criteria"], objectives[1]["DisplayName"], objectives[1]["Scores"]),
                         ("dummy", "cbx", []))
        again, added_again = helpers.add_objective(new, "cbx")
        self.assertFalse(added_again)
        self.assertEqual(again, new)
        named, _ = helpers.add_objective(scoreboard, "cbx", display="Shown")
        self.assertEqual(bdb.NBTReader(named).root()[1]["Objectives"][1]["DisplayName"], "Shown")

    def test_the_end_podium_has_twenty_portal_cells_around_a_bedrock_pillar(self):
        roles = helpers.podium_roles(0, 60, 0)
        portal = [pos for pos, role in roles.items() if role == "end_portal"]
        self.assertEqual(len(portal), 20)
        self.assertTrue(all(y == 60 for _x, y, _z in portal))
        self.assertEqual(roles[(0, 60, 0)], "bedrock")
        self.assertEqual([roles[(0, 60 + i, 0)] for i in (1, 2, 3)], ["bedrock"] * 3)
        torches = {pos: role for pos, role in roles.items() if role.startswith("torch_")}
        self.assertEqual(sorted(torches.values()), ["torch_attached_east", "torch_attached_north",
                                                    "torch_attached_south", "torch_attached_west"])
        self.assertTrue(all(y == 62 for _x, y, _z in torches))

    def test_a_fresh_database_written_by_the_helper_reads_back_and_passes_the_check(self):
        db_dir = self.dir / "db"
        db_dir.mkdir()
        (db_dir / "OLD.txt").write_text("stale", encoding="utf-8")
        items = sample_items()
        size = helpers.write_world_db(str(db_dir), items)
        self.assertGreater(size, 0)
        values, manifest = bdb.load_db(str(db_dir))
        self.assertEqual(values, items)
        self.assertEqual(sorted(manifest["files"]), [3])
        blocks, entries = bdb.verify_ldb(str(db_dir / "000003.ldb"))
        self.assertEqual(entries, len(items))
        self.assertFalse((db_dir / "OLD.txt").exists(), "the helper writes a fresh database and removes the old files")


if __name__ == "__main__":
    unittest.main()
