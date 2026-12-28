'use strict';
const $ = id => document.getElementById(id);
const saved = 'renector.current';
const terminal = ['done', 'failed', 'canceled'];
const labels = {uploading:'导入中', preparing:'正在解析', ready:'待确认', running:'生成中',
  canceling:'取消中', failed:'生成失败', canceled:'已取消', done:'已完成'};
let config, file, job, timer, sending = false, waiting = false;
let skippedCrop = false, skippedAuthorization = false;

async function request(url, body, binary = false) {
  const options = {headers:{'X-Renector':'1'}, cache:'no-store'};
  if (body instanceof File && config.teaching) options.headers['X-Renector-Name'] = encodeURIComponent(body.name);
  if (body !== undefined) Object.assign(options, {method:'POST', body});
  let response;
  try { response = await fetch(url, options); }
  catch { throw new Error('无法连接本地服务，请检查启动窗口是否还在运行。'); }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const error = new Error(data.error || '本地服务无法完成请求。');
    error.status = response.status;
    throw error;
  }
  return binary ? response.blob() : response.json();
}
const path = suffix => `/api/jobs/${job.id}${suffix}`;
function warn(message = '') {
  $('alert').hidden = !message;
  $('alert').textContent = message;
  if (message) $('alert').scrollIntoView({block:'nearest'});
}
function show(part, title, text = '') {
  for (const id of ['confirm','instructions','text','failureHistory']) $(id).hidden = id !== part;
  $('title').textContent = title;
  $('text').textContent = text;
  $('modal').showModal();
  $('modal').scrollTop = 0;
}
function mask() {
  $('key').type = 'password';
  $('eye').setAttribute('aria-pressed','false');
  $('eye').setAttribute('aria-label','显示密钥');
}
// 旧服务也会从磁盘读取新版静态页面。已有任务始终按创建时的设置解释。
function planOption() {
  if (job?.settings) return 'teaching' in job.settings ? 'teaching' : 'refine';
  return !config || config.teaching ? 'teaching' : 'refine';
}
function paintOptions() {
  const option = planOption();
  const legacy = option === 'refine';
  $('teaching').disabled = $('review').disabled = !!job || !config;
  if (job?.settings) {
    $('teaching').checked = job.settings[option];
    $('review').checked = job.settings.review;
  }
  const teaching = !legacy && $('teaching').checked;
  $('planTitle').textContent = legacy ? '规划复核' : '全章教学规划';
  $('planHint').textContent = legacy ? '经典模式，每批最多复核一次' : '按重点分配篇幅、合并重复讲解、精选自测';
  $('reviewTitle').textContent = teaching ? '逐节审核与修订' : '逐节审核';
  $('reviewHint').textContent = teaching ? '核对原页引用后可修订正文，另附报告' : '保留正文原稿，另附审核报告';
  $('planGuide').textContent = teaching ?
    '按重点和材料密度分配篇幅。编写时会向同一模型发送前文短摘录以减少复述。保留必要图示和推理，按全章精选自测。关闭后使用经典模式。' :
    '经典模式按批规划，再逐节编写。' + (legacy && $('teaching').checked ? '规划复核每批最多增加一次请求。' : '');
  $('reviewGuide').textContent = $('review').checked ? '每节会另发初稿和原文用于审核，另附审核报告。' +
    (teaching ? '仅采用与原段落来源一致且通过本地校验的文本修订，不另发修订请求。' : '只在报告中列出建议，保留正文原稿。') :
    '未开启逐节审核，只生成 PDF 讲义。';
}
const nodeInfo = {
  start: ['开始', '选择课件和生成选项，在本机启动任务。'],
  upload: ['接收课件', '把所选课件传给本机工作台，检查文件大小与格式。'],
  import: ['导入课件', '按放映顺序读取可见页，保留原页码。'],
  extract: ['提取插图', '从课件中提取图片，辨别需要整页渲染的复杂图。'],
  render: ['渲染图页', '复杂图使用本机静态副本整页渲染，嵌入对象只使用预览。'],
  crop: ['裁剪图示', '按原页对象范围保留图形、箭头与标注，边界不明确时保留整页。'],
  dedupe: ['筛选去重', '检查完整图示，丢弃孤立碎片，重复插图只保留一次。'],
  knowledge: ['整理原文', '整理原页文字和表格，供规划与编写使用。'],
  overview: ['全章概览', '汇总可见文字、表格与纯图页标题。'],
  authorize: ['确认调用', '首次需要发出文字请求时暂停，确认模型与请求上限。已经缓存的步骤可跳过授权。'],
  syllabus: ['教学大纲', '合并相关主题，按重点分配正文篇幅和出题位置，核对来源和略过理由。'],
  plan: ['分批规划', '根据每批原页摘录分节并列出知识点。'],
  refine_plan: ['规划复核', '复核每批的分节方案，保留通过校验的调整。'],
  chapters: ['逐节循环', '依次执行所有小节。当前节结束后进入下一节，全部处理完再核对来源。'],
  writer: ['编写正文', '取出本节原始材料，编写正文并核对引用。'],
  review: ['逐节审核', '对照课件检查本节初稿。执行完成不代表审核没有发现问题。'],
  revision: ['选择性修订', '在本机校验并应用合格的改稿，没有合适改稿时保留原文。'],
  coverage: ['核对来源', '汇总各节内容，检查未引用的页码。教学模式还会合并重复讲解，复查来源是否完整。'],
  material: ['组织讲义', '汇总正文、目录、图像清单和可选的审核意见。'],
  match: ['图文匹配', '按原始引用页、图页与标题匹配图示，排入对应小节。'],
  typeset: ['编译 PDF', '本机排版引擎生成讲义，按需更新目录页码。'],
  verify: ['检查文件', '检查排版引擎输出的 PDF 文件头。'],
  report: ['保存报告', '将审核意见与修订记录保存为可下载的文本。'],
  publish: ['保存讲义', '把生成的 PDF 保存至本次任务目录。'],
  downloads: ['提供下载', '工作台确认产物已就绪，提供讲义和可选的审核报告。'],
  end: ['结束', '本次生成已完成。清空任务前请下载需要保留的文件。']
};

// 读取生成器进入节点时写入的事件。已有任务的日志没有节点标记时，只使用可确认的进度。
function flowPosition(task, teaching) {
  const position = {id:'', section:0, total:0, pages:'', seen:new Set()};
  for (const line of task?.events || []) {
    const sub = /^第 \d+ 个子步骤 \[([a-z_]+)\]$/.exec(line);
    if (sub && Object.hasOwn(nodeInfo,sub[1])) {
      // 断点恢复有时会在写作或审核时才索取授权，确认后回到被暂停的任务。
      if (sub[1] !== 'authorize') position.id = sub[1];
      position.seen.add(sub[1]);
      continue;
    }
    const node = /^第 (\d+)(?:\/(\d+) 节| 步(?: · 共 (\d+) 节)?) \[([a-z_]+)\]$/.exec(line);
    if (node) {
      if (node[4] === 'writer') position.pages = '';
      position.id = node[4];
      position.seen.add(position.id);
      position.section = node[2] ? +node[1] : 0;
      position.total = +(node[2] || node[3] || 0);
      continue;
    }
    const total = /^(?:规划完成，共 |复核结束，准备编写 )(\d+) 节/.exec(line);
    const section = /^(编写|审核)第 (\d+) 节/.exec(line);
    if (total) position.total = +total[1];
    if (section) {
      position.id = section[1] === '编写' ? 'writer' : 'review';
      position.section = +section[2];
      if (position.id === 'writer') {
        const range = /课件第 (\d+)–(\d+) 页范围内，共 (\d+) 页/.exec(line);
        position.pages = range ? (range[1] === range[2] ? `课件第 ${range[1]} 页` : range[0]) : '';
      }
    } else if (line.startsWith('规划第 ')) position.id = teaching ? 'syllabus' : 'plan';
    else if (line.startsWith('规划复核')) position.id = 'refine_plan';
    else if (line.startsWith('正在排版')) position.id = 'material';
  }
  if (task?.state === 'ready' || (['canceled','canceling'].includes(task?.state) && task?.events?.at(-1)?.endsWith('[authorize]'))) {
    position.pausedAt = position.id;
    position.id = 'authorize';
  }
  if (task?.state === 'uploading' || (task && !position.id)) position.id = 'upload';
  if (task?.state === 'done') position.id = 'end';
  return position;
}

// 每轮执行有独立的标记。只把诊断字段写入历史，任务访问标识仍只保留在当前标签页。
const failureKey = 'renector.failures.v1';
let failures = [], attempt;
function beginAttempt(number = 1) {
  attempt = {number, started:Date.now(), recorded:false, tag:crypto.randomUUID()};
}
function diagnostic(value) {
  return String(value || '').replace(/[\r\n\u0000-\u001f\u202a-\u202e\u2066-\u2069]+/g,' ')
    .replace(/(?:bearer\s+|(?:api[_ -]?key|authorization|token)\s*[:=]\s*|sk-)[^\s，。；]+/gi,'[已隐藏]')
    .replace(/(?:https?:\/\/|[a-z]:[\\/]|\\\\|\/(?:home|Users|tmp|var)\/)[^，。；）]*/gi,'[本机地址已隐藏]')
    .slice(0, 400);
}
function failureText(entry) {
  return [entry.heading, entry.when, entry.context, entry.error, '', '停止前的运行记录',
    ...entry.events].join('\n');
}
function renderFailures() {
  $('failureCount').textContent = failures.length;
  $('failureCount').hidden = !failures.length;
  $('noFailures').hidden = !!failures.length;
  $('downloadFailures').hidden = $('forgetFailures').hidden = !failures.length;
  $('failureList').replaceChildren();
  if ($('failureHistory').hidden) return;
  for (const [index, entry] of failures.entries()) {
    const details = document.createElement('details');
    details.open = index === 0;
    const summary = document.createElement('summary');
    summary.textContent = entry.heading;
    const meta = document.createElement('small');
    meta.textContent = `${entry.when} · ${entry.name}`;
    const error = document.createElement('strong');
    error.textContent = entry.error;
    summary.append(meta, error);
    const context = document.createElement('p');
    context.textContent = entry.context;
    const body = document.createElement('pre');
    body.tabIndex = 0;
    body.setAttribute('aria-label','停止前的运行记录');
    body.textContent = entry.events.join('\n');
    details.ontoggle = () => { if (details.open) body.scrollTop = body.scrollHeight; };
    const copy = document.createElement('button');
    copy.textContent = '复制报错详情';
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(failureText(entry));
        copy.textContent = '已复制';
      } catch { copy.textContent = '未能复制，请使用下载全部日志'; }
    };
    details.append(summary, context, copy, body);
    $('failureList').append(details);
  }
}
function loadFailures() {
  try {
    const list = JSON.parse(localStorage.getItem(failureKey) || '[]');
    failures = Array.isArray(list) ? list.filter(item => Array.isArray(item?.events)).slice(0,50) : [];
  } catch { $('storageWarning').hidden = false; }
  renderFailures();
}
function saveFailures() {
  try {
    if (failures.length) localStorage.setItem(failureKey,JSON.stringify(failures));
    else localStorage.removeItem(failureKey);
    $('storageWarning').hidden = true;
  } catch { $('storageWarning').hidden = false; }
  renderFailures();
}
function recordFailure(task) {
  if (attempt.recorded) return;
  attempt.recorded = true;
  if (failures.some(item => item.tag === attempt.tag)) return;
  const pos = flowPosition(task, task.settings?.teaching);
  const section = pos.section ? `第 ${pos.section}${pos.total ? '/' + pos.total : ''} 节` : '';
  const heading = [nodeInfo[pos.id]?.[0] || '任务中断', section, `第 ${attempt.number} 次运行`].filter(Boolean).join(' · ');
  const now = new Date();
  const context = [task.settings?.teaching ? '教学模式' : '经典模式', task.settings?.review ? '开启审核' : '关闭审核',
    task.settings?.refine && '规划复核', diagnostic(config?.model), task.pages && `${task.pages} 页材料`,
    pos.pages, task.maximum && `请求上限 ${task.maximum} 次`,
    attempt.started && `运行 ${Math.max(0,Math.round((now - attempt.started)/1000))} 秒`].filter(Boolean).join(' · ');
  const events = (task.events || []).slice(-50).map(diagnostic);
  failures.unshift({tag:attempt.tag, heading, when:now.toLocaleString('zh-CN',{hour12:false}), context,
    name:diagnostic(file?.name?.split(/[\\/]/).pop()), error:diagnostic(task.error || '生成失败'),
    events:events.length ? events : ['未收到运行记录']});
  failures.length = Math.min(failures.length,50);
  saveFailures();
}
window.addEventListener('storage', event => {
  if (event.key === failureKey || event.key === null) loadFailures();
});

let diagramKey = '', selectedNode = '';
function describeNode(id) {
  selectedNode = id;
  $('nodeInfo').hidden = !id;
  if (id) $('nodeText').textContent = `${nodeInfo[id][0]} · ${id}　${nodeInfo[id][1]}`;
  for (const el of $('steps').querySelectorAll('button')) el.setAttribute('aria-expanded', String(el.dataset.node === id));
}

// 进度条与执行图共用分组。节点按执行顺序放入 DOM，键盘导航与连线方向一致。
function buildDiagram(phases) {
  const container = $('route');
  container.replaceChildren();
  phases.forEach((ids, i) => {
    const lane = document.createElement('div');
    const name = $('milestones').children[i].textContent;
    lane.className = 'lane';
    lane.setAttribute('role', 'group');
    lane.setAttribute('aria-label', name);
    lane.innerHTML = `<div class="phase" aria-hidden="true"><b>0${i+1}</b>${name}</div>`;
    const positions = [...ids];
    if (ids.includes('coverage')) positions.splice(ids.indexOf('coverage'), 0, 'more');
    positions.forEach((id, slot) => {
      const el = document.createElement(id === 'more' ? 'div' : 'button');
      el.style.gridArea = 'n' + slot;
      if (id === 'more') {
        el.className = 'decision';
        el.innerHTML = '<svg aria-hidden="true" viewBox="0 0 120 64" preserveAspectRatio="none"><path d="M60 1 119 32 60 63 1 32Z"/></svg><span>还有<br>下一节？</span>';
      } else {
        el.dataset.node = id;
        el.type = 'button';
        el.textContent = nodeInfo[id][0];
        el.setAttribute('aria-controls','nodeInfo');
        el.onclick = () => describeNode(selectedNode === id ? '' : id);
      }
      lane.append(el);
    });
    container.append(lane);
  });
  describeNode('');
}

// 用实际节点边界定位正交箭头。分支标签留在线段旁，避免横穿文字。
function drawLinks() {
  const svg = $('links'), box = svg.getBoundingClientRect();
  if (!box.width) return;
  const nodes = [...$('route').querySelectorAll('button,.decision')];
  const points = nodes.map(el => {
    const r = el.getBoundingClientRect();
    return {id:el.dataset.node || 'more', x:r.left-box.left+r.width/2, y:r.top-box.top+r.height/2,
      w:r.width/2, h:r.height/2, done:el.classList.contains('done'), skip:el.classList.contains('skipped')};
  });
  svg.replaceChildren();
  function add(tag, attrs) {
    const el = document.createElementNS(svg.namespaceURI,tag);
    for (const [key,value] of Object.entries(attrs)) el.setAttribute(key,value);
    svg.append(el);
    return el;
  }
  function connect(a,b,loop=false) {
    const vertical = Math.abs(a.x-b.x) < 1;
    const dx = vertical ? 0 : Math.sign(b.x-a.x), dy = vertical ? Math.sign(b.y-a.y) : 0;
    const x = a.x + dx*a.w, y = a.y + dy*a.h;
    const endX = b.x - dx*(b.w+3), endY = b.y - dy*(b.h+3);
    const cls = loop ? 'loop' : a.skip || b.skip ? 'bypass' : a.done ? 'past' : '';
    add('path', {d:`M${x} ${y} L${endX} ${endY}`, class:cls});
    add('path', {d:'M-5 -3 L0 0 -5 3', transform:`translate(${endX} ${endY}) rotate(${Math.atan2(dy,dx)*180/Math.PI})`, class:cls+' tip'});
    if (a.id === 'more') {
      const text = add('text', {x:(x+endX)/2 + (loop ? 13 : 0), y:(y+endY)/2 + (loop ? 4 : -7)});
      text.textContent = loop ? '是' : '否';
    }
  }
  for (let i=1; i<points.length; i++) connect(points[i-1],points[i]);
  const gate = points.find(p => p.id === 'more');
  if (gate) connect(gate, points.find(p => p.id === 'writer'), true);
}
new ResizeObserver(drawLinks).observe($('steps'));

function paintGraph() {
  const teaching = planOption() === 'teaching' && $('teaching').checked;
  const refine = planOption() === 'refine' && $('teaching').checked;
  const review = $('review').checked;
  const phases = [
    ['start','upload','import','extract','render','crop','dedupe','knowledge'],
    teaching ? ['overview','authorize','syllabus'] : ['authorize','plan','refine_plan'],
    ['chapters','writer','review','revision','coverage'],
    ['material','match','typeset','verify','report','publish','downloads','end']
  ];
  const route = phases.flat();
  const key = route.join('/');
  if (diagramKey !== key) {
    diagramKey = key;
    buildDiagram(phases);
  }
  const pos = flowPosition(job, teaching);
  const state = job?.state;
  const nodes = [...$('route').querySelectorAll('button')];
  const index = route.indexOf(pos.id);
  const skip = new Set();
  if (!review) { skip.add('review'); skip.add('report'); }
  if (!review || !teaching) skip.add('revision');
  if (!refine) skip.add('refine_plan');
  if (skippedCrop) skip.add('crop');
  if (skippedAuthorization) skip.add('authorize');
  if (pos.seen.has('render') && index > route.indexOf('dedupe') && !pos.seen.has('dedupe')) skip.add('dedupe');
  const events = job?.events || [];
  const recovery = state === 'running' && /^第 [12]\/2 次(模型纠错|网络重试) · /.exec(events.at(-1));
  const summary = state === 'done' && events.find(line => /^有 \d+ 次本地修复、/.test(line));
  const incomplete = summary && !/、0 节审核不完整。$/.test(summary);
  const status = recovery?.[1] || {ready:'等待确认',failed:'失败',canceled:'已取消',canceling:'取消中'}[state] || '执行中';
  const stopped = ['failed','canceled','canceling'].includes(state);
  const activePhase = phases.findIndex(ids => ids.includes(pos.pausedAt || pos.id));
  [...$('milestones').children].forEach((el,i) => {
    const done = state === 'done' || i < activePhase;
    el.className = done ? 'done' : i !== activePhase ? '' : stopped ? 'stopped' : 'current';
    if (!done && i === activePhase) el.setAttribute('aria-current','step'); else el.removeAttribute('aria-current');
    $('route').children[i].classList.toggle('active', !done && i === activePhase);
  });
  nodes.forEach((el,i) => {
    const skipped = skip.has(el.dataset.node);
    const beforeAuth = el.dataset.node === 'authorize' && state === 'preparing' && !pos.seen.has('authorize');
    const done = state === 'done' || (!beforeAuth && (i < index || (pos.pausedAt && i < route.indexOf(pos.pausedAt) && i !== index)));
    const current = !done && i === index;
    el.className = skipped ? 'skipped' : done ? 'done' : current ? stopped ? 'stopped' : state === 'ready' ? 'paused' : 'current' : '';
    if (current && recovery) el.classList.add('recovering');
    if (current) el.setAttribute('aria-current','step'); else el.removeAttribute('aria-current');
    el.setAttribute('aria-label', `${el.textContent}，${skipped ? '跳过' : done ? '已执行' : current ? status : '未执行'}`);
  });
  $('exception').hidden = !stopped;
  $('interrupt').textContent = `${nodeInfo[pos.id]?.[0] || '任务'} · ${status}`;
  $('locate').hidden = index < 0 || state === 'done';
  $('route').querySelector('.decision').classList.toggle('done', index >= route.indexOf('coverage'));
  drawLinks();
  const section = pos.section && ['writer','review','revision'].includes(pos.pausedAt || pos.id) ?
    `第 ${pos.section}${pos.total ? ' / ' + pos.total : ''} 节` : '';
  const active = index >= 0 && state !== 'done';
  const title = active ? [section,nodeInfo[pos.id][0],status].filter(Boolean).join(' · ') :
    state === 'done' && pos.total ? `已导出全部 ${pos.total} 节` : job?.detail || '';
  $('live').hidden = !job;
  const detail = [title, section && pos.pages, recovery && events.at(-1), summary,
    incomplete && '部分小节审核不完整，请查看审核报告。'].filter(Boolean).join('\n');
  if ($('detail').textContent !== detail) $('detail').textContent = detail;
  $('badge').dataset.state = recovery || incomplete ? 'attention' : state || '';
  if (recovery || incomplete) $('badge').textContent = recovery ? status : '已生成 · 待核对';
  $('recovery').hidden = !recovery;
  $('recovery').textContent = recovery ? [section, nodeInfo[pos.id]?.[0], events.at(-1)].filter(Boolean).join(' · ') : '';
  $('log').hidden = !job?.events?.length;
}

function paint() {
  const state = job?.state;
  const busy = !!job && !terminal.includes(state);
  const finished = state === 'done';
  const retry = state === 'failed' || state === 'canceled';
  const stop = busy && state !== 'ready';
  document.querySelector('.grid').classList.toggle('busy', busy);
  $('result').hidden = !finished;
  $('drop').hidden = finished;
  $('drop').disabled = !!job;
  $('drop').classList.toggle('loaded', !!file);
  $('select').hidden = !!job;
  $('select').lastChild.textContent = file ? '重新选择' : '选择课件';
  $('filename').textContent = file?.name || '拖放课件到这里';
  $('filemeta').textContent = file ? `${(file.size/1048576).toFixed(2)} MB · PowerPoint` : '支持 .pptx 格式，单个文件不超过 100 MB';
  $('clear').hidden = !file || (busy && state !== 'ready') || finished;
  $('clear').textContent = state === 'ready' ? '取消并更换课件' : job ? '清空任务' : '移除';
  paintOptions();
  $('key').disabled = finished || state === 'running' || state === 'canceling';
  $('eye').disabled = $('key').disabled;
  $('badge').classList.toggle('active', busy || finished);
  $('badge').textContent = labels[state] || (file ? '准备就绪' : '等待导入');
  paintGraph();
  $('start').classList.toggle('stop',stop);
  $('start').disabled = !config?.installed || sending || ['uploading','canceling'].includes(state);
  $('start').querySelector('span').textContent = finished ? '清空任务' : retry ? '重试本次任务' :
    state === 'ready' ? '确认请求上限' : state === 'uploading' ? '正在导入…' : stop ? '取消生成' : '开始精研';
  $('start').querySelector('use').setAttribute('href',stop || finished ? '#close' : '#star');
  $('cost').textContent = finished ? '请先下载结果，清空后将删除本次临时文件' : retry ? '保留已校验的进度，可继续生成' :
    state === 'ready' ? '仅完成本地解析，还没有发送新请求' : stop ? '取消无法撤回已发送的模型请求' : '先在本机解析，确认请求上限后再调用模型';
  if (finished) {
    $('summary').textContent = `${file.name} · ${job.pages} 页${job.settings.teaching ? '可见材料' : '文字材料'}`;
    $('report').hidden = $('preview').hidden = !job.files.includes('review');
  }
}
function select(files) {
  if (job || !files.length) return;
  if (files.length !== 1 || !/\.pptx$/i.test(files[0].name)) return warn('请选择一份 .pptx 课件，旧版 PPT 请先另存为 PPTX。');
  if (!files[0].size || files[0].size > 100*1048576) return warn('课件不能为空或超过 100 MB。');
  file = files[0]; warn(); paint();
}
function confirmGeneration() {
  $('target').textContent = `${config.model} · ${config.endpoint}`;
  const budget = job.events.find(line => /^有 \d+ 次自动恢复额度/.test(line));
  $('estimate').textContent = `将发送 ${job.pages} 页的${job.settings.teaching ? '可见文字、表格和图页标题' : '可见文字和表格'}，合计最多 ${job.maximum} 次文字请求。` + (budget || '');
  $('notice').textContent = '课件中的图片保留在本机。' + $('planGuide').textContent + $('reviewGuide').textContent +
    (budget ? '网络重试和模型纠错也可能计费。' + (job.settings.review ? '审核重试仍失败时可保留初稿，并在报告中标注。' : '') : '');
  show('confirm','确认模型调用');
}
function update(next) {
  clearTimeout(timer);
  const previous = job?.state;
  if (next?.id && (!attempt || (job?.id && next.id !== job.id))) beginAttempt();
  if (next?.id && terminal.includes(previous) && !terminal.includes(next.state)) beginAttempt(attempt.number + 1);
  if (!next && config?.teaching && planOption() === 'refine') $('teaching').checked = true;
  // 服务器只保留最近 50 条事件。长任务仅需记住可选分支是否跳过，不保存正文或密钥。
  if (!next || next.id !== job?.id || (next.state === 'preparing' && terminal.includes(previous))) {
    skippedCrop = skippedAuthorization = false;
  }
  job = next;
  if (job?.id) {
    const {seen} = flowPosition(job, job.settings?.teaching);
    if (seen.has('render') && seen.has('dedupe')) skippedCrop = !seen.has('crop');
    if (seen.has('authorize') || ['running','ready'].includes(job.state)) skippedAuthorization = false;
    else if (seen.has('import') && seen.has('verify') && job.events.some(line => line.startsWith('已恢复本地进度'))) skippedAuthorization = true;
    if (job.state === 'failed') recordFailure(job);
    try {
      sessionStorage.setItem(saved, JSON.stringify({id:job.id,name:file.name,size:file.size,skippedCrop,skippedAuthorization,attempt}));
    } catch { $('storageWarning').hidden = false; }
  }
  else {
    attempt = null;
    try { sessionStorage.removeItem(saved); } catch { $('storageWarning').hidden = false; }
  }
  paint(); warn(job?.error);
  if (!job) return;
  if (job.state === 'ready' && previous !== 'ready' && $('key').value && !$('modal').open) confirmGeneration();
  if (job.state === 'ready' && !$('key').value) $('key').focus();
  if (job.state === 'running' && previous !== 'running') $('locate').click();
  if (job.state === 'done') { $('key').value = ''; $('result').scrollIntoView({block:'nearest'}); }
  if (['preparing','running','canceling'].includes(job.state)) timer = setTimeout(poll, 750);
}
async function poll() {
  if (waiting || sending || !job?.id) return;
  waiting = true;
  const old = job;
  try {
    const next = await request(path(''));
    if (!sending && old === job) update(next);
  } catch (error) {
    if (!sending && old === job) {
      if (error.status === 404) { file = null; update(null); }
      else timer = setTimeout(poll, 3000);
      warn(error.message);
    }
  } finally { waiting = false; }
}
async function action(name) {
  if (sending) return;
  sending = true;
  clearTimeout(timer); warn(); mask(); paint();
  try {
    if (name === 'delete') {
      if (job?.state === 'ready') await request(path('/cancel'), '');
      if (job) await request(path('/delete'), '');
      file = null; $('file').value = ''; $('key').value = ''; update(null);
    } else if (name === 'upload') {
      beginAttempt();
      const option = planOption();
      const settings = {[option]:$('teaching').checked,review:$('review').checked};
      job = {state:'uploading',stage:0,detail:'正在导入本地课件',settings}; paint();
      update(await request(`/api/jobs?${option}=${+settings[option]}&review=${+settings.review}`,file));
    } else if (name === 'authorize') {
      const pending = request(path('/authorize'), $('key').value.trim());
      $('key').value = ''; update(await pending);
    } else {
      if (name === 'cancel') $('key').value = '';
      update(await request(path('/' + name),''));
    }
  } catch (error) {
    if (name === 'upload' && [400,413].includes(error.status)) recordFailure({...job,error:error.message});
    if (!job?.id || error.status === 404) { if (job?.id) file = null; update(null); }
    else timer = setTimeout(poll, 1200);
    warn(error.message);
  } finally { sending = false; paint(); }
}
function start() {
  if (!file) { $('file').click(); return; }
  if (job?.state === 'done') {
    if (window.confirm('确定清空？本次课件、PDF、审核报告和临时进度将从工作台删除。')) action('delete');
    return;
  }
  if (job && !terminal.includes(job.state) && job.state !== 'ready') return action('cancel');
  if (job && terminal.includes(job.state)) return action('retry');
  if (!/^[!-~]{1,4096}$/.test($('key').value.trim())) {
    warn('请输入模型服务的 API Key，不要包含空格或换行。'); $('key').focus(); return;
  }
  warn(); mask();
  if (!job) action('upload'); else confirmGeneration();
}
async function getFile(kind, preview = false) {
  try {
    const base = file.name.replace(/\.pptx$/i,'');
    const blob = await request(path('/files/' + kind), undefined, true);
    if (preview) return show('text','讲义审核报告',await blob.text());
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = base + (kind === 'pdf' ? '-精研讲义.pdf' : '-审核报告.txt');
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  } catch (e) { warn(e.message); }
}
$('guide').onclick = () => show('instructions','使用说明');
$('failures').onclick = () => { show('failureHistory','报错日志'); renderFailures(); };
$('forgetFailures').onclick = () => {
  if (!window.confirm('清空本浏览器保存的全部报错日志？当前任务和生成进度将保留。')) return;
  failures = [];
  saveFailures();
};
$('downloadFailures').onclick = () => {
  const text = failures.map(failureText).join('\n\n────────────────────────\n\n');
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob(['\ufeff',text],{type:'text/plain;charset=utf-8'}));
  link.download = '精研讲义-报错日志.txt';
  $('failureHistory').append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href),30000);
};
$('locate').onclick = () => $('route').querySelector('[aria-current]')?.scrollIntoView({block:'center'});
$('hideInfo').onclick = () => { $('steps').querySelector('[aria-expanded=true]')?.focus(); describeNode(''); };
$('dismiss').onclick = $('back').onclick = () => $('modal').close();
$('send').onclick = () => { $('modal').close(); action('authorize'); };
$('log').onclick = () => show('text','最近的运行记录',job.events.map(line =>
  line.replace(/ \[([a-z_]+)\]$/, (match,id) => ` · ${id === 'chapters' ? '逐节循环' : nodeInfo[id]?.[0] || id} [${id}]`)
).join('\n'));
$('pdf').onclick = () => getFile('pdf');
$('report').onclick = () => getFile('review');
$('preview').onclick = () => getFile('review',true);
$('file').onchange = e => { select(e.target.files); e.target.value = ''; };
$('drop').onclick = () => $('file').click();
$('clear').onclick = () => action('delete');
$('start').onclick = start;
$('teaching').onchange = $('review').onchange = paint;
$('key').onkeydown = e => {
  if (e.key === 'Enter' && !$('start').disabled && (!job || ['ready','canceled','failed'].includes(job.state))) start();
};
$('eye').onclick = () => {
  if ($('key').type === 'text') return mask();
  $('key').type = 'text'; $('eye').setAttribute('aria-pressed','true'); $('eye').setAttribute('aria-label','隐藏密钥');
};
for (const name of ['dragover','drop']) window.addEventListener(name,e => e.preventDefault());
$('drop').ondragover = () => { if (!job) $('drop').classList.add('drag'); };
$('drop').ondragleave = () => $('drop').classList.remove('drag');
$('drop').ondrop = e => { $('drop').classList.remove('drag'); select(e.dataTransfer.files); };
async function init() {
  loadFailures();
  paint();
  try {
    config = await request('/api/config');
    $('model').textContent = config.model;
    $('host').textContent = new URL(config.endpoint).hostname;
    $('model').title = config.endpoint;
    $('online').textContent = config.installed ? '本地服务已连接' : '生成器未安装';
    $('online').classList.toggle('ok',config.installed);
    let last;
    try { last = JSON.parse(sessionStorage.getItem(saved)); } catch { $('storageWarning').hidden = false; }
    if (last) {
      file = last;
      attempt = last.attempt;
      skippedCrop = !!last.skippedCrop;
      skippedAuthorization = !!last.skippedAuthorization;
      job = {id:last.id};
      await poll();
    }
    else paint();
    if (!config.installed && !job) warn('未找到精研版生成器，请先编译 Release。');
  } catch (e) { $('online').textContent = '连接失败'; warn(e.message); }
}
init();
