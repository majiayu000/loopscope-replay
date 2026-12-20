/* Optional browser smoke test. Run with Playwright's Chromium installed. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const { chromium } = require('playwright')

async function test() {
  const url = pathToFileURL(path.resolve(__dirname, '../examples/csv-replay/index.html')).href
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined})
  try {
    const page = await browser.newPage({offline:true})
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    page.on('request', req => { if (/^https?:/.test(req.url())) errors.push(req.url()) })
    const step = async n => assert.equal(await page.inputValue('#seek'), String(n))
    const nav = selector => page.locator(selector).click({timeout:4000})
    for (const [folder, gapTitle, missTitle] of [
      ['csv-replay-en', 'Low cache reuse after a long gap', 'Low cache reuse'],
      ['csv-replay', '长间隔后缓存复用较少', '缓存复用较少'],
    ]) {
      const html = require('node:fs').readFileSync(path.resolve(__dirname, '../examples', folder, 'index.html'), 'utf8')
      const fixture = html.replace(/(<script id="run-data" type="application\/json">)([\s\S]*?)(<\/script>)/, (_, start, json, end) => {
        const run = JSON.parse(json)
        assert.equal(run.synthetic, true)
        run.agent = 'Claude Code'
        const evidence = {prev_hit_pct:80, next_hit_pct:20, recovered_next:false, same_model:true}
        run.steps[1].cache_event = {...evidence, type:'long_gap', gap_s:3661}
        run.steps[2].cache_event = {...evidence, type:'server_miss', gap_s:3, reported_reason:'fixture-reason'}
        return start + JSON.stringify(run).replace(/</g, '\\u003c') + end
      })
      const replay = await browser.newPage({offline:true})
      try {
        await replay.setContent(fixture)
        await replay.locator('#seek').fill('2')
        await replay.locator('#step details summary').click()
        const event = replay.locator('#step .event')
        assert.ok(await event.isVisible())
        assert.equal(await event.locator('b').textContent(), '⚠ ' + gapTitle)
        assert.match(await event.innerText(), /3661/)
        assert.doesNotMatch(await event.innerText(), /OpenAI/)
        await replay.locator('#seek').fill('3')
        assert.ok(await event.isVisible())
        assert.equal(await event.locator('b').textContent(), '⚠ ' + missTitle)
        assert.match(await event.innerText(), /fixture-reason/)
        assert.doesNotMatch(await event.innerText(), /OpenAI/)
      } finally { await replay.close() }
    }
    for (const width of [1280,390]) {
      await page.setViewportSize({width,height:850})
      await page.goto(url)
      const trail = page.locator('#trail button')
      assert.deepEqual(await trail.locator('b').allTextContents(), ['06','09','11','12'])
      await trail.nth(1).click()
      await step(9)
      assert.match(await page.innerText('#step'), /AssertionError/)
      await nav('#watch')
      await step(6)
      assert.ok(await page.isVisible('#mode'))
      await nav('#play')
      await nav('#next')
      await step(9)
      await page.keyboard.press('ArrowRight')
      await step(11)
      assert.match(await page.innerText('#step'), /StringIO/)
      await nav('#next')
      await step(12)
      assert.ok(await page.isDisabled('#next'))
      await nav('#show-all')
      await nav('#next')
      await step(13)
      await nav('#watch')
      await page.locator('#seek').fill('3')
      await step(3)
      assert.ok(await page.isHidden('#mode'))
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width)
    }
    await nav('#speed')
    await nav('#watch')
    await page.waitForFunction(()=>document.querySelector('#seek').value==='12',null,{timeout:12000})
    assert.equal(await page.textContent('#play span'),'重播')
    await nav('#play')
    await step(6)
    await nav('#show-all')
    assert.equal(await page.textContent('#play span'),'播放')
    assert.deepEqual(errors,[])
    console.log('Offline highlights, replay, controls and mobile navigation passed.')
  } finally {
    await browser.close()
  }
}
test().catch(error=>{console.error(error);process.exitCode=1})
