(function () {
  const form = document.getElementById('authForm');
  if (!form) return;
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const mode = form.dataset.mode;
    const payload = Object.fromEntries(new FormData(form));
    const alert = document.getElementById('authAlert');
    alert.hidden = true;
    try {
      const response = await fetch('/api/auth/' + (mode === 'login' ? 'login' : 'register'), {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || 'Request failed.');
      location.href = '/';
    } catch (error) {
      alert.hidden = false;
      alert.textContent = error.message || String(error);
    }
  });
})();
