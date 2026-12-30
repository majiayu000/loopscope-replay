/* Optional browser smoke test. Run with Playwright's Chromium installed. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const { chromium } = require('playwright')

async function test() {
  const url = pathToFileURL(path.resolve(__dirname, '../examples/csv-replay/index.html')).href
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined})
  try {
    const errors = []
    const openReplay = async () => {
      const page = await browser.newPage({offline:true})
      page.on('pageerror', e => errors.push(e.message))
      page.on('request', req => { if (/^https?:/.test(req.url())) errors.push(req.url()) })
      return page
    }
    const page = await openReplay()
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
        delete run.steps[1].messages
        run.steps[2].messages = ['first synthetic reply', 'second synthetic reply']
        run.steps[1].calls.push({tool:'Write', commands:[], other:[], edits:[
          {path:'fixture.txt', change:'update', added:null, removed:null, diff:''},
          {path:'path-only.marker'},
          {path:'empty.marker', change:'add', added:0, removed:0, diff:''},
          {path:'empty.marker', change:'delete', added:0, removed:0, diff:''},
          {path:'claude.marker', change:'create', added:null, removed:null, diff:''},
          {path:'legacy.marker', added:1, removed:0, diff:''},
          {path:'old.txt', move_path:'/repo/new.txt', change:'update', added:0, removed:0, diff:''},
          {path:'private-move.txt', move_path:null, change:'update', added:0, removed:0, diff:''}
        ]})
        Object.assign(run.steps[1], {reasoning_blocks:2, reasoning:23})
        const evidence = {prev_hit_pct:80, next_hit_pct:20, recovered_next:false, same_model:true}
        run.steps[1].cache_event = {...evidence, type:'long_gap', gap_s:3661, same_model:null}
        run.steps[2].cache_event = {...evidence, type:'server_miss', gap_s:3, reported_reason:'fixture-reason'}
        // A recorded successor can have no input tokens, hence no hit percentage.
        const miss = {...evidence, type:'server_miss', gap_s:3, next_hit_pct:null}
        run.steps[3].cache_event = miss
        run.steps[5].cache_event = {...miss, type:'low_reuse', same_model:null}
        Object.assign(run.steps[4], {input:0, cached:0, fresh:0})
        run.steps[6].cache_event = {...miss, next_hit_pct:0}
        run.steps[7].cached = 0
        run.steps[7].fresh = run.steps[7].input
        run.steps[run.steps.length - 1].cache_event = miss
        return start + JSON.stringify(run).replace(/</g, '\\u003c') + end
      })
      const replay = await openReplay()
      try {
        if (folder === 'csv-replay-en') {
          // Exercise all three aggregate paths without allocating a six-figure SVG.
          // A small synthetic argument cap stands in for the engine's native limit.
          const capped = html.replace(/(<script id="run-data"[^>]*>)([\s\S]*?)(<\/script>)/,
            (_, start, json, end) => {
              const run = JSON.parse(json)
              assert.equal(run.synthetic, true)
              assert.ok(run.steps.length > 8)
              run.context = Array.from({length:12}, (_, i) => ({label:'row ' + i, chars:i + 1}))
              run.steps.forEach((s, i) => { s.cost_usd = i === 5 ? 2 : 1 })
              return '<div id="context-bars"></div>' + start + JSON.stringify(run).replace(/</g, '\\u003c') + end
            }).replace('<script>\n(() => {', `<script>
(() => {
  const Math = Object.create(globalThis.Math);
  Math.max = (...args) => {
    if (args.length > 8) throw new RangeError('synthetic argument cap');
    return globalThis.Math.max(...args);
  };`)
          await replay.setContent(capped)
          assert.equal(await replay.locator('#context-bars .fill').first().evaluate(n => n.style.width), '100%')
          assert.equal(await replay.locator('#seek').inputValue(), '1')
          await replay.locator('#next').click({timeout:4000})
          assert.equal(await replay.locator('#seek').inputValue(), '2')
          await replay.locator('#expensive').click({timeout:4000})
          assert.equal(await replay.locator('#seek').inputValue(), '6')
        }
        // A report can contain recorded steps without a separate aggregate summary.
        const noData = folder === 'csv-replay-en' ? 'No data' : '无数据'
        for (const summary of [undefined, {}, {tokens:{}}, {tokens:{input:0,output:0}}]) {
          const sparse = html.replace(/(<script id="run-data"[^>]*>)([\s\S]*?)(<\/script>)/,
            (_, start, json, end) => {
              const run = JSON.parse(json)
              run.derived = summary
              delete run.steps[0].input
              delete run.steps[0].output
              delete run.steps[0].fresh
              delete run.steps[0].t
              return start + JSON.stringify(run).replaceAll('<', '\\u003c') + end
            })
          await replay.goto('about:blank')
          await replay.setContent(sparse)
          assert.equal(await replay.locator('#volume').textContent(), summary?.tokens?.input === 0 ? '0 tokens' : noData)
          assert.equal(await replay.locator('#elapsed').textContent(), '—')
          assert.doesNotMatch(await replay.locator('#step').textContent(), /NaN|undefined/)
          assert.equal(await replay.locator('#facts .fact b').nth(1).textContent(), '14')
          await replay.locator('#next').click({timeout:4000})
          assert.equal(await replay.locator('#seek').inputValue(), '2')
        }
        // An explicit interruption is different from an idle/incomplete snapshot.
        const interrupted = html.replace(/(<script id="run-data" type="application\/json">)([\s\S]*?)(<\/script>)/,
          (_, start, json, end) => {
            const run = JSON.parse(json)
            assert.equal(run.synthetic, true)
            Object.assign(run, {status:'aborted', snapshot_at:'2000-01-01T00:00+00:00'})
            return start + JSON.stringify(run).replace(/</g, '\\u003c') + end
          })
        await replay.setContent(interrupted)
        const banner = replay.locator('#status-banner')
        assert.ok(await banner.isVisible())
        assert.match(await banner.innerText(), folder === 'csv-replay-en' ? /last turn was interrupted/ : /最后一轮已中断/)
        assert.match(await banner.innerText(), /2000-01-01T00:00/)
        await replay.setContent(fixture)
        // A keyboard/screen-reader user must be able to determine the current speed.
        const speedLabel = folder === 'csv-replay-en' ? 'Change playback speed' : '切换播放速度'
        const speeds = ['1×', '2×', '0.5×', '1×']
        for (const [i, value] of speeds.entries()) {
          const speedControl = replay.getByRole('button', {name: speedLabel + ' · ' + value, exact:true})
          assert.equal(await speedControl.count(), 1)
          assert.equal(await speedControl.textContent(), value)
          if (i < speeds.length - 1) await speedControl.press('Enter')
        }
        await replay.locator('#seek').fill('2')
        assert.equal(await replay.locator('#step .say:not(.you)').count(), 0)
        assert.equal(await replay.locator('#step details').count(), 1, 'missing messages must not stop rendering')
        const unknownEdit = replay.locator('#step .call-h').filter({hasText:'fixture.txt'})
        assert.equal(await unknownEdit.locator('.st').textContent(),
          folder === 'csv-replay-en' ? 'Diff unavailable' : '未记录差异')
        const pathOnly = replay.locator('#step .call').filter({hasText:'path-only.marker'})
        assert.equal(await pathOnly.count(), 1)
        assert.equal(await pathOnly.locator('.diff').textContent(), '')
        assert.equal(await pathOnly.locator('.st').textContent(), folder === 'csv-replay-en' ? 'Diff unavailable' : '未记录差异')
        const labels = path => replay.locator('#step .call-h').filter({hasText:path}).locator('.k').allTextContents()
        const englishCard = folder === 'csv-replay-en'
        assert.deepEqual(await labels('empty.marker'), englishCard ? ['File created','File deleted'] : ['创建文件','删除文件'])
        assert.deepEqual(await labels('claude.marker'), [englishCard ? 'File created' : '创建文件'])
        // Add-only line counts can also belong to an update; old reports need a neutral label.
        assert.deepEqual(await labels('legacy.marker'), [englishCard ? 'edit' : '修改文件'])
        assert.deepEqual(await labels('fixture.txt'), [englishCard ? 'edit' : '修改文件'])
        const headers = await replay.locator('#step .call-h').allTextContents()
        assert.ok(headers.some(s => s.includes('old.txt → /repo/new.txt')))
        const hidden = folder === 'csv-replay-en' ? 'destination hidden' : '目标路径已隐藏'
        assert.ok(headers.some(s => s.includes('private-move.txt → ' + hidden)))
        await replay.locator('#step details summary').click()
        const reasoning = await replay.locator('#step details .think').textContent()
        assert.equal(reasoning, folder === 'csv-replay-en'
          ? '▸ 2 reasoning block(s), 23 tokens. Reasoning text is omitted from this replay.'
          : '▸ 推理 2 段，23 token。本回放不包含推理文本。')
        const event = replay.locator('#step .event')
        assert.ok(await event.isVisible())
        assert.equal(await event.locator('b').textContent(), '⚠ ' + gapTitle)
        assert.match(await event.innerText(), /3661/)
        assert.doesNotMatch(await event.innerText(), /OpenAI/)
        await replay.locator('#seek').fill('3')
        const replies = await replay.locator('#step .say:not(.you)').allTextContents()
        assert.equal(replies.length, 2)
        assert.match(replies[0], /first synthetic reply$/)
        assert.match(replies[1], /second synthetic reply$/)
        assert.ok(await event.isVisible())
        assert.equal(await event.locator('b').textContent(), '⚠ ' + missTitle)
        assert.match(await event.innerText(), /fixture-reason/)
        assert.doesNotMatch(await event.innerText(), /OpenAI/)
        const english = folder === 'csv-replay-en'
        const checkNext = async (position, expected) => {
          await replay.locator('#seek').fill(String(position))
          assert.ok((await event.locator('li').allTextContents()).includes(expected))
        }
        const unknownModels = english ? 'model comparison unavailable' : '无法判断模型是否变化'
        await checkNext(2, unknownModels)
        await checkNext(3, english ? 'same model' : '模型没变')
        await checkNext(6, unknownModels)
        assert.equal(await event.locator('b').textContent(), '⚠ ' + missTitle)
        assert.doesNotMatch(await event.innerText(), /The model stayed the same|Model changed|模型未变|换了模型/)
        await checkNext(4, english ? 'next call: cache hit rate unavailable' : '下一步缓存命中率未知')
        await checkNext(7, english ? 'next call 0% cached' : '下一步命中 0%')
        await checkNext(await replay.locator('#seek').getAttribute('max'), english ? 'no next call' : '没有下一步')
      } finally { await replay.close() }
    }
    // Reading the article must not start playback or replace the selected step.
    await page.goto(url)
    await page.evaluate(() => document.addEventListener('keydown', event => {
      if (!['Shift','Control','Alt','Meta'].includes(event.key)) window.lastReplayKey = event
    }, {capture:true}))
    const key = async name => {
      await page.keyboard.press(name)
      return page.evaluate(() => window.lastReplayKey.defaultPrevented)
    }
    await page.locator('.review h2, .review .row').first().click()
    assert.equal(await key('Space'), false, 'Space should scroll the article')
    assert.equal(await key('ArrowRight'), false, 'arrow keys outside the player stay native')
    await step(1)
    await page.locator('#player').focus()
    assert.equal(await key('ArrowRight'), true)
    await step(2)
    await page.locator('#player').focus()
    assert.equal(await key('Shift+ArrowRight'), false, 'keep native text selection')
    await step(2)
    await page.locator('#step h3').evaluate(node => {
      const range = document.createRange()
      range.selectNodeContents(node)
      const selection = window.getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
    })
    assert.equal(await key('ArrowRight'), false, 'allow native selection collapse')
    await step(2)
    await page.evaluate(() => window.getSelection().removeAllRanges())
    await page.locator('#player').focus()
    assert.equal(await key('Space'), true)
    assert.equal(await page.textContent('#play span'), '暂停')
    await page.keyboard.press('Escape')
    assert.equal(await page.textContent('#play span'), '播放')
    // Keyboard users can pause from the timeline without taking away its native arrows.
    await nav('#play')
    await page.keyboard.press('Shift+Tab')
    assert.ok(await page.locator('#seek').evaluate(node => node === document.activeElement))
    assert.equal(await key('Escape'), false)
    assert.equal(await page.textContent('#play span'), '播放')
    await step(2)
    assert.equal(await key('ArrowRight'), false)
    await step(3)
    await nav('#test')
    await step(13)
    assert.equal(await key('ArrowLeft'), true, 'the last-test jump is a player control')
    await step(12)
    await nav('#trail button:first-child')
    await step(6)
    assert.equal(await key('ArrowRight'), true, 'the recap trail is a player control')
    await step(7)
    await page.setViewportSize({width:390, height:400})
    await page.goto(url)
    await page.addStyleTag({content:'#recap{min-height:150vh}'})
    await page.locator('#test').evaluate(el => el.scrollIntoView({block:'start'}))
    const playerTop = () => page.locator('#player').evaluate(el => el.getBoundingClientRect().top)
    assert.ok(await playerTop() >= 400, 'precondition: replay is below the viewport')
    await nav('#test')
    await step(13)
    assert.ok(await playerTop() < 400, 'last-test jump reveals the replay')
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
      await page.locator('#show-all').press('Enter')
      assert.ok(await page.locator('#play').evaluate(el => el === document.activeElement))
      await page.keyboard.press('ArrowRight')
      await step(13)
      await nav('#watch')
      await page.locator('#watch').press('Enter')
      assert.ok(await page.locator('#watch').evaluate(el => el === document.activeElement))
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
