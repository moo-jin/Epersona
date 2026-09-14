import shutil
import subprocess
from pathlib import Path

import pytest


HTML = Path(__file__).resolve().parents[1] / "app/web/index.html"


def test_intro_waits_for_world_choice():
    html = HTML.read_text(encoding="utf-8")
    launch = html.split("function launchFromIntro(text) {", 1)[1].split(
        "function startIntroRun()", 1
    )[0]
    assert "openWorldAsk(startIntroRun)" in launch
    assert "run();" not in launch
    assert 'classList.add("intro-loading")' not in launch
    assert "#worldAskOverlay, #accessAskOverlay { z-index: 1100; }" in html


def test_world_choice_callbacks_and_script_syntax():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required")
    script = r'''
const fs = require('fs');
const assert = require('assert');
const html = fs.readFileSync(process.argv[1], 'utf8');
for (const match of html.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/gi)) {
  new Function(match[1]);
}
const source = html.slice(html.indexOf('let worldAskOnConfirm = null;'),
  html.indexOf('async function worldAskCreateAndRun()'));
const elements = {};
const $ = id => elements[id] ||= {
  hidden: true, value: '', textContent: '',
  classList: {toggle() {}}, focus() {}, select() {}
};
let activeWorld = null, runSessionOverride = 'stale';
let mainRuns = 0, introRuns = 0;
const run = () => mainRuns++;
eval(source + `
  openWorldAsk(() => introRuns++);
  assert.equal(runSessionOverride, null);
  assert.equal(introRuns, 0);
  assert.equal($('worldAskOverlay').hidden, false);
  cancelWorldAsk();
  assert.equal(introRuns, 0);
  assert.equal(worldAskOnConfirm, null);
  openWorldAsk(() => introRuns++);
  confirmWorldAsk();
  assert.equal(introRuns, 1);
  assert.equal($('worldAskOverlay').hidden, true);
  openWorldAsk({type: 'click'});
  confirmWorldAsk();
  assert.equal(mainRuns, 1);
  assert.equal(introRuns, 1);
`);
'''
    subprocess.run([node, "-e", script, str(HTML)], check=True)
