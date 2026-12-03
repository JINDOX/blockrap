# Bedrock world format notes (verified on a 1.26-era world, storage version 10)

## Files
- `level.dat`: 8-byte header `<i32 storageVersion(10), i32 length>` + little-endian NBT root compound. Round-trips byte-identically through
  `typed_payload()` -> `w_root()` (test this before editing). Useful keys: `sendcommandfeedback`, `commandblockoutput`, `functioncommandlimit`
  (10000 = max commands a function run may execute), `maxcommandchainlength`, `randomtickspeed`, `serverChunkTickRange`, `experiments`, `LevelName`.
- `levelname.txt`, `world_behavior_packs.json`, `world_resource_packs.json`, `behavior_packs/`, `resource_packs/`, `db/`.
- `db/`: `CURRENT` -> `MANIFEST-nnnnnn`, `*.ldb` tables, `*.log` write-ahead log.

## LevelDB details that mattered
- Table: data blocks (4 KB target, restart interval 16) each followed by `type:u8` (0 none, 1 snappy, 2 zlib, 4 raw-deflate) and masked CRC32C of
  (block bytes + type). Index block restart interval 1, entries = last key of block -> (offset,size) varints. Empty metaindex block. Footer 48 bytes:
  metaindex handle, index handle, padding to 40, magic `0xdb4775248b80fb57` (LE).
- Internal key = user key + `(sequence<<8 | type)` u64 LE, type 1 = value, 0 = deletion. Ordering: user key ascending (bytewise), sequence descending.
- Manifest = log-format records of VersionEdit: tag1 comparator `leveldb.BytewiseComparator`, 2 log number, 3 next file number, 4 last sequence,
  7 new file (level, number, size, smallest, largest). A single record fits in one 32 KB log block.
- Log record: `crc32c(masked) u32, length u16, type u8 (1 full,2 first,3 middle,4 last)`; payload is a WriteBatch (seq u64, count u32, entries).
- A fresh single table at level 0 + empty `000004.log` + `MANIFEST-000002` is accepted by the game (it compacts on its own).

## Chunk columns
Overworld height -64..319 (subchunk y -4..19), End 0..255 (0..15). End biome tail used by Data3D:
`0109000000 0109000000 0109000000 0109000000 ffffffffffffffffffffffff` (four explicit sections of biome id 9, then "same as previous").

## Tags (decimal)
43 Data3D | 44 Version | 45 Data2D | 47 SubChunkPrefix | 49 BlockEntity | 50 Entity(legacy) | 51 PendingTicks | 54 FinalizedState |
58 RandomTicks | 59 Checksums | 63 MetaDataHash | 64 BlendingData | 65 ActorDigestVersion | 118 LegacyVersion.

## End exit portal (EndPodiumFeature)
Origin O=(0,61,0) (taken from `TheEnd.ExitPortalLocation`). For dx,dz in -4..4 with d2=dx^2+dz^2:
y=O-1: d2+1<6.25 bedrock, else d2+1<12.25 end_stone | y=O: d2<6.25 end_portal (centre is bedrock pillar), else d2<12.25 bedrock |
pillar bedrock at (0,O+1..O+3) | 4 torches at O+2 on the pillar sides | air above. 20 portal blocks -> 20 `EndPortal` block entities
`{BlockEntityVersion, id:'EndPortal', x, y, z}` (clone the typed template from any original End). Torch state `torch_facing_direction` names the
side where the supporting block is (verified on real builds).

## Scoreboard NBT
root `{Criteria[], DisplayObjectives[], Entries[], LastUniqueID, Objectives[]}`; objective = `{Criteria:'dummy', DisplayName, Name, Scores[]}`.
Empty list encodes element type 0. Fake players get entries lazily at runtime.

## Inventory of a real world (for orientation)
~70k keys: ~17k subchunks, ~4.5k entity digests, ~530 block-entity chunk records, 31 objectives with ~1.5k entries. Command blocks sit in
BlockEntity records with fields Command, CustomName, TickDelay, auto (Always Active), conditionMode, ExecuteOnFirstTick, LPCommandMode, powered.
