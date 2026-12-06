document.querySelector('#analyze').addEventListener('click', async () => {
  const status = document.querySelector('#status');
  try {
    const [tab] = await chrome.tabs.query({active:true, currentWindow:true});
    const url = new URL(tab.url);
    if (url.protocol !== 'http:' || !['localhost', '127.0.0.1'].includes(url.hostname) ||
        url.port !== '8000' || url.pathname !== '/') {
      status.textContent = 'Open the local Conversation Review dashboard and sign in.';
      return;
    }
    const [{result}] = await chrome.scripting.executeScript({
      target:{tabId:tab.id},
      func:() => {
        const fixture = document.getElementById('review-fixture');
        if (!fixture) return false;
        window.postMessage({type:'review-fixture', text:fixture.textContent}, location.origin);
        return true;
      }
    });
    status.textContent = result ? 'Fixture loaded. Select Analyze upload in the dashboard.' : 'Sign in to load the fixture.';
  } catch {
    status.textContent = 'The active page is unavailable.';
  }
});
