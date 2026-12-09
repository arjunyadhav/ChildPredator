import {readFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {test} from 'node:test';

const script = await readFile(new URL('./capture.js', import.meta.url));
const {captureVisible} = await import('data:text/javascript;base64,' + script.toString('base64'));
const rect = {top: 10, bottom: 30, left: 10, right: 100, width: 90, height: 20};

function node(properties = {}, bounds = rect) {
  return {getBoundingClientRect: () => bounds, ...properties};
}

function page(origin, pathname, rows, bodies = {}) {
  globalThis.location = {origin, pathname};
  globalThis.innerHeight = 800;
  globalThis.innerWidth = 1200;
  globalThis.getComputedStyle = () => ({visibility: 'visible', overflowY: 'visible'});
  globalThis.document = {
    querySelectorAll: () => rows,
    getElementById: id => bodies[id],
  };
}

test('WhatsApp captures visible conversation text with aliases', () => {
  function row(name, text, bounds) {
    const entry = node({
      getAttribute: () => '[19:20, 08/12/2026] ' + name + ': ',
      querySelectorAll: () => [node({innerText: text, closest: () => entry}, bounds)],
    });
    return entry;
  }
  page('https://web.whatsapp.com', '/', [
    row('Alex', 'Can you share the agenda?'),
    row('Sam', 'Yes.'),
    row('Sam', 'Outside the viewport', {...rect, top: 900, bottom: 920}),
  ]);
  assert.deepEqual(captureVisible('whatsapp').messages, [
    {speaker: 'Speaker 1', text: 'Can you share the agenda?'},
    {speaker: 'Speaker 2', text: 'Yes.'},
  ]);
});

test('Discord keeps grouped messages together and ignores off-screen text', () => {
  const list = node();
  const body = text => node({innerText: text, parentElement: list});
  const row = (id, username) => node({
    id: 'chat-messages-100-' + id,
    parentElement: list,
    querySelector: selector => selector.startsWith('[id') && username ? {textContent: username} : null,
  });
  page('https://discord.com', '/channels/10/100', [row(1, 'Sam'), row(2), row(3, 'Alex')], {
    'message-content-1': body('Could you post the schedule?'),
    'message-content-2': body('Thanks.'),
    'message-content-3': node({innerText: 'Outside the viewport'}, { ...rect, top: 900, bottom: 920 }),
  });
  assert.deepEqual(captureVisible('discord').messages, [
    {speaker: 'Speaker 1', text: 'Could you post the schedule?'},
    {speaker: 'Speaker 1', text: 'Thanks.'},
  ]);
});

test('Discord asks the reviewer to close a second visible conversation', () => {
  page('https://discord.com', '/channels/10/100', [node({parentElement: node()}), node({parentElement: node()})]);
  assert.match(captureVisible('discord').error, /only one conversation/);
});
