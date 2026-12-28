"""Create an offline multi-runtime test fixture in the browser test's new directory."""

import sys
from pathlib import Path
from zipfile import ZipFile

root = Path(sys.argv[1])
vendor = root / "vendor"
vendor.mkdir()
with ZipFile(vendor / "stockcheck-1.0-py3-none-any.whl", "w") as archive:
    archive.writestr("stockcheck.py", "def expected(): return 4\n")
    archive.writestr(
        "stockcheck-1.0.dist-info/METADATA",
        "Metadata-Version: 2.1\nName: stockcheck\nVersion: 1.0\n",
    )
    archive.writestr(
        "stockcheck-1.0.dist-info/WHEEL",
        "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    )
    archive.writestr("stockcheck-1.0.dist-info/RECORD", "")
(root / "requirements.txt").write_text("stockcheck==1.0\n")
(root / "test_inventory.py").write_text("""import os, sqlite3, unittest, stockcheck
from pathlib import Path
from inventory.stock import Stock

class TestInventory(unittest.TestCase):
    def test_isolation(self):
        self.assertEqual(os.getuid(),10001)
        self.assertEqual(os.listdir("/sys/class/net"),["lo"])
        self.assertFalse(Path(".env").exists())
        self.assertFalse(Path("/var/run/docker.sock").exists())
        self.assertTrue(os.statvfs("/").f_flag & os.ST_RDONLY)
        self.assertEqual(Path("/sys/fs/cgroup/pids.max").read_text().strip(),"64")
        self.assertEqual(int(Path("/sys/fs/cgroup/memory.max").read_text()),512*1024*1024)
        with sqlite3.connect(os.environ["CLIENTOPS_TEST_DB"]) as db:
            self.assertEqual(db.execute("SELECT stock FROM inventory").fetchone()[0],stockcheck.expected())
            db.execute("DELETE FROM inventory")
    def test_stock(self):
        self.assertEqual(Stock().available(),stockcheck.expected())
""")
(root / "package.json").write_text(
    '{"name":"demo","version":"1.0.0","dependencies":{"stockcheck":"file:vendor/stockcheck"},"scripts":{"install":"exit 1"}}'
)
(vendor / "stockcheck").mkdir()
(vendor / "stockcheck" / "package.json").write_text(
    '{"name":"stockcheck","version":"1.0.0","main":"index.js"}'
)
(vendor / "stockcheck" / "index.js").write_text("module.exports = 4;")
(root / "seed.test.js").write_text("""const test=require('node:test');
test('offline module',()=>{
  const seed=JSON.parse(require('fs').readFileSync(process.env.CLIENTOPS_SEED));
  require('assert').strictEqual(seed[0].stock,require('stockcheck'));
});""")
(root / "Inventory.java").write_text("public class Inventory {public int remaining(){return 4;}}")
(root / "SandboxTest.java").write_text("""import java.nio.file.*;
public class SandboxTest {
    public static void main(String[] args) throws Exception {
        assert new Inventory().remaining() == 4;
        assert Files.readString(Path.of(System.getenv("CLIENTOPS_SEED"))).contains("demo-item");
    }
}""")
