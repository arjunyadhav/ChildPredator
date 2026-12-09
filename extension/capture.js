/* Chrome serializes this function into the active tab, so its helpers are local. */
export function captureVisible(source) {
  const maxText = 2000;
  const maxTurns = 150;
  const maxBytes = 512 * 1024;
  const messages = [];
  const aliases = new Map();
  const visible = element => {
    const rect = element.getBoundingClientRect();
    const style = getComputedStyle(element);
    let top = 0;
    let bottom = globalThis.innerHeight;

    for (let parent = element.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
      if (['auto', 'scroll', 'hidden', 'clip'].includes(getComputedStyle(parent).overflowY)) {
        const bounds = parent.getBoundingClientRect();
        top = Math.max(top, bounds.top);
        bottom = Math.min(bottom, bounds.bottom);
      }
    }

    return style.visibility === 'visible' && rect.width > 0 && rect.height > 0 &&
      rect.bottom > top && rect.top < bottom && rect.right > 0 && rect.left < globalThis.innerWidth;
  };

  function append(body, author, timestamp) {
    if (!body || !visible(body)) return;
    const text = body.innerText?.trim();
    if (!text) return;
    if (!aliases.has(author)) aliases.set(author, 'Speaker ' + (aliases.size + 1));
    messages.push({speaker: aliases.get(author), text: text.slice(0, maxText), ...(timestamp && {timestamp})});
  }

  if (source === 'whatsapp' && location.origin === 'https://web.whatsapp.com') {
    for (const row of document.querySelectorAll('#main [data-pre-plain-text]')) {
      const body = [...row.querySelectorAll('.selectable-text')].find(
        node => node.closest('[data-pre-plain-text]') === row
      );
      const context = row.getAttribute('data-pre-plain-text');
      const author = context?.match(/^\s*\[[^\]]+\]\s*(.+):\s*$/)?.[1] ?? (row.closest('.message-out') ? 'You' : 'Unknown');
      append(body, author);
    }
  } else if (source === 'discord' && location.origin === 'https://discord.com' &&
      location.pathname.startsWith('/channels/')) {
    const rows = [...document.querySelectorAll('li[id^="chat-messages-"]')];
    const lists = new Set(rows.filter(visible).map(row => row.parentElement));
    if (lists.size > 1) return {error: 'Close the side thread so only one conversation is visible.'};
    const [list] = lists;
    let author = 'Unknown';
    for (const row of rows) {
      if (row.parentElement !== list) continue;
      const id = row.id.split('-').at(-1);
      const username = row.querySelector('[id^="message-username-"]');
      if (username) author = username.textContent.trim() || 'Unknown';
      const time = row.querySelector('time[datetime]')?.dateTime;
      const timestamp = time && !Number.isNaN(Date.parse(time)) ? new Date(time).toISOString() : undefined;
      append(document.getElementById('message-content-' + id), author, timestamp);
    }
  } else if (source === 'fixture' && location.origin === 'http://127.0.0.1:8000') {
    const fixture = document.getElementById('review-fixture');
    for (const line of fixture?.textContent?.trim().split('\n') ?? []) {
      const separator = line.indexOf(':');
      if (separator > 0) messages.push({speaker: line.slice(0, separator), text: line.slice(separator + 1).trim()});
    }
  }

  const recent = messages.slice(-maxTurns);
  const encoder = new TextEncoder();
  while (encoder.encode(JSON.stringify(recent)).length > maxBytes) recent.shift();
  return {messages: recent};
}
