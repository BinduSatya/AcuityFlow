const groups = document.querySelector('#profile-groups');
const errorBox = document.querySelector('#profile-error');

function html(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
}
function roleName(role) {
  return String(role || 'Employee').toLowerCase().replace(/\b\w/g, (letter) => letter.toUpperCase());
}
function profileCard(user) {
  const teams = (user.team_names || []).map((name) => `<span class="profile-chip">${html(name)}</span>`).join('');
  const projects = (user.project_memberships || []).map((project) => `<span class="profile-chip project">${html(project.name)} · ${html(project.role)}</span>`).join('');
  const dept = (user.department_names || []).join(', ') || 'No department membership';
  return `<button class="profile-card" type="button" data-user-id="${html(user.id)}">
    <span class="profile-card-top"><strong>${html(user.display_name)}</strong><span class="role-badge">${html(roleName(user.app_role))}</span></span>
    <span class="profile-card-sub">${html(dept)}${user.employee_no ? ` · ${html(user.employee_no)}` : ''}</span>
    <span class="profile-chips">${teams}${projects}</span>
  </button>`;
}
function renderTree(tree) {
  const sections = (tree.departments || []).map((department) => {
    const teams = (department.teams || []).map((team) => `<div class="hierarchy-team"><h3>${html(team.name)}</h3><div class="profile-grid">${(team.users || []).map(profileCard).join('') || '<p class="muted">No current members</p>'}</div></div>`).join('');
    const directUsers = department.users?.length ? `<div class="profile-grid">${department.users.map(profileCard).join('')}</div>` : '';
    return `<section class="hierarchy-department"><h2>${html(department.name)}</h2>${teams}${directUsers}</section>`;
  }).join('');
  const others = tree.other_users?.length ? `<section class="hierarchy-department"><h2>Other users</h2><p class="muted">These users have no current department or team membership in the seed data.</p><div class="profile-grid">${tree.other_users.map(profileCard).join('')}</div></section>` : '';
  groups.innerHTML = sections + others;
  groups.querySelectorAll('[data-user-id]').forEach((button) => button.addEventListener('click', () => chooseProfile(button)));
}
async function chooseProfile(button) {
  errorBox.classList.add('hidden');
  button.disabled = true;
  button.classList.add('is-loading');
  try {
    const response = await fetch('/api/demo/login', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({user_id:button.dataset.userId}),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not select this demo profile.');
    window.location.assign('/workbench');
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.classList.remove('hidden');
    button.disabled = false;
    button.classList.remove('is-loading');
  }
}
fetch('/api/demo/users')
  .then(async (response) => {
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not load demo users.');
    return data;
  })
  .then((tree) => {
    document.querySelector('#profile-note').textContent = tree.role_note;
    renderTree(tree);
  })
  .catch((error) => {
    errorBox.textContent = error.message;
    errorBox.classList.remove('hidden');
    groups.innerHTML = '';
  });
