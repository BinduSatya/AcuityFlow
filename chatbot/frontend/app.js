function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
}

const agent1Form = document.querySelector('#agent1-chat-form');
const agent1Query = document.querySelector('#agent1-chat-query');
const agent1Submit = document.querySelector('#agent1-chat-submit');
const agent1Error = document.querySelector('#agent1-chat-error');
const agent1List = document.querySelector('#agent1-conversation-list');
const agent1Messages = document.querySelector('#agent1-chat-messages');
const agent1Context = document.querySelector('#agent1-conversation-context');
const agent1Empty = document.querySelector('#agent1-chat-empty');
let agent1ConversationId = null;
let agent1CurrentMessages = [];

function renderUnifiedContext(state = {}) {
  const active = state.active_context || {};
  const labels = [
    ...(active.project_ids || []).map((value) => `Project ${value}`),
    ...(active.employee_ids || []).map((value) => `Employee ${value}`),
    ...(active.sprint_ids || []).map((value) => `Sprint ${value}`),
    ...(active.ticket_ids || []).map((value) => `Ticket ${value}`),
    ...(active.intent ? [`Intent ${active.intent.replaceAll('_',' ')}`] : []),
  ];
  agent1Context.innerHTML = labels.length
    ? `<span class="context-label">ACTIVE CONTEXT</span>${labels.map((label) => `<span class="context-chip">${escapeHtml(label)}</span>`).join('')}`
    : '<span class="context-label">ACTIVE CONTEXT</span><span class="context-muted">No validated entities yet</span>';
  if (state.pending_clarification) agent1Context.innerHTML += `<span class="context-pending">Needs clarification: ${escapeHtml(state.pending_clarification)}</span>`;
}

function renderAgent1Messages(messages) {
  agent1CurrentMessages = messages;
  agent1Messages.innerHTML = messages.map((message) => {
    const selectedAgents = message.agent3_selection?.length
      ? message.agent3_selection
      : message.content.includes('is selected for the analytics part') ? ['Agent 3 — Analytics Agent'] : [];
    const selection = selectedAgents.map((item) => item.startsWith('Agent 3')
      ? `<button class="agent-tag agent3-select" data-agent3-open type="button">${escapeHtml(item)} ↗</button>`
      : `<span class="agent-tag">${escapeHtml(item)}</span>`).join('');
    const type = message.response_type ? `<span class="chat-type">${escapeHtml(message.response_type.replaceAll('_',' '))}</span>` : '';
    return `<article class="chat-message ${message.role === 'user' ? 'user' : 'assistant'}">
      <span class="chat-role">${message.role === 'user' ? 'You' : 'AcuityFlow · Agent 1'}</span>
      <p>${escapeHtml(message.content)}</p>${selection ? `<div class="agent-list">${selection}</div>` : ''}${type}
    </article>`;
  }).join('');
  agent1Messages.querySelectorAll('[data-agent3-open]').forEach((button) => button.addEventListener('click', () => {
    document.querySelector('.tab[data-tab="agent3-pane"]').click();
  }));
  agent1Empty.classList.toggle('hidden', messages.length > 0);
  agent1Messages.scrollTop = agent1Messages.scrollHeight;
}

function renderAgent1List(conversations) {
  if (!conversations.length) {
    agent1List.innerHTML = '<p class="muted">No Agent 1 chats yet.</p>';
    return;
  }
  agent1List.innerHTML = conversations.map((item) => `<button class="conversation-item ${item.conversation_id === agent1ConversationId ? 'active' : ''}" type="button" data-agent1-conversation-id="${escapeHtml(item.conversation_id)}">Conversation<small>${escapeHtml(new Date(item.updated_at).toLocaleString())}</small></button>`).join('');
  agent1List.querySelectorAll('[data-agent1-conversation-id]').forEach((button) => button.addEventListener('click', () => openAgent1Conversation(button.dataset.agent1ConversationId)));
}

async function refreshAgent1List() {
  const response = await fetch('/api/agent1/conversations');
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Could not load Agent 1 chats.');
  renderAgent1List(data.conversations || []);
  return data.conversations || [];
}

async function openAgent1Conversation(conversationId) {
  agent1ConversationId = conversationId;
  renderAgent1List(await refreshAgent1List());
  agent1Messages.innerHTML = '<p class="muted">Loading conversation…</p>';
  const response = await fetch(`/api/agent1/conversations/${encodeURIComponent(conversationId)}/messages`);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Could not load this Agent 1 chat.');
  renderAgent1Messages(data.messages || []);
  renderUnifiedContext(data.conversation_state || {});
}

async function startAgent1Conversation() {
  const response = await fetch('/api/agent1/conversations', {method:'POST'});
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Could not start an Agent 1 chat.');
  agent1ConversationId = data.conversation_id;
  renderAgent1Messages([]);
  renderUnifiedContext({});
  renderAgent1List(await refreshAgent1List());
  agent1Query.focus();
}

document.querySelectorAll('.agent1-chip').forEach((chip) => chip.addEventListener('click', () => {
  agent1Query.value = chip.dataset.prompt;
  agent1Query.focus();
}));

document.querySelector('#agent1-new-conversation').addEventListener('click', async () => {
  try { await startAgent1Conversation(); }
  catch (error) { agent1Error.textContent = error.message; agent1Error.classList.remove('hidden'); }
});

async function initializeAgent1Chat() {
  try {
    const conversations = await refreshAgent1List();
    if (conversations.length) await openAgent1Conversation(conversations[0].conversation_id);
    else await startAgent1Conversation();
  } catch (error) {
    agent1Error.textContent = error.message;
    agent1Error.classList.remove('hidden');
    agent1List.innerHTML = '<p class="muted">Agent 1 chat history is unavailable.</p>';
  }
}

agent1Form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const query = agent1Query.value.trim();
  if (!query || !agent1ConversationId) return;
  agent1Submit.disabled = true;
  agent1Submit.querySelector('span:first-child').textContent = 'Working…';
  agent1Error.classList.add('hidden');
  try {
    const requestId = globalThis.crypto?.randomUUID?.() || `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    const response = await fetch(`/api/agent1/conversations/${encodeURIComponent(agent1ConversationId)}/messages`, {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({request_id:requestId, query, intent:'auto'}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'AcuityFlow could not answer.');
    agent1CurrentMessages.push({role:'user', content:query});
    agent1CurrentMessages.push({role:'assistant', content:data.response, response_type:data.response_type, agent3_selection:data.agent3_selection || []});
    renderAgent1Messages(agent1CurrentMessages);
    agent1Query.value = '';
    const stateResponse = await fetch(`/api/agent1/conversations/${encodeURIComponent(agent1ConversationId)}/messages`);
    if (stateResponse.ok) renderUnifiedContext((await stateResponse.json()).conversation_state || {});
    renderAgent1List(await refreshAgent1List());
  } catch (error) {
    agent1Error.textContent = error.message;
    agent1Error.classList.remove('hidden');
    try {
      const reload = await fetch(`/api/agent1/conversations/${encodeURIComponent(agent1ConversationId)}/messages`);
      if (reload.ok) {
        const data = await reload.json();
        renderAgent1Messages(data.messages || []);
        renderUnifiedContext(data.conversation_state || {});
      }
    } catch (_) { /* Keep the original request error visible. */ }
  } finally {
    agent1Submit.disabled = false;
    agent1Submit.querySelector('span:first-child').textContent = 'Send';
  }
});

initializeAgent1Chat();

const agent3Discover = document.querySelector('#agent3-discover');
document.querySelector('#agent3-chat-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = document.querySelector('#agent3-chat-submit');
  const answer = document.querySelector('#agent3-chat-answer');
  button.disabled = true;
  answer.classList.remove('hidden');
  answer.textContent = 'Checking authorized PostgreSQL data…';
  try {
    const response = await fetch('/api/agent3/chat', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({query:document.querySelector('#agent3-chat-query').value, request_id:crypto.randomUUID()})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Analytics request failed.');
    answer.textContent = data.response;
    if (data.evidence?.length) answer.textContent += '\n\nVerified queries: ' + data.evidence.map(item => item.id).join(', ');
  } catch (error) { answer.textContent = error.message; }
  finally { button.disabled = false; }
});
const agent3Status = document.querySelector('#agent3-schema-status');
const agent3Error = document.querySelector('#agent3-schema-error');
const agent3Result = document.querySelector('#agent3-schema-result');
const agent3Tables = document.querySelector('#agent3-schema-tables');
let agent3IsAdmin = false;

async function loadAgent3SchemaStatus() {
  try {
    const [statusResponse, sessionResponse] = await Promise.all([
      fetch('/api/agent3/schema/status'),
      fetch('/api/session'),
    ]);
    const status = await statusResponse.json();
    const session = sessionResponse.ok ? await sessionResponse.json() : {};
    agent3IsAdmin = session.user?.app_role === 'ADMIN';
    if (!statusResponse.ok) throw new Error(status.detail || 'Could not read schema discovery status.');
    const ready = status.database_configured && status.schema_allowlist_configured;
    const roleText = agent3IsAdmin ? 'Admin profile detected.' : 'Discovery is limited to an admin profile.';
    const schemasText = status.approved_schemas?.length ? status.approved_schemas.map(escapeHtml).join(', ') : 'No schemas approved yet';
    agent3Status.innerHTML = `<div class="label">${ready ? 'CONFIGURATION READY' : 'SETUP REQUIRED'}</div><p>${escapeHtml(status.message)}</p><p class="muted">${roleText} Approved schemas: ${schemasText}.</p>`;
    agent3Discover.disabled = !ready || !agent3IsAdmin;
  } catch (error) {
    agent3Status.innerHTML = `<p>${escapeHtml(error.message)}</p>`;
    agent3Discover.disabled = true;
  }
}

function renderAgent3Schema(data) {
  document.querySelector('#agent3-schema-title').textContent = data.source === 'phase2_seed'
    ? `${data.table_count} seed tables found` : `${data.table_count} tables/views found`;
  document.querySelector('#agent3-readonly-badge').textContent = data.transaction_read_only ? 'READ ONLY' : 'READ-ONLY CHECK FAILED';
  document.querySelector('#agent3-schema-meta').innerHTML = [
    ['Database', data.database], ['Database role', data.database_role],
    ['Approved schemas', (data.approved_schemas || []).join(', ') || 'None'],
    ['Missing schemas', (data.missing_schemas || []).join(', ') || 'None'],
  ].map(([label, value]) => `<div class="meta-card"><div class="label">${escapeHtml(label)}</div><div class="value">${escapeHtml(value || 'Not reported')}</div></div>`).join('');
  agent3Tables.innerHTML = (data.tables || []).map((table) => `<article class="schema-table">
    <div class="schema-table-heading"><div><span class="schema-name">${escapeHtml(table.schema)}.${escapeHtml(table.table)}</span><span class="schema-type">${escapeHtml(table.table_type)}</span></div><p>${escapeHtml(table.comment || 'No table comment')}</p></div>
    <div class="schema-column-list">${(table.columns || []).map((column) => `<div class="schema-column"><code>${escapeHtml(column.name)}</code><span>${escapeHtml(column.data_type)}${column.database_type && column.database_type !== column.data_type ? ` (${escapeHtml(column.database_type)})` : ''}</span><small>${column.nullable ? 'nullable' : 'required'}${column.default ? ` · default ${escapeHtml(column.default)}` : ''}${column.comment ? ` · ${escapeHtml(column.comment)}` : ''}</small></div>`).join('')}</div>
    ${(table.constraints || []).length ? `<details class="schema-constraints"><summary>Constraints (${table.constraints.length})</summary><ul>${table.constraints.map((constraint) => `<li><b>${escapeHtml(constraint.type)}</b> ${escapeHtml(constraint.name)} — <code>${escapeHtml(constraint.definition)}</code></li>`).join('')}</ul></details>` : ''}
  </article>`).join('') || '<p class="muted">No tables or views were found in the approved schemas.</p>';
  agent3Result.classList.remove('hidden');
}

agent3Discover.addEventListener('click', async () => {
  agent3Discover.disabled = true;
  agent3Discover.querySelector('span:first-child').textContent = 'Discovering…';
  agent3Error.classList.add('hidden');
  try {
    const response = await fetch('/api/agent3/schema/discover', {method:'POST'});
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Schema discovery failed.');
    renderAgent3Schema(data);
  } catch (error) {
    agent3Error.textContent = error.message;
    agent3Error.classList.remove('hidden');
  } finally {
    agent3Discover.querySelector('span:first-child').textContent = 'Discover schema';
    await loadAgent3SchemaStatus();
  }
});

loadAgent3SchemaStatus();

fetch('/api/config').then(r => r.json()).then(config => {
  document.querySelector('#model-info').textContent = `${config.model_id} · ${config.region} · profile ${config.profile}`;
}).catch(() => document.querySelector('#model-info').textContent = 'Model configuration unavailable');

document.querySelectorAll('.tab').forEach((tab) => tab.addEventListener('click', () => {
  document.querySelectorAll('.tab').forEach((item) => item.classList.toggle('active', item === tab));
  document.querySelectorAll('.tab-pane').forEach((pane) => pane.classList.toggle('hidden', pane.id !== tab.dataset.tab));
}));

let latestKnowledge = null;
const knowledgeProject = document.querySelector('#knowledge-project');
const knowledgeQuery = document.querySelector('#knowledge-query');
const knowledgeForm = document.querySelector('#knowledge-form');
const knowledgeSubmit = document.querySelector('#knowledge-submit');
const knowledgeResult = document.querySelector('#knowledge-result');
const knowledgeError = document.querySelector('#knowledge-error');

document.querySelectorAll('.knowledge-chip').forEach((chip) => chip.addEventListener('click', () => {
  knowledgeQuery.value = chip.dataset.query;
  knowledgeQuery.focus();
}));

fetch('/api/session').then(r => { if (!r.ok) throw new Error('No selected demo profile'); return r.json(); }).then(({user}) => {
  const role = String(user.app_role || 'EMPLOYEE').toLowerCase().replace(/\b\w/g, letter => letter.toUpperCase());
  document.querySelector('#active-user-name').textContent = `${user.display_name} · ${role}`;
  document.querySelector('#active-user-meta').textContent = [...(user.department_names || []), ...(user.team_names || [])].join(' / ');
}).catch(() => window.location.assign('/'));

document.querySelector('#sign-out').addEventListener('click', async () => {
  await fetch('/api/demo/logout', {method:'POST'});
  window.location.assign('/');
});

fetch('/api/knowledge/context').then(r => r.json()).then(context => {
  knowledgeProject.innerHTML = context.projects.map(project => `<option value="${escapeHtml(project.id)}">${escapeHtml(project.name)}</option>`).join('');
  if (!context.projects.length) {
    knowledgeProject.innerHTML = '<option value="">No mapped Agent 2 project</option>';
    knowledgeProject.disabled = true;
    knowledgeSubmit.disabled = true;
  }
  const mode = context.retrieval_mode === 'bedrock_knowledge_base' ? 'Amazon Bedrock Knowledge Base' : 'Local fixture retrieval';
  document.querySelector('#knowledge-mode').textContent = `${mode} · ${context.model_id} · ${context.region}`;
  document.querySelector('#knowledge-access-note').textContent = context.notice;
}).catch(() => document.querySelector('#knowledge-mode').textContent = 'Could not load demo scope.');

knowledgeForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const query = knowledgeQuery.value.trim();
  if (!query) return;
  knowledgeSubmit.disabled = true;
  knowledgeSubmit.querySelector('span:first-child').textContent = 'Searching…';
  knowledgeError.classList.add('hidden');
  knowledgeResult.classList.add('hidden');
  try {
    const response = await fetch('/api/knowledge/answer', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({query, project_id:knowledgeProject.value}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Agent 2 could not answer the question.');
    latestKnowledge = data;
    renderKnowledge(data);
    knowledgeResult.classList.remove('hidden');
    knowledgeResult.scrollIntoView({behavior:'smooth',block:'start'});
  } catch (error) {
    knowledgeError.textContent = error.message;
    knowledgeError.classList.remove('hidden');
  } finally {
    knowledgeSubmit.disabled = false;
    knowledgeSubmit.querySelector('span:first-child').textContent = 'Ask Agent 2';
  }
});

function renderKnowledge(data) {
  const findings = (data.findings || []).map((finding) => `<div class="finding"><p>${escapeHtml(finding.claim)}</p><div class="source-ids">${(finding.source_ids || []).map(id => `<span class="entity-chip">${escapeHtml(id)}</span>`).join('')}</div></div>`).join('');
  const sources = (data.sources || []).map((source) => `<div class="source-row"><span class="source-type">${escapeHtml(source.document_type || 'source')}</span><strong>${escapeHtml(source.external_key || source.document_id)}</strong><code>${escapeHtml(source.document_id)}</code>${source.source_url ? `<span class="source-url">${escapeHtml(source.source_url)}</span>` : ''}</div>`).join('') || '<p class="muted">No supporting documents were retrieved.</p>';
  const missing = (data.missing_information || []).length ? `<div class="summary-card"><div class="label">NOT RECORDED / MISSING</div><ul class="questions">${data.missing_information.map(item => `<li>${escapeHtml(item)}</li>`).join('')}</ul></div>` : '';
  document.querySelector('#knowledge-content').innerHTML = `<div class="summary-card answer-card"><div class="label">AGENT ANSWER · ${escapeHtml(data.retrieval_mode.replaceAll('_',' '))}</div><p style="margin-top:9px">${escapeHtml(data.answer)}</p></div>${findings ? `<div class="summary-card"><div class="label">GROUNDED FINDINGS</div>${findings}</div>` : ''}<div class="summary-card"><div class="label">RETRIEVED SOURCES</div><div class="source-list">${sources}</div></div>${missing}`;
  document.querySelector('#knowledge-json').textContent = JSON.stringify(data, null, 2);
}

document.querySelector('#knowledge-copy').addEventListener('click', async () => {
  if (!latestKnowledge) return;
  await navigator.clipboard.writeText(JSON.stringify(latestKnowledge, null, 2));
  const button = document.querySelector('#knowledge-copy');
  button.textContent = 'Copied';
  setTimeout(() => button.textContent = 'Copy JSON', 1200);
});

const conversationForm = document.querySelector('#conversation-form');
const conversationQuery = document.querySelector('#conversation-query');
const conversationSubmit = document.querySelector('#conversation-submit');
const conversationError = document.querySelector('#conversation-error');
const conversationList = document.querySelector('#conversation-list');
const chatMessages = document.querySelector('#chat-messages');
const chatEmpty = document.querySelector('#chat-empty');
const conversationContext = document.querySelector('#conversation-context');
let activeConversationId = null;
let currentMessages = [];

document.querySelectorAll('.conversation-chip').forEach((chip) => chip.addEventListener('click', () => {
  conversationQuery.value = chip.dataset.prompt;
  conversationQuery.focus();
}));

function renderChatMessages(messages) {
  currentMessages = messages;
  chatMessages.innerHTML = messages.map((message) => `<article class="chat-message ${message.role === 'user' ? 'user' : 'assistant'}">
    <span class="chat-role">${message.role === 'user' ? 'You' : 'Agent 4'}</span>
    <p>${escapeHtml(message.content)}</p>
    ${message.response_type ? `<span class="chat-type">${escapeHtml(message.response_type === 'reroute_required' ? 'specialist data needed · no handoff yet' : message.response_type.replaceAll('_',' '))}</span>` : ''}
  </article>`).join('');
  chatEmpty.classList.toggle('hidden', messages.length > 0);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function renderConversationState(state = {}) {
  const active = state.active_context || {};
  const labels = [
    ...(active.project_ids || []).map((value) => `Project ${value}`),
    ...(active.employee_ids || []).map((value) => `Employee ${value}`),
    ...(active.sprint_ids || []).map((value) => `Sprint ${value}`),
    ...(active.ticket_ids || []).map((value) => `Ticket ${value}`),
    ...(active.intent ? [`Intent ${active.intent.replaceAll('_',' ')}`] : []),
  ];
  conversationContext.innerHTML = labels.length
    ? `<span class="context-label">ACTIVE CONTEXT</span>${labels.map((label) => `<span class="context-chip">${escapeHtml(label)}</span>`).join('')}`
    : '<span class="context-label">ACTIVE CONTEXT</span><span class="context-muted">No validated entities yet</span>';
  if (state.pending_clarification) {
    conversationContext.innerHTML += `<span class="context-pending">Needs clarification: ${escapeHtml(state.pending_clarification)}</span>`;
  }
}

function renderConversationList(conversations) {
  if (!conversations.length) {
    conversationList.innerHTML = '<p class="muted">No conversations yet.</p>';
    return;
  }
  conversationList.innerHTML = conversations.map((conversation) => {
    const date = new Date(conversation.updated_at).toLocaleString();
    return `<button class="conversation-item ${conversation.conversation_id === activeConversationId ? 'active' : ''}" type="button" data-conversation-id="${escapeHtml(conversation.conversation_id)}">
      Conversation <small>${escapeHtml(date)}</small>
    </button>`;
  }).join('');
  conversationList.querySelectorAll('[data-conversation-id]').forEach((button) => button.addEventListener('click', () => openConversation(button.dataset.conversationId)));
}

async function refreshConversationList() {
  const response = await fetch('/api/conversations');
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Could not load your conversations.');
  renderConversationList(data.conversations || []);
  return data.conversations || [];
}

async function openConversation(conversationId) {
  activeConversationId = conversationId;
  renderConversationList(await refreshConversationList());
  chatEmpty.classList.add('hidden');
  chatMessages.innerHTML = '<p class="muted">Loading conversation history…</p>';
  try {
    const response = await fetch(`/api/conversations/${encodeURIComponent(conversationId)}/messages`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not load this conversation.');
    renderChatMessages(data.messages || []);
    renderConversationState(data.conversation_state || {});
  } catch (error) {
    chatMessages.innerHTML = '';
    conversationError.textContent = error.message;
    conversationError.classList.remove('hidden');
  }
}

async function startConversation() {
  conversationError.classList.add('hidden');
  const response = await fetch('/api/conversations', {method:'POST'});
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'Could not start a conversation.');
  activeConversationId = data.conversation_id;
  renderChatMessages([]);
  renderConversationState({});
  renderConversationList(await refreshConversationList());
  conversationQuery.focus();
}

document.querySelector('#new-conversation').addEventListener('click', async () => {
  try { await startConversation(); }
  catch (error) { conversationError.textContent = error.message; conversationError.classList.remove('hidden'); }
});

async function initializeConversationMemory() {
  try {
    const conversations = await refreshConversationList();
    if (conversations.length) await openConversation(conversations[0].conversation_id);
    else await startConversation();
  } catch (error) {
    conversationError.textContent = error.message;
    conversationError.classList.remove('hidden');
    conversationList.innerHTML = '<p class="muted">Conversation memory is unavailable.</p>';
  }
}

conversationForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const query = conversationQuery.value.trim();
  if (!query) return;
  if (!activeConversationId) return;
  conversationSubmit.disabled = true;
  conversationSubmit.querySelector('span:first-child').textContent = 'Thinking…';
  conversationError.classList.add('hidden');
  try {
    const requestId = globalThis.crypto?.randomUUID?.() || `req-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    const response = await fetch(`/api/conversations/${encodeURIComponent(activeConversationId)}/messages`, {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({request_id:requestId, query, intent:'auto'}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Agent 4 could not respond.');
    currentMessages.push({role:'user',content:query});
    currentMessages.push({role:'assistant',content:data.response,response_type:data.response_type});
    renderChatMessages(currentMessages);
    const stateReload = await fetch(`/api/conversations/${encodeURIComponent(activeConversationId)}/messages`);
    if (stateReload.ok) renderConversationState((await stateReload.json()).conversation_state || {});
    conversationQuery.value = '';
    renderConversationList(await refreshConversationList());
  } catch (error) {
    conversationError.textContent = error.message;
    conversationError.classList.remove('hidden');
    try {
      const reload = await fetch(`/api/conversations/${encodeURIComponent(activeConversationId)}/messages`);
      if (reload.ok) renderChatMessages((await reload.json()).messages || []);
    } catch (_) { /* Keep the original request error visible. */ }
  } finally {
    conversationSubmit.disabled = false;
    conversationSubmit.querySelector('span:first-child').textContent = 'Send';
  }
});

initializeConversationMemory();
