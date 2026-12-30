// Build with python3 site/build.py first. No local server or real session is needed.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const { chromium } = require('playwright')
const site = path.resolve(__dirname,'../dist/site')
const file = name => pathToFileURL(path.join(site, name)).href

async function test() {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined})
  const page = await browser.newPage({offline:true,acceptDownloads:true})
  const errors = []
  page.setDefaultTimeout(6000)
  page.on('pageerror',e=>errors.push(e.message))
  page.on('request',r=>{if (r.url().startsWith('http')) errors.push(r.url())})
  const click = s => page.locator(s).click()
  const widthOK = async width => assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width)
  try {
    for (const width of [1440,820,768,390,320]) {
      await page.setViewportSize({width,height:840})
      await page.goto(file('index.html'))
      await widthOK(width)
      assert.equal(await page.locator('#chart button').count(),14)
      assert.equal(await page.locator('#points button').count(),4)
      assert.match(await page.innerText('#terminal-output'),/AssertionError/)
      for (let i=0;i<14;i++) {
        await page.locator('#chart button').nth(i).click()
        assert.equal(await page.innerText('#position'),String(i+1).padStart(2,'0')+' / 14')
        await widthOK(width)
      }
      await page.locator('#points button').nth(2).click()
      assert.match(await page.innerText('#terminal-output'),/StringIO/)
      await click('#forward')
      assert.match(await page.innerText('#terminal-output'),/1 passed/)
      await click('#back')
      await click('#expand')
      assert.equal(await page.inputValue('#seek'),'11')
      await widthOK(width)
      await page.goto(file('index.html'))
      await click('.demo-caption a[lang]')
      assert.equal(await page.getAttribute('html','lang'),'zh-CN')
      await page.goto(file('index.html'))
      await click('.secondary')
      assert.equal(await page.getAttribute('html','lang'),'en')
      await click('#fails')
      await click('#fails')
      assert.equal(await page.inputValue('#seek'),'9')
      await click('#changes')
      assert.equal(await page.inputValue('#seek'),'11')
      await click('#test')
      assert.equal(await page.inputValue('#seek'),'13')
      await click('#share')
      assert.ok(await page.isVisible('#export'))
      await widthOK(width)
      await click('#close')
      assert.doesNotMatch(await page.locator('body').innerText(),/[一-鿿]/)
      console.log(width,'px, all 14 calls, EN and ZH, deep links, failure, edit, test, export OK')
    }
    await page.goto(file('index.html'))
    const chartBars = page.locator('#chart button')
    for (const [start, arrow, end, activate] of [[8,'ArrowRight',9,'Enter'],[1,'ArrowLeft',0,'Space']]) {
      await chartBars.nth(start).click()
      await page.keyboard.press(arrow)
      assert.equal(await chartBars.nth(end).getAttribute('aria-current'),'true')
      assert.ok(await chartBars.nth(end).evaluate(b=>b===document.activeElement),'focus follows the selected call')
      await page.keyboard.press(activate)
      assert.equal(await chartBars.nth(end).getAttribute('aria-current'),'true','activation must not restore the old call')
    }
    // Disabling a focused transport button must not drop arrow-key navigation.
    for (const [start, control, outward, edge, inward] of [
      [1, '#back', 'ArrowLeft', 0, 'ArrowRight'],
      [12, '#forward', 'ArrowRight', 13, 'ArrowLeft']
    ]) {
      await chartBars.nth(start).click()
      await page.locator(control).focus()
      await page.keyboard.press(outward)
      assert.ok(await page.locator(control).isDisabled())
      assert.ok(await chartBars.nth(edge).evaluate(b=>b===document.activeElement))
      await page.keyboard.press(inward)
      assert.equal(await chartBars.nth(start).getAttribute('aria-current'),'true')
    }
    // A keyboard jump from the key moments outside #demo should land in the player.
    for (const [point, activation, step, arrow, next] of [
      [0, 'Enter', 5, 'ArrowRight', 6], [2, 'Space', 10, 'ArrowLeft', 9],
    ]) {
      const card = page.locator('#points button').nth(point)
      await card.focus()
      await page.keyboard.press(activation)
      assert.equal(await chartBars.nth(step).getAttribute('aria-current'), 'true')
      assert.ok(await chartBars.nth(step).evaluate(b => b === document.activeElement))
      await page.keyboard.press(arrow)
      assert.equal(await chartBars.nth(next).getAttribute('aria-current'), 'true')
    }
    await page.goto(file('index.html'))
    const terminal = page.locator('#terminal-output')
    await terminal.focus()
    await terminal.locator('.loss').first().evaluate(node => {
      const range = document.createRange()
      range.selectNodeContents(node)
      const selection = window.getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
    })
    assert.match(await page.evaluate(() => window.getSelection().toString()), /AssertionError/)
    await page.keyboard.press('ArrowRight')
    assert.equal(await page.innerText('#position'), '09 / 14', 'keep native text selection')
    await page.evaluate(() => window.getSelection().removeAllRanges())
    await page.keyboard.press('Shift+ArrowRight')
    assert.equal(await page.innerText('#position'), '09 / 14', 'keep native selection shortcuts')
    await page.evaluate(() => window.getSelection().removeAllRanges())
    await page.keyboard.press('ArrowRight')
    assert.equal(await page.innerText('#position'), '10 / 14', 'keep unmodified playback shortcuts')

    await page.goto(file('index.html'))
    const downloaded = page.waitForEvent('download')
    await click('a.get')
    const item = await downloaded
    assert.equal(item.suggestedFilename(),'LoopScope.zip')
    assert.deepEqual(fs.readFileSync(await item.path()),fs.readFileSync(path.join(site,'LoopScope.zip')))
    await click('#speed')
    await click('#highlights')
    for(const n of ['06','09','11','12']) {
      await page.waitForFunction(n=>document.querySelector('#position').textContent.startsWith(n),n)
    }
    assert.equal(await page.innerText('#highlights'),'Play highlights')
    await click('#toggle')
    await page.keyboard.press('Escape')
    assert.equal(await page.getAttribute('#toggle','aria-label'),'Play all steps')
    await page.locator('.snippet button').first().click()
    await page.waitForFunction(()=>document.querySelector('#feedback').textContent.length>0)
    // A delayed older denial must not select the other snippet.
    const copyRace = await page.evaluate(async () => {
      const [install, prompt] = document.querySelectorAll('.snippet button')
      const denies = []
      Object.defineProperty(navigator, 'clipboard', {configurable:true, value:{
        writeText:() => new Promise((_, reject) => denies.push(reject))
      }})
      try {
        const first = install.onclick(), latest = prompt.onclick()
        denies[1](); await latest
        denies[0](); await first
        return [window.getSelection().toString(), prompt.previousElementSibling.textContent]
      } finally {
        delete navigator.clipboard
      }
    })
    assert.equal(copyRace[0], copyRace[1])
    const html = fs.readFileSync(path.join(site,'index.html'),'utf8')
    await page.setContent(html.replace(/(<script id="demo-data" type="application\/json">)([\s\S]*?)(<\/script>)/,
      (_,start,json,end) => {
        const sample = JSON.parse(json)
        sample.steps[0].kind = 'unknown'
        sample.steps[1].kind = 'command_failed'
        return start + JSON.stringify(sample).replaceAll('<','\\u003c') + end
      }))
    for (const [i, label, failed] of [[0,'Outcome unknown',false],[1,'Command failed',true],[8,'Test failed',true]]) {
      const bar = page.locator('#chart button').nth(i)
      await bar.click()
      assert.equal(await page.innerText('#kind'),label)
      assert.equal(await bar.locator('.fail-mark').count(),failed ? 1 : 0)
    }
    assert.deepEqual(errors,[])
    console.log('ZIP, playback, copy, command evidence, no network requests or browser errors OK')
  } finally { await browser.close() }
}
test().catch(e=>{console.error(e);process.exitCode=1})
