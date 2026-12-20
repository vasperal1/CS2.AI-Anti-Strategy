"""Exercise the real folder-inventory JS with bounded fake browser interfaces."""

from pathlib import Path
import shutil
import subprocess
import unittest


LIBRARY = Path(__file__).resolve().parents[1] / "web" / "library.js"
NODE = shutil.which("node")
HARNESS = r"""
const assert = require("node:assert/strict");
global.window = {
  DOMException,
  fetch() { throw Error("inventory unexpectedly requested a network resource"); },
  crypto: {subtle: {digest() { throw Error("inventory unexpectedly hashed bytes"); }}},
};
require(process.argv[1]);
const library = window.BobbyLibrary;
const poisoned = name => {
  const file = {name, size: 12, lastModified: 4};
  for (const method of ["slice", "stream", "arrayBuffer", "text", "bytes"]) {
    Object.defineProperty(file, method, {get() { throw Error("inventory touched content API " + method); }});
  }
  return file;
};
const fakeDirectory = pairs => ({
  kind: "directory",
  async *entries() { yield* pairs; },
});
"""


@unittest.skipUnless(NODE, "optional JS inventory tests require Node")
class DashboardInventoryTests(unittest.TestCase):
    def run_case(self, script):
        result = subprocess.run(
            [NODE, "-e", HARNESS + "(async () => {\n" + script + "\n})().catch(err => {"
             "console.error(err); process.exitCode = 1;});", str(LIBRARY)],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_explicit_handle_inventory_does_not_read_bytes_and_keeps_aliases_distinct(self):
        self.run_case(r"""
let chooserCalls = 0;
const requestedFiles = [];
const makeFile = name => ({
  kind: "file",
  async getFile() { requestedFiles.push(name); return poisoned(name); },
});
const root = fakeDirectory([
  ["docs.txt", makeFile("docs.txt")],
  ["archives", fakeDirectory([["copy.dem", makeFile("copy.dem")]])],
  ["shots", fakeDirectory([["copy.dem", makeFile("copy.dem")]])],
  ["second.dem.zst", makeFile("second.dem.zst")],
  ["invalid/part.dem", makeFile("invalid/part.dem")],
]);
window.showDirectoryPicker = async options => {
  chooserCalls++;
  assert.equal(options.mode, "read");
  return root;
};
assert.equal(chooserCalls, 0);
const selected = await library.requestFolder();
const result = await library.inventoryFolder(selected);
assert.equal(chooserCalls, 1);
assert.deepEqual(requestedFiles, ["copy.dem", "copy.dem", "second.dem.zst"]);
assert.equal(result.status, "ready");
assert.deepEqual(result.entries.map(e => e.relativePath).sort(),
  ["archives/copy.dem", "second.dem.zst", "shots/copy.dem"]);
assert.equal(new Set(result.entries.map(e => e.id)).size, 3);
assert.equal(result.omitted, 2);
for (const entry of result.entries) {
  assert.equal(entry.size, 12);
  assert.equal(library.cachedSha256(entry.file), null);
}
window.showDirectoryPicker = async () => { throw new DOMException("cancel", "AbortError"); };
assert.equal(await library.requestFolder(), null);
""")

    def test_file_list_strips_root_respects_budgets_and_can_be_canceled(self):
        self.run_case(r"""
const demo = name => ({...poisoned(name), webkitRelativePath: "Test root/deep/" + name});
const result = await library.inventoryFolder([demo("first.dem"), demo("first.dem"),
  {...demo("junk.zip"), webkitRelativePath: "Test root/junk.zip"}]);
assert.equal(result.status, "ready");
assert.equal(result.omitted, 1);
assert.deepEqual(result.entries.map(e => e.relativePath), ["deep/first.dem", "deep/first.dem"]);
assert.notEqual(result.entries[0].id, result.entries[1].id);
const limited = await library.inventoryFolder(
  Array.from({length: library.MAX_FOLDER_ENTRIES + 25}, (_, i) => demo(i + ".dem")));
assert.equal(limited.status, "partial");
assert.equal(limited.entries.length, library.MAX_FOLDER_ENTRIES);
assert.ok(limited.limited);
let reads = 0;
const tooMany = new Proxy({length: library.MAX_FOLDER_SCAN + 100}, {
  get(target, key) {
    if (key === "length") return target.length;
    if (/^\d+$/.test(key)) { reads++; return poisoned("unrelated.txt"); }
  },
});
const capped = await library.inventoryFolder(tooMany);
assert.equal(capped.status, "partial");
assert.equal(capped.entries.length, 0);
assert.equal(reads, library.MAX_FOLDER_SCAN);
const aborted = new AbortController();
aborted.abort();
await assert.rejects(library.inventoryFolder(tooMany, {signal: aborted.signal}), {name: "AbortError"});
assert.equal(reads, library.MAX_FOLDER_SCAN);
""")
