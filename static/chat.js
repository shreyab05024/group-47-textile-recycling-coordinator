const form = document.querySelector('#chat-form');
const input = document.querySelector('#message');
const send = document.querySelector('#send');
const clear = document.querySelector('#clear');
const messages = document.querySelector('#messages');
const progress = document.querySelector('#progress');
const modeBadge = document.querySelector('#mode');
const healthBadge = document.querySelector('#health');
const batchesBody = document.querySelector('#batches');
const batchSummary = document.querySelector('#batch-summary');
const lots = document.querySelector('#output-lots');
const approval = document.querySelector('#approval');
const filter = document.querySelector('#filter');

const STATUS_LABELS = {
  success: 'Success',
  simulated: 'Simulated',
  pending_approval: 'Pending approval',
  failed: 'Failed',
  clarification: 'Need more info',
};
const MODE_LABELS = {
  demo: 'Rule-based interpreter',
  ollama: 'Qwen3 via Ollama',
  fallback: 'Fallback: rule-based (model failed)',
};
const transcript = [];
let chatGeneration = 0;
let latestRecords = { batches: [], output_lots: [] };

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function addMessage(text, role, status) {
  const article = el('article', `msg ${role}`);
  if (role === 'assistant' && STATUS_LABELS[status]) {
    article.append(el('span', `tag ${status}`, STATUS_LABELS[status]));
  }
  article.append(document.createTextNode(text));
  messages.append(article);
  messages.scrollTop = messages.scrollHeight;
  transcript.push({ role, status: status || null, text, at: new Date().toISOString() });
}

const kg = value => `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 3 })} kg`;
const pretty = value => value.toLowerCase().replaceAll('_', ' ');

function traceButton(id, kind) {
  const button = el('button', 'link', 'Trace');
  button.type = 'button';
  button.setAttribute('aria-label', `Trace ${kind} ${id}`);
  button.addEventListener('click', () => traceRecord(id, kind));
  return button;
}

async function traceRecord(id, kind) {
  const generation = chatGeneration;
  try {
    const response = await fetch(`trace/${encodeURIComponent(id)}?kind=${encodeURIComponent(kind)}`);
    const result = await response.json();
    if (generation === chatGeneration) {
      addMessage(`Trace ${id}: ${result.message}`, 'assistant', result.status);
    }
  } catch {
    if (generation === chatGeneration) {
      addMessage('The connection was interrupted. Check the records before trying again.', 'assistant', 'failed');
    }
  }
}

function renderBatches() {
  const wanted = filter.value;
  const rows = latestRecords.batches.filter(b => !wanted || b.status === wanted);
  const ready = latestRecords.batches.filter(b => b.status === 'AVAILABLE').length;
  batchSummary.textContent = `${latestRecords.batches.length} registered, ${ready} available to mix`;
  if (!rows.length) {
    const row = el('tr');
    const cell = el('td', 'empty', 'No batches to show.');
    cell.colSpan = 5;
    row.append(cell);
    batchesBody.replaceChildren(row);
    return;
  }
  batchesBody.replaceChildren(...rows.map(batch => {
    const row = el('tr');
    const idCell = el('th', '', batch.id);
    idCell.scope = 'row';
    const status = el('td');
    status.append(el('span', `pill ${batch.status}`, pretty(batch.status)));
    const traceCell = el('td');
    traceCell.append(traceButton(batch.id, 'batch'));
    row.append(idCell, el('td', '', pretty(batch.classification)), status, el('td', 'num', kg(batch.weight_kg)), traceCell);
    return row;
  }));
}

function renderLots() {
  if (!latestRecords.output_lots.length) {
    lots.replaceChildren(el('p', 'empty', 'No output lots recorded.'));
    return;
  }
  lots.replaceChildren(...latestRecords.output_lots.map(lot => {
    const item = el('article', 'lot');
    const mix = Object.entries(lot.composition || {}).map(([f, p]) => `${p}% ${f}`).join(', ');
    item.append(el('strong', '', lot.id), document.createTextNode(' '), traceButton(lot.id, 'lot'));
    item.append(el('p', '', `From ${lot.source_batch_ids.join(' + ')} | ${kg(lot.total_input_weight_kg)} input`));
    if (mix) item.append(el('p', 'muted', `Composition: ${mix}`));
    item.append(el('p', 'muted', 'Simulation only. No real material moved.'));
    return item;
  }));
}

async function refreshRecords() {
  try {
    const response = await fetch('records');
    if (!response.ok) throw new Error('unavailable');
    latestRecords = await response.json();
    renderBatches();
    renderLots();
  } catch {
    batchSummary.textContent = 'Records unavailable right now.';
  }
}

async function refreshHealth() {
  try {
    const health = await (await fetch('health')).json();
    healthBadge.textContent = health.storage === 'ok' ? 'Storage OK' : 'Storage unavailable';
    healthBadge.classList.toggle('bad', health.storage !== 'ok');
  } catch {
    healthBadge.textContent = 'Server not reachable';
    healthBadge.classList.add('bad');
  }
}

async function sendMessage(message) {
  if (!message || send.disabled) return;
  addMessage(message, 'operator');
  send.disabled = true;
  clear.disabled = true;
  approval.hidden = true;
  progress.textContent = 'Processing...';
  try {
    const response = await fetch('chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message }),
    });
    const result = await response.json();
    if (MODE_LABELS[result.interpreter]) modeBadge.textContent = MODE_LABELS[result.interpreter];
    addMessage(result.message, 'assistant', result.status);
    approval.hidden = result.status !== 'pending_approval';
  } catch {
    addMessage('The connection was interrupted. Check the records before trying again.', 'assistant', 'failed');
  } finally {
    progress.textContent = '';
    send.disabled = false;
    clear.disabled = false;
    input.focus();
    await Promise.all([refreshRecords(), refreshHealth()]);
  }
}

form.addEventListener('submit', event => {
  event.preventDefault();
  if (send.disabled) return;
  const message = input.value.trim();
  input.value = '';
  sendMessage(message);
});
document.querySelectorAll('[data-example]').forEach(button => {
  button.addEventListener('click', () => { input.value = button.dataset.example; input.focus(); });
});
document.querySelectorAll('[data-send]').forEach(button => {
  button.addEventListener('click', () => sendMessage(button.dataset.send));
});
filter.addEventListener('change', renderBatches);
clear.addEventListener('click', async () => {
  if (send.disabled) return;
  send.disabled = true;
  clear.disabled = true;
  try {
    const response = await fetch('chat/clear', { method: 'POST' });
    if (!response.ok) throw new Error('clear failed');
    chatGeneration += 1;
    messages.replaceChildren();
    transcript.length = 0;
    input.value = '';
    approval.hidden = true;
  } catch {
    addMessage('The chat could not be cleared. Please try again.', 'assistant', 'failed');
  } finally {
    send.disabled = false;
    clear.disabled = false;
    input.focus();
  }
});
document.querySelector('#download').addEventListener('click', () => {
  const lines = transcript.map(t => `[${t.at}] ${t.role.toUpperCase()}${t.status ? ` (${t.status})` : ''}: ${t.text}`);
  const url = URL.createObjectURL(new Blob([lines.join('\n') + '\n'], { type: 'text/plain' }));
  const link = Object.assign(document.createElement('a'), { href: url, download: 'transcript.txt' });
  link.click();
  URL.revokeObjectURL(url);
});

refreshRecords();
refreshHealth();
