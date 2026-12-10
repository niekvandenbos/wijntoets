// Account page: log in with a magic link, log out, delete the account.

import { captchaKey, currentUser, deleteAccount, enabled, sendLoginLink, signOut } from './backend.js';
import { forget, synced } from './progress.js';

const login = document.getElementById('login');
const account = document.getElementById('account');
const accountStatus = document.getElementById('account-status');

async function init() {
  if (!enabled) {
    document.getElementById('unavailable').hidden = false;
    return;
  }
  const user = await currentUser();  // also finishes a login from the link in the URL
  login.hidden = Boolean(user);
  account.hidden = !user;
  if (!user) return showCaptcha();
  document.getElementById('email').textContent = user.email;
  if (location.search || location.hash) history.replaceState(null, '', location.pathname);  // drop the login code
  await synced;
}

let captchaToken;
let captchaWidget;

/** Cloudflare Turnstile against login links requested for other people's addresses (when configured). */
function showCaptcha() {
  if (!captchaKey) return;
  const button = login.querySelector('button');
  button.disabled = true;  // until the check below has passed
  const script = document.createElement('script');
  script.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
  script.onload = () => {
    captchaWidget = window.turnstile.render('#captcha', {
      sitekey: captchaKey, language: 'nl',
      callback: (token) => { captchaToken = token; button.disabled = false; },
      'expired-callback': () => { captchaToken = undefined; button.disabled = true; },
    });
  };
  document.head.append(script);
}

login.addEventListener('submit', async (event) => {
  event.preventDefault();
  const status = document.getElementById('login-status');
  const button = login.querySelector('button');
  button.disabled = true;
  status.textContent = 'Versturen…';
  try {
    await sendLoginLink(login.elements.email.value.trim(), captchaToken);
    status.textContent = 'Kijk in je mail: we hebben je een inloglink gestuurd. Open de link in deze browser.';
  } catch (error) {
    status.textContent = `Dat lukte niet (${error.message}). Probeer het later nog eens.`;
    button.disabled = false;
  } finally {
    // a token works once: the button waits for the next check
    if (captchaWidget !== undefined) {
      window.turnstile.reset(captchaWidget);
      captchaToken = undefined;
      button.disabled = true;
    }
  }
});

document.getElementById('logout').addEventListener('click', async () => {
  await signOut();
  forget();
  location.reload();
});

document.getElementById('delete').addEventListener('click', async () => {
  if (!confirm('Je account en je voortgang verwijderen? Dit kan niet ongedaan worden gemaakt.')) return;
  try {
    await deleteAccount();
    forget();
    accountStatus.textContent = 'Je account is verwijderd.';
    account.querySelector('.actions').hidden = true;
  } catch (error) {
    accountStatus.textContent = `Verwijderen lukte niet (${error.message}).`;
  }
});

init();
