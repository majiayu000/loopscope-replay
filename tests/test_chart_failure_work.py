"""The chart makes at most one pass over failed indices and marks the right calls."""
import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to execute the chart")
class ChartFailureWork(unittest.TestCase):
    def test_failure_markers(self):
        asset = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/assets/player.html"
        script = asset.read_text(encoding="utf-8").split("  for (const y of [18,48,78,108])", 1)[1]
        script = script.split("\n", 1)[1].split("  new ResizeObserver(", 1)[0]
        setup = """
const assert = require('node:assert/strict');
for (const indices of [[], [0], [0, 97, 255], Array.from({length:256}, (_,i)=>i)]) {
  let reads = 0;
  const failures = new Proxy(indices, {get(a,k) {
    if (/^[0-9]+$/.test(String(k))) reads++;
    return a[k];
  }});
  const steps = Array.from({length:256}, () => ({turn:1, input:1, output:0, cached:0, fresh:1}));
  const marked = [], width=1, H=112, svg={}, peak=1, series=[['fresh']], wrOf=()=>0;
  function shape(parent, tag, attrs) {
    if (tag==='g' && 'data-x' in attrs) marked.push(attrs['data-x']-.5);
    return attrs;
  }
"""
        check = """
  assert.equal(columns.length, steps.length);
  assert.deepEqual(marked, indices);
  assert.ok(reads <= steps.length + indices.length, 'repeated failure-index scan: ' + reads);
}
"""
        subprocess.run(["node", "-e", setup + script + check], check=True)
