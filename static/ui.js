const find = selector => document.querySelector(selector);
find('#theme').onclick = () => {
  const root = document.documentElement;
  root.dataset.bsTheme = root.dataset.bsTheme === 'dark' ? 'light' : 'dark';
  localStorage.pulseTheme = root.dataset.bsTheme;
};

const lessons = [...document.querySelectorAll('.lesson')];
function update() {
  if (!lessons.length) return;
  let count = 0;
  const sport = find('#sport').value;
  for (const row of lessons) {
    const saved = row.dataset.saved === '1';
    const heart = row.querySelector('.heart');
    if (heart) {
      heart.textContent = saved ? '♥' : '♡';
      heart.setAttribute('aria-pressed', String(saved));
    }
    row.hidden = (sport && row.dataset.sport !== sport) ||
      (find('#free')?.checked && row.dataset.free === '0') ||
      (find('#fav')?.checked && !saved) || false;
    if (!row.hidden) count++;
  }
  find('#count').textContent = 'Занятий: ' + count;
  find('#empty').hidden = count > 0;
  document.querySelectorAll('.date').forEach(a => {
    const url = new URL(a.href);
    if (sport) url.searchParams.set('sport', sport);
    else url.searchParams.delete('sport');
    a.href = url;
  });
}
find('.filters')?.addEventListener('change', update);
find('#reset')?.addEventListener('click', () => {
  find('#sport').value = '';
  document.querySelectorAll('.filters input').forEach(el => el.checked = false);
  update();
});
document.querySelectorAll('.heart').forEach(button => {
  button.onclick = async () => {
    button.disabled = true;
    try {
      const response = await fetch('/favorite/' + button.dataset.key, {
        method: 'POST', body: new URLSearchParams({token: find('meta[name=csrf]').content})
      });
      const data = await response.json();
      lessons.forEach(row => row.dataset.saved = Number(data.saved.includes(row.dataset.sport)));
      update();
    } catch {
      alert('Не удалось сохранить. Обновите страницу и попробуйте снова.');
    } finally { button.disabled = false; }
  };
});
update();
find('.active.date')?.scrollIntoView({block:'nearest', inline:'nearest'});
