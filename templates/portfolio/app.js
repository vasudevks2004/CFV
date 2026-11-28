// No network calls or external dependencies. Theme preference is session-local.
const themeToggle = document.getElementById('theme-toggle');
if (themeToggle instanceof HTMLButtonElement) {
  themeToggle.addEventListener('click', () => {
    const light = document.documentElement.classList.toggle('light');
    themeToggle.setAttribute('aria-pressed', String(light));
    themeToggle.textContent = light ? 'Dark theme' : 'Light theme';
  });
}
