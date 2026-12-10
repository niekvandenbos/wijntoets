// Site header (on every page): the Menu button on narrow screens, and whether you are logged in.
// Logged out, pages can show an element with data-login-hint (oefenen, examen: progress stays in this browser).

import { currentUser, enabled } from './backend.js';

const header = document.querySelector('.site-header');
const menuButton = header.querySelector('.menu-button');

function setOpen(open) {
  header.classList.toggle('menu-open', open);
  menuButton.setAttribute('aria-expanded', String(open));
}

menuButton.addEventListener('click', () => setOpen(!header.classList.contains('menu-open')));
document.addEventListener('click', (event) => { if (!header.contains(event.target)) setOpen(false); });
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && header.classList.contains('menu-open')) {
    setOpen(false);
    menuButton.focus();
  }
});

if (enabled) {
  currentUser().then((user) => {
    const link = header.querySelector('.account-link');
    link.classList.toggle('logged-in', Boolean(user));
    link.querySelector('.account-label').textContent = user ? 'Account' : 'Inloggen';
    link.title = user ? `Ingelogd als ${user.email}` : 'Niet ingelogd';
    if (!user) document.querySelectorAll('[data-login-hint]').forEach((hint) => { hint.hidden = false; });
  });
}
