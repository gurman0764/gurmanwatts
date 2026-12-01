/* ==========================================================
   Overlap - frontend (plain JavaScript, no build step)
   ========================================================== */
(() => {
  'use strict';

  // ---------- Constants ----------
  const CAT_COLORS = {
    'Travel': '#2f5bff',
    'Adventure': '#ff5a36',
    'Food & Drink': '#e8a317',
    'Learning': '#8a4dff',
    'Fitness': '#0c8f5f',
    'Creative': '#e0409a',
    'Money & Home': '#2a9bb5',
    'Giving Back': '#d9483b',
    'Just for Fun': '#6b7487',
  };
  const CATEGORIES = Object.keys(CAT_COLORS);
  const SUGGESTIONS = [
    ['Watch the sunrise at Tiger Hill', 'Travel'],
    ['Learn to scuba dive in the Andamans', 'Adventure'],
    ['Cook a full thali together', 'Food & Drink'],
    ['Run a 10K', 'Fitness'],
    ['Start a small garden', 'Creative'],
  ];
  const KIND_LABEL = { exact: 'Exact match', close: 'Same dream, different words', similar: 'Similar wording' };
  const POLL_MS = 6000;

  // ---------- Tiny helpers ----------
  const $ = (sel, root = document) => root.querySelector(sel);
  const SVG_NS = 'http://www.w3.org/2000/svg';

  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k === 'vars') for (const [name, val] of Object.entries(v)) el.style.setProperty(name, val);
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  function s(tag, attrs, text) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
    if (text != null) el.textContent = text;
    return el;
  }

  function store(key, value) {
    try {
      if (value === undefined) return localStorage.getItem(key);
      if (value === null) localStorage.removeItem(key);
      else localStorage.setItem(key, value);
    } catch (e) { /* storage blocked: the site still works for this visit */ }
    return null;
  }

  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const trunc = (str, n) => (str.length > n ? str.slice(0, n - 1) + '…' : str);
  const fmtDate = (iso) => {
    if (!iso) return '';
    const d = new Date(iso.length === 10 ? iso + 'T00:00:00' : iso);
    return isNaN(d) ? '' : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
  };

  let toastTimer = null;
  function toast(msg) {
    const el = $('#toast');
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 2600);
  }

  // ---------- State ----------
  let token = store('overlap_token');
  let state = null;
  let stateJson = '';
  let tab = 'list';
  let selectedCat = CATEGORIES[0];
  let plan = null;
  let saveTimer = null;
  let saveSeq = 0;

  async function api(method, path, body) {
    const res = await fetch(path, {
      method,
      headers: Object.assign({ 'Content-Type': 'application/json' }, token ? { Authorization: 'Bearer ' + token } : {}),
      body: body ? JSON.stringify(body) : undefined,
    });
    let data = {};
    try { data = await res.json(); } catch (e) { /* empty body */ }
    if (!res.ok) {
      const err = new Error(data.error || 'Something went wrong. Please try again.');
      err.status = res.status;
      throw err;
    }
    return data;
  }

  // ---------- Screens ----------
  function showLanding() {
    $('#app').hidden = true;
    $('#landing').hidden = false;
    window.scrollTo(0, 0);
  }

  function showApp() {
    $('#landing').hidden = true;
    $('#app').hidden = false;
  }

  function signOut() {
    token = null;
    state = null;
    stateJson = '';
    store('overlap_token', null);
    showLanding();
  }

  async function refresh() {
    try {
      const data = await api('GET', '/api/state');
      const json = JSON.stringify(data);
      if (json !== stateJson) {
        stateJson = json;
        state = data;
        render();
      }
      return true;
    } catch (e) {
      if (e.status === 401) { signOut(); toast('Please sign in again.'); }
      return false;
    }
  }

  // ---------- Landing forms ----------
  function setFormError(id, msg) {
    const el = $(id);
    el.textContent = msg || '';
    el.hidden = !msg;
  }

  async function enter(path, body, errorId) {
    setFormError(errorId, '');
    try {
      const data = await api('POST', path, body);
      token = data.token;
      store('overlap_token', token);
      await refresh();
      showApp();
      setTab('list');
      window.scrollTo(0, 0);
    } catch (e) {
      setFormError(errorId, e.message);
    }
  }

  $('#form-create').addEventListener('submit', (ev) => {
    ev.preventDefault();
    const name = $('#create-name').value.trim();
    if (!name) return setFormError('#create-error', 'Please enter your name.');
    enter('/api/rooms', { name }, '#create-error');
  });

  $('#form-join').addEventListener('submit', (ev) => {
    ev.preventDefault();
    const name = $('#join-name').value.trim();
    const code = $('#join-code').value.trim();
    if (!name) return setFormError('#join-error', 'Please enter your name.');
    if (code.length < 4) return setFormError('#join-error', 'Enter the room code your partner sent you.');
    enter('/api/join', { name, code }, '#join-error');
  });

  // ---------- App chrome ----------
  $('#sign-out').addEventListener('click', () => {
    if (confirm('Sign out? You can sign back in with your room code and name.')) signOut();
  });

  function copyCode() {
    const code = state ? state.room.code : '';
    if (!code) return;
    const done = () => toast('Room code ' + code + ' copied');
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(code).then(done, () => toast('Your room code is ' + code));
    } else {
      toast('Your room code is ' + code);
    }
  }
  $('#copy-code').addEventListener('click', copyCode);

  // Tabs
  function setTab(name) {
    tab = name;
    for (const btn of document.querySelectorAll('.tab')) {
      const on = btn.dataset.tab === name;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-selected', on ? 'true' : 'false');
      btn.tabIndex = on ? 0 : -1;
      $('#view-' + btn.dataset.tab).hidden = !on;
    }
  }
  const tabButtons = Array.from(document.querySelectorAll('.tab'));
  tabButtons.forEach((btn, i) => {
    btn.addEventListener('click', () => setTab(btn.dataset.tab));
    btn.addEventListener('keydown', (ev) => {
      if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') return;
      const next = tabButtons[(i + (ev.key === 'ArrowRight' ? 1 : -1) + tabButtons.length) % tabButtons.length];
      setTab(next.dataset.tab);
      next.focus();
    });
  });

  // ---------- Category picker ----------
  function buildCategoryPicker() {
    const box = $('#cat-picker');
    CATEGORIES.forEach((name, i) => {
      const input = h('input', { type: 'radio', name: 'cat', value: name, checked: i === 0 });
      input.addEventListener('change', () => { selectedCat = name; });
      box.append(h('label', { class: 'cat-chip' }, input, h('span', {}, h('i', { class: 'dot', vars: { '--dot': CAT_COLORS[name] } }), name)));
    });
  }

  function chooseCategory(name) {
    selectedCat = name;
    const input = document.querySelector('#cat-picker input[value="' + name.replace(/"/g, '') + '"]');
    if (input) input.checked = true;
  }

  // ---------- Adding dreams ----------
  $('#form-item').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const input = $('#item-text');
    const text = input.value.trim();
    setFormError('#item-error', '');
    if (text.length < 2) return setFormError('#item-error', 'Write a few words about your dream.');
    try {
      await api('POST', '/api/items', { text, category: selectedCat });
      input.value = '';
      await refresh();
      input.focus();
    } catch (e) {
      setFormError('#item-error', e.message);
    }
  });

  async function removeItem(item) {
    const m = state.matches.find((x) => x.mine.id === item.id);
    const msg = m && m.plan
      ? 'This dream has a shared plan. Removing it also deletes the plan. Continue?'
      : 'Remove "' + item.text + '" from your list?';
    if (!confirm(msg)) return;
    try {
      await api('DELETE', '/api/items/' + item.id);
      stateJson = '';
      await refresh();
    } catch (e) { toast(e.message); }
  }

  // ---------- Rendering ----------
  function miniVenn(p, partnerName) {
    const svg = s('svg', { viewBox: '0 0 300 150', role: 'img', 'aria-label': 'Your dreams, your partner\'s dreams and the dreams you share' });
    const defs = s('defs');
    const clip = s('clipPath', { id: 'mv-clip' });
    clip.append(s('circle', { cx: 110, cy: 75, r: 72 }));
    defs.append(clip);
    svg.append(
      defs,
      s('circle', { class: 'v-a', cx: 110, cy: 75, r: 72 }),
      s('circle', { class: 'v-b', cx: 190, cy: 75, r: 72 }),
      s('circle', { class: 'v-lens', cx: 190, cy: 75, r: 72, 'clip-path': 'url(#mv-clip)' }),
      s('text', { class: 'mv-count on-a', x: 74, y: 80 }, String(p.my_items)),
      s('text', { class: 'mv-count', x: 150, y: 80 }, String(p.matches)),
      s('text', { class: 'mv-count on-b', x: 226, y: 80 }, partnerName ? String(p.partner_items) : '?'),
      s('text', { class: 'mv-label on-circle', x: 74, y: 102 }, 'You'),
      s('text', { class: 'mv-label on-lens', x: 150, y: 102 }, 'shared'),
      s('text', { class: 'mv-label on-circle', x: 226, y: 102 }, partnerName ? trunc(partnerName, 8) : 'Partner'),
    );
    return h('div', { class: 'band-venn' }, svg);
  }

  function renderBand() {
    const p = state.progress;
    const partner = state.partner ? state.partner.name : null;
    const code = state.room.code;
    let title, body, extra = null;

    if (!partner) {
      title = 'Waiting for your partner';
      body = 'Share this code and they can join in seconds. Meanwhile, start writing your own list.';
      const msg = 'Join me on Overlap and let us find the bucket list dreams we share.\nRoom code: ' + code + '\n' + location.origin;
      extra = h('div', { class: 'invite' },
        h('button', { class: 'btn btn-ink btn-sm', type: 'button', onclick: copyCode }, 'Copy code ' + code),
        h('a', { class: 'btn btn-wa btn-sm', target: '_blank', rel: 'noopener', href: 'https://wa.me/?text=' + encodeURIComponent(msg) }, 'Send on WhatsApp'));
    } else if (p.matches > 0) {
      title = 'You and ' + partner + ' share ' + plural(p.matches, 'dream', 'dreams');
      body = p.plans_started
        ? plural(p.completed, 'dream', 'dreams') + ' done together, ' + p.steps_done + ' of ' + p.steps_total + ' plan steps ticked.'
        : 'Open the Matches tab and turn one into a plan.';
    } else if (p.partner_items === 0) {
      title = partner + ' has joined';
      body = 'They have not added any dreams yet. Matches appear as soon as both lists have something in common.';
    } else {
      title = 'No overlap yet';
      body = partner + ' has ' + plural(p.partner_items, 'dream', 'dreams') + ' on their list. Keep adding yours and shared ones will show up here.';
    }

    const box = $('#band');
    box.replaceChildren(miniVenn(p, partner), h('div', { class: 'band-text' }, h('h2', { text: title }), h('p', { text: body }), extra));
  }

  function renderList() {
    const items = state.items;
    const partner = state.partner ? state.partner.name : null;
    $('#privacy-note').textContent = partner
      ? partner + ' has ' + plural(state.progress.partner_items, 'dream', 'dreams') + ' on their list. You only see the ones you share.'
      : '';

    const body = $('#list-body');
    if (!items.length) {
      body.replaceChildren(h('div', { class: 'empty' },
        h('h3', { text: 'Your list is empty' }),
        h('p', { text: 'Add your first dream above. Big or small, it all counts. Need a nudge?' }),
        h('div', { class: 'suggest' }, SUGGESTIONS.map(([text, cat]) => h('button', {
          type: 'button',
          onclick: () => { $('#item-text').value = text; chooseCategory(cat); $('#item-text').focus(); },
        }, text)))));
      return;
    }

    const groups = CATEGORIES.map((cat) => [cat, items.filter((i) => i.category === cat)]).filter(([, list]) => list.length);
    body.replaceChildren(...groups.map(([cat, list]) => h('section', { class: 'cat-group' },
      h('div', { class: 'cat-head' }, h('i', { class: 'dot', vars: { '--dot': CAT_COLORS[cat] } }), cat, h('span', { class: 'count', text: String(list.length) })),
      list.map((item) => h('div', { class: 'item-row' },
        h('span', { class: 'item-text', text: item.text }),
        item.matched ? h('span', { class: 'flag', text: 'Matched' }) : null,
        h('button', { class: 'del-btn', type: 'button', 'aria-label': 'Remove ' + item.text, onclick: () => removeItem(item) }, '×'))))));
  }

  function lensGlyph() {
    const svg = s('svg', { viewBox: '0 0 44 28', width: 40, height: 26, 'aria-hidden': 'true' });
    svg.append(
      s('circle', { class: 'v-a', cx: 14, cy: 14, r: 12 }),
      s('circle', { class: 'v-b', cx: 30, cy: 14, r: 12 }),
      s('path', { class: 'v-lens', d: 'M22 4.1a12 12 0 0 1 0 19.8 12 12 0 0 1 0-19.8Z' }));
    return h('div', { class: 'lens-join' }, svg);
  }

  function bar(pct) {
    const fill = h('span');
    fill.style.width = Math.max(0, Math.min(100, pct)) + '%';
    return h('div', { class: 'bar', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': Math.round(pct) }, fill);
  }

  async function startPlan(m) {
    try {
      const created = await api('POST', '/api/plans', { mine_id: m.mine.id, theirs_id: m.theirs.id });
      stateJson = '';
      refresh();
      openPlan(created);
    } catch (e) { toast(e.message); }
  }

  function planStatus(m) {
    const pl = m.plan;
    if (!pl) {
      return h('div', { class: 'plan-status' }, h('button', { class: 'btn btn-ink btn-sm', type: 'button', onclick: () => startPlan(m) }, 'Plan it together'));
    }
    const pct = pl.steps_total ? (100 * pl.steps_done) / pl.steps_total : 0;
    return h('div', { class: 'plan-status' },
      bar(pct),
      h('div', { class: 'row' },
        pl.completed_at ? h('span', { class: 'done-chip', text: 'Done together ' + fmtDate(pl.completed_at) })
          : h('span', { text: pl.steps_done + ' of ' + pl.steps_total + ' steps' + (pl.target_date ? ' · by ' + fmtDate(pl.target_date) : '') }),
        h('button', { class: 'btn btn-ghost btn-sm', type: 'button', onclick: () => openPlan(pl.id) }, 'Open plan')));
  }

  function renderMatches() {
    const partner = state.partner ? state.partner.name : null;
    $('#badge-matches').textContent = String(state.matches.length);
    const body = $('#matches-body');

    if (!partner) {
      body.replaceChildren(h('div', { class: 'empty' }, h('h3', { text: 'No matches yet' }), h('p', { text: 'Matches appear once your partner has joined and added their own dreams.' })));
      return;
    }
    if (!state.matches.length) {
      body.replaceChildren(h('div', { class: 'empty' }, h('h3', { text: 'No overlap yet' }),
        h('p', { text: 'Nothing on both lists so far. Add more dreams and check back. We also catch different wording, like "Learn to surf" and "Surfing lessons".' })));
      return;
    }

    body.replaceChildren(h('div', { class: 'match-grid' }, state.matches.map((m) => h('article', { class: 'match-card' },
      h('div', { class: 'match-top' },
        h('span', { class: 'tag', text: m.category }),
        h('span', { class: 'kind kind-' + m.kind, text: KIND_LABEL[m.kind] + (m.kind === 'exact' ? '' : ' · ' + Math.round(m.score * 100) + '%') })),
      h('div', { class: 'quote quote-a' }, h('small', { text: 'You wrote' }), h('p', { text: m.mine.text })),
      lensGlyph(),
      h('div', { class: 'quote quote-b' }, h('small', { text: partner + ' wrote' }), h('p', { text: m.theirs.text })),
      planStatus(m)))));
  }

  function ring(pct) {
    const C = 2 * Math.PI * 52;
    const svg = s('svg', { viewBox: '0 0 120 120', 'aria-hidden': 'true' });
    svg.append(
      s('circle', { class: 'track', cx: 60, cy: 60, r: 52 }),
      s('circle', { class: 'fill', cx: 60, cy: 60, r: 52, 'stroke-dasharray': C.toFixed(2), 'stroke-dashoffset': (C * (1 - pct / 100)).toFixed(2) }));
    return h('div', { class: 'ring' }, svg, h('div', { class: 'ring-num' }, pct + '%', h('small', { text: 'of plan steps done' })));
  }

  function renderProgress() {
    const p = state.progress;
    const body = $('#progress-body');
    if (!state.partner || p.matches === 0) {
      body.replaceChildren(h('div', { class: 'empty' }, h('h3', { text: 'Nothing to track yet' }),
        h('p', { text: 'Once you share a dream with your partner and start a plan, your progress shows up here.' })));
      return;
    }

    const planned = state.matches.filter((m) => m.plan)
      .sort((a, b) => (!!a.plan.completed_at - !!b.plan.completed_at)
        || (b.plan.steps_done / (b.plan.steps_total || 1)) - (a.plan.steps_done / (a.plan.steps_total || 1)));
    const unplanned = state.matches.length - planned.length;

    const top = h('div', { class: 'progress-top' },
      h('div', { class: 'card ring-card' }, ring(p.percent)),
      h('div', { class: 'stat-grid' },
        h('div', { class: 'stat' }, h('strong', { text: String(p.matches) }), h('span', { text: 'Shared dreams' })),
        h('div', { class: 'stat' }, h('strong', { text: String(p.plans_started) }), h('span', { text: 'Plans started' })),
        h('div', { class: 'stat' }, h('strong', { text: p.steps_done + '/' + p.steps_total }), h('span', { text: 'Steps ticked off' })),
        h('div', { class: 'stat' }, h('strong', { text: String(p.completed) }), h('span', { text: 'Done together' }))));

    const list = planned.length
      ? h('div', { class: 'plan-list' }, planned.map((m) => {
        const pl = m.plan;
        const pct = pl.steps_total ? (100 * pl.steps_done) / pl.steps_total : 0;
        return h('button', { class: 'plan-row', type: 'button', onclick: () => openPlan(pl.id) },
          h('div', { class: 'head' }, h('span', { class: 'name', text: m.mine.text }), h('span', { class: 'tag', text: m.category })),
          bar(pct),
          h('span', { class: 'next', text: pl.completed_at ? 'Done together on ' + fmtDate(pl.completed_at) : 'Next: ' + (pl.next_step || 'all steps ticked') }));
      }))
      : h('div', { class: 'empty' }, h('p', { text: 'No plans yet. Open the Matches tab and start one.' }));

    body.replaceChildren(top,
      h('h3', { class: 'section-title', text: 'Your plans' }),
      list,
      unplanned ? h('p', { class: 'muted', text: plural(unplanned, 'match still needs', 'matches still need') + ' a plan.' }) : null);
  }

  function render() {
    if (!state) return;
    $('#room-code').textContent = state.room.code;
    renderBand();
    renderList();
    renderMatches();
    renderProgress();
  }

  // ---------- Plan dialog ----------
  const dlg = $('#plan-dialog');

  function planDone() {
    return plan.steps.length > 0 && plan.steps.every((st) => st.done);
  }

  function updatePlanProgress() {
    const total = plan.steps.length;
    const done = plan.steps.filter((st) => st.done).length;
    $('#plan-bar').style.width = (total ? (100 * done) / total : 0) + '%';
    $('#plan-count').textContent = done + ' of ' + total + ' steps done';
    const banner = $('#plan-done');
    banner.hidden = !planDone();
    if (planDone()) banner.textContent = 'You did it together. Time to celebrate.';
  }

  function renderSteps() {
    const list = $('#plan-steps');
    list.replaceChildren(...plan.steps.map((st, i) => {
      const check = h('input', { type: 'checkbox', 'aria-label': 'Mark step done', checked: st.done });
      const text = h('input', { class: 'step-text', type: 'text', maxlength: 140, value: st.text, 'aria-label': 'Step ' + (i + 1) });
      const li = h('li', { class: 'step-item' + (st.done ? ' done' : '') }, check, text,
        h('button', { class: 'del-btn', type: 'button', 'aria-label': 'Remove step', onclick: () => { plan.steps.splice(i, 1); renderSteps(); scheduleSave(); } }, '×'));
      check.addEventListener('change', () => {
        st.done = check.checked;
        li.classList.toggle('done', st.done);
        updatePlanProgress();
        scheduleSave();
      });
      text.addEventListener('input', () => { st.text = text.value; scheduleSave(); });
      text.addEventListener('blur', () => { if (!text.value.trim()) { plan.steps.splice(i, 1); renderSteps(); scheduleSave(); } });
      return li;
    }));
    updatePlanProgress();
  }

  function fillPlan(data) {
    plan = data;
    $('#plan-cat').textContent = data.category;
    $('#plan-title').textContent = data.title;
    const same = data.mine_text.trim().toLowerCase() === data.theirs_text.trim().toLowerCase();
    $('#plan-words').textContent = same
      ? 'You both wrote this.'
      : 'You wrote “' + data.mine_text + '”. ' + data.partner_name + ' wrote “' + data.theirs_text + '”.';
    $('#plan-date').value = data.target_date || '';
    $('#plan-budget').value = data.budget == null ? '' : data.budget;
    $('#plan-notes').value = data.notes || '';
    $('#plan-saved').textContent = ' ';
    renderSteps();
  }

  async function openPlan(planOrId) {
    try {
      const data = typeof planOrId === 'object' ? planOrId : await api('GET', '/api/plans/' + planOrId);
      fillPlan(data);
      if (!dlg.open) dlg.showModal();
    } catch (e) { toast(e.message); }
  }

  function scheduleSave() {
    $('#plan-saved').textContent = 'Saving…';
    clearTimeout(saveTimer);
    saveTimer = setTimeout(savePlan, 600);
  }

  async function savePlan() {
    if (!plan) return;
    clearTimeout(saveTimer);
    saveTimer = null;
    const seq = ++saveSeq;
    const budget = $('#plan-budget').value;
    try {
      const saved = await api('PUT', '/api/plans/' + plan.id, {
        steps: plan.steps.filter((st) => st.text.trim()).map((st) => ({ text: st.text.trim(), done: !!st.done })),
        target_date: $('#plan-date').value || null,
        budget: budget === '' ? null : Number(budget),
        notes: $('#plan-notes').value,
      });
      if (seq === saveSeq) {
        plan.completed_at = saved.completed_at;
        $('#plan-saved').textContent = 'Saved';
      }
    } catch (e) {
      $('#plan-saved').textContent = 'Could not save';
      toast(e.message);
    }
  }

  $('#form-step').addEventListener('submit', (ev) => {
    ev.preventDefault();
    const input = $('#step-text');
    const text = input.value.trim();
    if (!text || !plan || plan.steps.length >= 20) return;
    plan.steps.push({ text, done: false });
    input.value = '';
    renderSteps();
    scheduleSave();
  });
  ['#plan-date', '#plan-budget', '#plan-notes'].forEach((id) => $(id).addEventListener('input', scheduleSave));
  $('#plan-close').addEventListener('click', () => dlg.close());
  dlg.addEventListener('click', (ev) => { if (ev.target === dlg) dlg.close(); });
  dlg.addEventListener('close', async () => {
    if (saveTimer) await savePlan();
    plan = null;
    stateJson = '';
    refresh();
  });

  // ---------- Start ----------
  buildCategoryPicker();

  setInterval(() => {
    if (!token || document.hidden || dlg.open || $('#app').hidden) return;
    refresh();
  }, POLL_MS);

  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && token && !dlg.open && !$('#app').hidden) refresh();
  });

  (async function init() {
    if (token && (await refresh())) {
      showApp();
      setTab('list');
    } else {
      showLanding();
    }
  })();
})();
