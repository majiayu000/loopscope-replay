(() => {
  const $ = id => document.getElementById(id);
  const {steps, highlights} = JSON.parse($('demo-data').textContent);
  const last = steps.length - 1;
  const pad = n => String(n).padStart(2,'0');
  const colors = {failed:'#ff9994', command_failed:'#ff9994', unknown:'#c7caff', edit:'#b2acff', passed:'#74dfc0', read:'#99c5ff', reply:'#c7caff'};
  const names = {failed:'Test failed', command_failed:'Command failed', unknown:'Outcome unknown', edit:'File edited', passed:'Command succeeded', read:'Inspect', reply:'Agent reply'};
  const peak = Math.max(...steps.map(s => s.input + s.output));
  let index = highlights.find(i => steps[i].kind === 'failed') ?? 0;
  let timer = null, speed = 1, highlightsOnly = false;

  function reveal() {
    const r = $('demo').getBoundingClientRect();
    if (r.top < 0 || r.bottom > window.innerHeight) $('demo').scrollIntoView({block:'center'});
  }
  const bars = steps.map((s,i) => {
    const b = document.createElement('button');
    b.title = 'Step ' + s.number + ' · ' + s.title;
    b.setAttribute('aria-label', b.title);
    const v = document.createElement('span');
    v.className = 'volume' + (['failed','command_failed'].includes(s.kind) ? ' fail-mark' : '');
    v.style.height = 80 * (s.input+s.output)/peak + '%';
    for (const [tag, amount] of [['i',s.output], ['b',s.input-s.cached]]) {
      const part = document.createElement(tag);
      part.style.height = 100 * amount/(s.input+s.output) + '%';
      v.append(part);
    }
    b.append(v);
    b.onclick = () => select(i);
    $('chart').append(b);
    return b;
  });
  const points = highlights.map(i => {
    const s = steps[i], b = document.createElement('button');
    b.style.setProperty('--signal',({failed:'#e15752',command_failed:'#e15752',unknown:'#777a9b',edit:'#5851ea',passed:'#138466',read:'#5276a8',reply:'#777a9b'})[s.kind]);
    for (const [tag,text] of [['span','STEP ' + pad(s.number)],['b',s.title],['p',s.note]]) {
      const child = document.createElement(tag);
      child.textContent = text;
      b.append(child);
    }
    b.onclick = e => {
      select(i);
      if (e.detail === 0) bars[i].focus({preventScroll:true});
      reveal();
    };
    $('points').append(b);
    return b;
  });

  function controls() {
    $('toggle').querySelector('use').setAttribute('href',timer?'#pause':'#play');
    $('toggle').setAttribute('aria-label',timer?'Pause':'Play all steps');
    $('toggle').title = $('toggle').getAttribute('aria-label');
    $('highlights').querySelector('span').textContent = highlightsOnly ? 'Pause highlights' : 'Play highlights';
    $('highlights').querySelector('use').setAttribute('href',highlightsOnly?'#pause':'#play');
    const focused = document.activeElement;
    $('back').disabled = index === 0;
    $('forward').disabled = index === last;
    if ((focused === $('back') && index === 0) || (focused === $('forward') && index === last)) {
      bars[index].focus({preventScroll:true});
    }
  }
  function render() {
    const s = steps[index], output = $('terminal-output');
    $('demo').style.setProperty('--signal',colors[s.kind]);
    $('kind').textContent = names[s.kind];
    $('title').textContent = s.title;
    $('elapsed').textContent = '+' + s.time + 's';
    $('position').textContent = pad(s.number) + ' / ' + steps.length;
    $('usage').textContent = (s.input+s.output).toLocaleString('en-US') + ' tokens';
    $('expand').href = 'replay.html#step=' + s.number;
    output.replaceChildren();
    if (s.command) {
      const line = document.createElement('span');
      line.className = 'cmd';
      const sign = document.createElement('b');
      sign.textContent = s.kind === 'edit' ? 'Δ ' : '$ ';
      line.append(sign,s.command);
      output.append(line);
    }
    for (const text of s.detail.split('\n')) {
      const line = document.createElement('span');
      if (/^([-]|E )/.test(text)) line.className='loss';
      if (/^(\+|\d+ passed)/.test(text)) line.className='gain';
      line.textContent = text;
      output.append(line);
    }
    output.scrollTop = 0;
    bars.forEach((bar,i) => bar.setAttribute('aria-current',String(i === index)));
    points.forEach((point,i) => point.setAttribute('aria-current',String(highlights[i] === index)));
    controls();
  }
  function stop() {
    clearTimeout(timer);
    timer = null;
    highlightsOnly = false;
    controls();
  }
  function select(i) {
    stop();
    index = Math.max(0,Math.min(last,i));
    render();
  }
  function schedule() {
    clearTimeout(timer);
    const next = highlightsOnly ? highlights.find(i=>i>index) : index+1;
    if (next == null || next>last) return stop();
    timer = setTimeout(() => { index = next; render(); schedule(); },3300/speed);
    controls();
  }
  $('highlights').onclick = () => {
    if (highlightsOnly) return stop();
    select(highlights[0]);
    highlightsOnly = true;
    schedule();
    reveal();
  };
  $('toggle').onclick = () => {
    if (timer) return stop();
    if (index === last) select(0);
    schedule();
  };
  $('speed').onclick = () => {
    speed = speed === 1 ? 2 : speed === 2 ? .5 : 1;
    $('speed').textContent = speed+'×';
    if (timer) schedule();
  };
  $('back').onclick = () => select(index-1);
  $('forward').onclick = () => select(index+1);
  $('demo').addEventListener('keydown',e=>{
    if (e.defaultPrevented || e.shiftKey || e.metaKey || e.ctrlKey || e.altKey ||
        window.getSelection()?.isCollapsed === false) return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      select(index+(e.key==='ArrowLeft'?-1:1));
      if ($('chart').contains(e.target)) bars[index].focus();
    }
  });
  document.querySelectorAll('a').forEach(a => a.addEventListener('click',stop));
  document.addEventListener('visibilitychange',()=>{ if(document.hidden)stop(); });
  document.addEventListener('keydown',e=>{if(e.key==='Escape')stop();});
  render();

  let reset, copyRequest = 0;
  document.querySelectorAll('.snippet button').forEach(b => b.onclick = async () => {
    const node=b.previousElementSibling, request=++copyRequest;
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(node.textContent);
      if (request !== copyRequest) return;
      $('feedback').textContent = 'Copied to clipboard.';
    } catch {
      if (request !== copyRequest) return;
      const range=document.createRange();
      range.selectNodeContents(node);
      const selection=window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      $('feedback').textContent = 'Text selected. Use your device’s Copy action.';
    }
    reset=setTimeout(()=>{$('feedback').textContent='';},3500);
  });
})();
