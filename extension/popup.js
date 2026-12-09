import {scoreCapture} from './local-score.js';
import {captureVisible} from './capture.js';

const dashboard = 'http://127.0.0.1:8000/';
const capture = document.querySelector('#capture');
const open = document.querySelector('#open');
const status = document.querySelector('#status');
const preview = document.querySelector('#preview');
const local = document.querySelector('#local');
const report = document.querySelector('#report');
let captured = null;

function platform(url) {
  if (url.origin === 'https://web.whatsapp.com') return 'whatsapp';
  if (url.origin === 'https://discord.com' && url.pathname.startsWith('/channels/')) return 'discord';
  if (url.href === dashboard) return 'fixture';
}

capture.addEventListener('click', async () => {
  capture.disabled = true;
  open.disabled = true;
  captured = null;
  local.disabled = true;
  report.replaceChildren();
  preview.replaceChildren();
  preview.hidden = true;
  status.textContent = '';
  try {
    const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
    const source = tab?.url && platform(new URL(tab.url));
    if (!source || tab.id === undefined) {
      status.textContent = 'Open a WhatsApp Web or Discord conversation and try again.';
      return;
    }
    const [{result}] = await chrome.scripting.executeScript({
      target: {tabId: tab.id}, func: captureVisible, args: [source],
    });
    if (result.error || !result.messages.length) {
      status.textContent = result.error || 'No visible text messages found. Open a conversation and try again.';
      return;
    }
    captured = {source, messages: result.messages};
    for (const {speaker, text} of result.messages) {
      const item = document.createElement('li');
      item.textContent = speaker + ': ' + text;
      preview.append(item);
    }
    local.disabled = false;
    preview.hidden = false;
    preview.tabIndex = 0;
    status.textContent = result.messages.length + ' messages ready to review.';
    open.disabled = false;
  } catch {
    status.textContent = 'The browser could not read the active conversation.';
  } finally {
    capture.disabled = false;
  }
});

open.addEventListener('click', async () => {
  if (!captured) return;
  open.disabled = true;
  capture.disabled = true;
  status.textContent = 'Opening the local dashboard…';
  try {
    const tab = await chrome.tabs.create({url: dashboard, active: false});
    const payload = {type: 'review-extension-chat', ...captured};
    for (let attempt = 0; attempt < 25; attempt += 1) {
      let delivered = false;
      try {
        const [{result}] = await chrome.scripting.executeScript({
          target: {tabId: tab.id},
          func: data => {
            if (location.href !== 'http://127.0.0.1:8000/' ||
                document.documentElement.dataset.conversationReviewReady !== 'true') return false;
            window.postMessage(data, location.origin);
            return true;
          },
          args: [payload],
        });
        delivered = result;
      } catch {
        // The tab may still be navigating.
      }
      if (delivered) {
        await chrome.tabs.update(tab.id, {active: true});
        return;
      }
      await new Promise(resolve => setTimeout(resolve, 200));
    }
    await chrome.tabs.remove(tab.id).catch(() => {});
    status.textContent = 'Could not reach the dashboard. Start the local project, then try again.';
  } catch {
    status.textContent = 'The dashboard tab could not be opened.';
  } finally {
    open.disabled = false;
    capture.disabled = false;
  }
});

local.addEventListener('click', async () => {
  if (!captured) return;
  const snapshot = captured;
  try {
    const response = await fetch(chrome.runtime.getURL('participant-model.json'));
    if (!response.ok) throw new Error('Model unavailable');
    const model = await response.json();
    const phrases = await fetch(chrome.runtime.getURL('manglish-phrases.json')).then(result => result.json());
    if (snapshot !== captured) return;
    const {turns, participants} = scoreCapture(snapshot.messages, model, phrases);
    const lines = ['On-device results', 'Participant baseline · advisory threshold ' + model.threshold.toFixed(2)];
    for (const p of participants) {
      lines.push(p.speaker + ' · ' + p.score.toFixed(2) + ' · ' + (p.alert ? 'Review recommended' : 'Below threshold'));
    }
    for (const turn of turns) {
      if (turn.english) lines.push('Turn ' + turn.turn + ' English rendering · ' + turn.english);
    }
    lines.push('Illustrative message rules');
    const alerts = turns.filter(turn => turn.alert);
    for (const turn of alerts) lines.push('Turn ' + turn.turn + ' · ' + turn.labels.join(', '));
    if (!alerts.length) lines.push('No turn crossed the demo threshold.');
    report.replaceChildren(...lines.map(line => {
      const p = document.createElement('p');
      p.textContent = line;
      return p;
    }));
  } catch {
    status.textContent = 'Could not load the bundled model. Reload the unpacked extension.';
  }
});
