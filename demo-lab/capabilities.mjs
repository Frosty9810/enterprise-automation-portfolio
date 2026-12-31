const select = selector => document.querySelector(selector);
const count = select('[role=status]');
const query = select('#query'), group = select('#group'), state = select('#state');

function card(row, project) {
  const item = select('template').content.cloneNode(true);
  item.querySelector('.project-meta').textContent = [row.group,...row.roles].join(' · ');
  item.querySelector('h3').textContent = row.title;
  item.querySelector('.summary').textContent = row.technology + ' · ' + row.scope + ' Next: ' + row.next;
  const badge = item.querySelector('.status');
  badge.textContent = row.state;
  badge.dataset.status = { Design:'partial-local', Simulator:'partial-local', Uncovered:'blueprint-only' }[row.state] || 'local-demo';
  function link(where, href, label) {
    const a = document.createElement('a');
    a.href = href;
    a.textContent = label;
    item.querySelector(where).append(a);
  }
  if (project) link('p.project-scope', project.href, project.id + ' · ' + project.title);
  if (row.artifact) link('nav', '/evidence/' + row.artifact, 'Source ↗');
  if (row.check) link('nav', '/evidence/' + row.check, 'Check ↗');
  return item;
}

try {
  const response = await fetch('/api/capabilities');
  if (!response.ok) throw Error();
  const {rows, projects} = await response.json();
  const catalog = new Map(projects.map(p => [p.id, p]));
  function render() {
    const matches = rows.filter(r => (!group.value || group.value === r.group)
      && (!state.value || state.value === r.state)
      && [...r.roles,r.technology,r.title,r.scope,r.next,r.project,catalog.get(r.project)?.title].join(' ').toLowerCase().includes(query.value.trim().toLowerCase()));
    select('.project-grid').replaceChildren(...matches.map(r => card(r, catalog.get(r.project))));
    count.textContent = matches.length + ' of ' + rows.length + ' themes · ' + catalog.size + ' catalog entries';
  }
  select('.filters').addEventListener('input', render);
  select('#clear').onclick = () => {
    query.value = group.value = state.value = '';
    render();
    query.focus();
  };
  render();
} catch {
  count.textContent = 'Evidence unavailable. Reload the local lab.';
}
