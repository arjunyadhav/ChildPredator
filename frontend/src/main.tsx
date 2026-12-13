import {useEffect, useState} from 'react';
import type {FormEvent} from 'react';
import {createRoot} from 'react-dom/client';
import {PanBenchmark} from './PanBenchmark';
import './style.css';

type FindingReview = {status:string; note:string};
type Turn = {english?:string; message?:string; turn:number; speaker:string; score:number; alert:boolean; stage:string; indicators:string[]; tone?:string[]; related_turns?:number[]; review?:FindingReview};
type Summary = {flags?:Turn[]; id:string; mode:string; model_version:string; threshold:number; message_count:number; overall_score:number; first_alert:number|null; analyzed_at:string};
type Result = Summary & {timeline:Turn[]};
type Token = {token:string; contribution:number};
type Session = {username:string; checkpoint_loaded:boolean; architecture?:string|null};
const familyRelay = location.protocol === 'https:' ? location.origin : 'https://childpredator-demo-xp8q.onrender.com';

async function api<T>(path:string, options?:RequestInit):Promise<T> {
  const response = await fetch('/api/' + path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Request failed (' + response.status + ').');
  }
  return response.status === 204 ? undefined as T : response.json();
}

const modules = [
  {id:'dashboard', label:'Dashboard'},
  {id:'upload', label:'Upload Chat'},
  {id:'review', label:'Analyze Chat'},
  {id:'history', label:'Analysis History'},
  {id:'incidents', label:'Incidents'},
  {id:'child', label:'Child device'},
] as const;
type Module = typeof modules[number]['id'];

function App() {
  const [dark, setDark] = useState(() => {
    try { return localStorage.getItem('review-theme') !== 'light'; }
    catch { return true; }
  });
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    try { localStorage.setItem('review-theme', dark ? 'dark' : 'light'); }
    catch { /* The theme still works when browser storage is unavailable. */ }
  }, [dark]);
  const [activeModule, setActiveModule] = useState<Module>('dashboard');
  const [hoveredModule, setHoveredModule] = useState<number|null>(null);
  const [session, setSession] = useState<Session|null>(null);
  const [ready, setReady] = useState(false);
  const [history, setHistory] = useState<Summary[]>([]);
  const [result, setResult] = useState<Result|null>(null);
  const [current, setCurrent] = useState(1);
  const [file, setFile] = useState<File|null>(null);
  const [source, setSource] = useState<File|null>(null);
  const [mode, setMode] = useState('demo');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [tokens, setTokens] = useState<Token[]>([]);
  const refresh = async () => setHistory(await api<Summary[]>('analyses?include_flags=true'));

  useEffect(() => {
    api<Session>('session').then(async next => {setSession(next); await refresh();})
      .catch(() => {}).finally(() => setReady(true));
    const receive = (event:MessageEvent) => {
      const data = event.data;
      if (event.source !== window || event.origin !== location.origin ||
          data?.type !== 'review-extension-chat' || !['whatsapp', 'discord', 'fixture'].includes(data.source) ||
          !Array.isArray(data.messages) || data.messages.length < 1 || data.messages.length > 150) return;

      const file = new File([JSON.stringify(data.messages)], data.source + '-capture.json', {type:'application/json'});
      if (file.size > 512 * 1024) return;
      setFile(file);
      setActiveModule('upload');
    };
    window.addEventListener('message', receive);
    document.documentElement.dataset.conversationReviewReady = 'true';
    return () => {
      window.removeEventListener('message', receive);
      delete document.documentElement.dataset.conversationReviewReady;
    };
  }, []);

  async function run(action:()=>Promise<void>) {
    setBusy(true);
    setError('');
    try {await action();}
    catch (failure) {setError(failure instanceof Error ? failure.message : 'Unexpected request error.');}
    finally {setBusy(false);}
  }

  function login(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    void run(async () => {
      await api('login', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(Object.fromEntries(fields))});
      setSession(await api<Session>('session'));
      await refresh();
    });
  }

  function show(next:Result, uploaded:File|null = null) {
    setResult(next);
    setActiveModule('review');
    setCurrent(next.first_alert ?? 1);
    setSource(uploaded);
    setTokens([]);
  }

  async function upload(selected:File, target:string) {
    const form = new FormData();
    form.append('file', selected);
    show(await api<Result>(target + '/analyses', {method:'POST', body:form}), selected);
    await refresh();
  }

  const selectedTurn = result?.timeline[current - 1];
  const incidents = history.filter(item => item.first_alert !== null);

  const moduleTitle = modules.find(module => module.id === activeModule)?.label;

  function renderDashboard() {
    return (<>
        <section className="panel overview">
          <div><strong>{history.length}</strong><span>Saved analyses</span></div>
          <div><strong>{incidents.length}</strong><span>With advisory alerts</span></div>
          <button disabled={busy} onClick={() => setActiveModule('upload')}>Upload chat</button>
        </section>
        <PanBenchmark />
      </>);
  }

  function renderUpload() {
    return (<>
<section className="panel">
          <h2>Upload a conversation</h2><p className="muted">Flagged messages, nearby turns and linked evidence are saved for incident review.</p>
          <p>{session?.architecture === 'hybrid' ? 'DistilBERT + BiLSTM is loaded.' : session?.checkpoint_loaded ? 'A trained checkpoint is loaded. Hybrid links are unavailable.' : 'No trained checkpoint is loaded. Synthetic demo uses phrase rules.'}</p>
          <form onSubmit={event => {event.preventDefault(); if (file) void run(() => upload(file, mode));}}>
            <label>Analysis mode<select value={mode} onChange={e => setMode(e.target.value)}><option value="demo">Synthetic demo</option>
              <option value="model" disabled={!session?.checkpoint_loaded}>Trained model {session?.checkpoint_loaded ? '' : '(unavailable)'}</option></select></label>
            <label className="dropzone" onDragOver={event => event.preventDefault()} onDrop={event => {
              event.preventDefault();
              if (!busy) setFile(event.dataTransfer.files[0] ?? null);
            }}>
              <strong>{file ? file.name : 'Drop a chat file here or browse'}</strong>
              <span className="muted">TXT, CSV, JSON · up to 512 KiB</span>
              <input type="file" aria-label="Chat file" accept=".txt,.csv,.json" disabled={busy}
                onChange={event => {setFile(event.target.files?.[0] ?? null); event.target.value = '';}} />
            </label>
            <div className="actions"><button disabled={busy || !file}>Analyze upload</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => void run(async () => {
              const res = await fetch('/api/demo/fixture');
              if (!res.ok) throw new Error('Example is unavailable.');
              await upload(new File([await res.blob()], 'example.txt'), 'demo');
            })}>Try example</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => void run(async () => {
              const res = await fetch('/api/demo/spaced-fixture');
              if (!res.ok) throw new Error('Spaced example is unavailable.');
              await upload(new File([await res.blob()], 'spaced-example.txt'), mode);
            })}>Try distant-message example</button></div>
          </form>
        </section>
<section className="panel integration"><h2>Browser extension</h2><p id="review-fixture" hidden>{'Alex: The club meeting starts at four.\nSam: Let’s move to a private chat and keep this a secret.'}</p><p className="muted">From WhatsApp Web or Discord, preview visible messages in the extension, then open them here for analysis.</p></section>
</>);
  }

  function renderAnalysis() {
    return (<>
{!result && <section className="panel">
        <h2>Message review</h2><p>Run an analysis or open a saved result to review its messages.</p>
        <div className="actions"><button onClick={() => setActiveModule('upload')}>New analysis</button>
        <button className="secondary" onClick={() => setActiveModule('history')}>Open history</button></div>
      </section>}
      {result && selectedTurn && <section className="panel result"><div className="result-head"><div><h2>{result.first_alert === null ? 'No advisory alert' : 'Review recommended'}</h2>
        <p className="muted">{result.mode} · {result.model_version} · {new Date(result.analyzed_at).toLocaleString()}</p></div><div className="score">{result.overall_score.toFixed(2)}<small>Peak score</small></div></div>
        {result.mode === 'synthetic demo' && <p className="notice">Demo scores are computed from illustrative rules.</p>}
        <p>{result.message_count} turns · Alert threshold {result.threshold.toFixed(2)}{result.first_alert !== null && ' · First flagged turn ' + result.first_alert}</p>
        <h3>Turn timeline</h3><div className="timeline" aria-label="Turn timeline">{result.timeline.map(turn => <button key={turn.turn}
          disabled={busy} className={turn.alert ? 'flag' : 'secondary'} aria-pressed={turn.turn === current}
          onClick={() => {setCurrent(turn.turn);setTokens([]);}}>{turn.turn}<small>{turn.score.toFixed(2)}</small></button>)}</div>
        <div className="details"><h3>Turn {selectedTurn.turn} · {selectedTurn.speaker}</h3><p>{selectedTurn.stage}</p>
        {selectedTurn.message && !selectedTurn.english && <p style={{whiteSpace:'pre-wrap', overflowWrap:'anywhere'}}>{selectedTurn.message}</p>}
        {selectedTurn.english && <><p><strong>Original</strong> · {selectedTurn.message}</p><p><strong>English rendering</strong> · {selectedTurn.english}</p></>}
        <h4>Rule-based indicators</h4>{selectedTurn.indicators.length ? <ul>{selectedTurn.indicators.map(label => <li key={label}>{label}</li>)}</ul> : <p className="muted">No indicators matched.</p>}
        <h4>Text tone cues</h4>
        <p>{selectedTurn.tone?.join(', ') || 'No tone cues available.'}</p>
        {!!selectedTurn.related_turns?.length && <><h4>Earlier turns that raised the model score</h4>
          <p>Removing any one of these turns lowered this turn’s score by at least one percentage point.</p>
          <div className="timeline">{selectedTurn.related_turns.map(turn =>
            <button type="button" key={turn} onClick={() => {setCurrent(turn); setTokens([]);}}>Turn {turn}</button>)}</div></>}
        {selectedTurn.alert && <>
          <h4>Nearby messages</h4>
          <ul>{result.timeline.slice(Math.max(0, current - 3), current + 2).filter(turn => turn.turn !== current).map(turn =>
            <li key={turn.turn}><strong>Turn {turn.turn} · {turn.speaker}</strong> {turn.message ?? 'Text unavailable'}</li>)}</ul>
          <form key={result.id + ':' + current} onSubmit={event => {
            event.preventDefault();
            const fields = new FormData(event.currentTarget);
            void run(async () => {
              const review = await api<FindingReview>('analyses/' + result.id + '/findings/' + current, {
                method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(Object.fromEntries(fields))
              });
              setResult({...result, timeline:result.timeline.map(turn => turn.turn === current ? {...turn, review} : turn)});
              await refresh();
            });
          }}>
            <label>Review status<select name="status" defaultValue={selectedTurn.review?.status ?? 'Needs review'}>
              <option>Needs review</option><option>Reviewed</option><option>False alarm</option>
            </select></label>
            <label>Private note<textarea name="note" maxLength={1000} defaultValue={selectedTurn.review?.note ?? ''}/></label>
            <button disabled={busy}>Save review</button>
          </form>
        </>}
        {result.mode === 'trained model' && <><h4>SHAP token attribution</h4>{source ?
          <button disabled={busy} className="secondary" onClick={() => void run(async () => {
            const form = new FormData();form.append('file', source);
            setTokens((await api<{tokens:Token[]}>('model/explanations/' + current, {method:'POST', body:form})).tokens);
          })}>Explain this turn</button> : <p className="muted">Run a new analysis of the authorized upload to request attribution.</p>}
          {tokens.length > 0 && <ul>{tokens.map((item, index) => <li key={index}>{item.token} ({item.contribution.toFixed(4)})</li>)}</ul>}</>}
        </div>
      </section>}
</>);
  }

  function renderHistory() {
    return (<section className="panel history">
          {history.length === 0 && <p className="muted">Your saved analyses will appear here.</p>}
          <ul>{history.map(item => <li key={item.id}>
            <button className="row-button" disabled={busy} onClick={() => void run(async () => show(await api<Result>('analyses/' + item.id)))}>
              <strong>{item.mode} · {item.message_count} turns</strong>
              <small>{new Date(item.analyzed_at).toLocaleString()}{item.first_alert !== null && ' · First flagged turn ' + item.first_alert}</small></button>
            <button className="secondary" disabled={busy} aria-label={'Delete ' + item.mode + ' run from ' + item.analyzed_at} onClick={() => {
              if (window.confirm('Delete this saved analysis?')) void run(async () => {
                await api('analyses/' + item.id, {method:'DELETE'});
                if (result?.id === item.id) {setResult(null);setSource(null);setTokens([]);}
                await refresh();
              });
            }}>Delete</button>
          </li>)}</ul>
        </section>);
  }

  function renderIncidents() {
    return (<section className="panel incidents">
      {incidents.length === 0 && <p>No flagged messages in your recent saved analyses.</p>}
      {incidents.map(item => <article key={item.id}>
        <h2>{item.mode} · {new Date(item.analyzed_at).toLocaleString()}</h2>
        {item.flags?.map(turn => <div className="details" key={turn.turn}>
          <h3>Turn {turn.turn} · {turn.speaker}</h3>
          <p><strong>{turn.review?.status ?? 'Needs review'}</strong></p>
          {turn.review?.note && <p>{turn.review.note}</p>}
          <p style={{whiteSpace:'pre-wrap', overflowWrap:'anywhere'}}>{turn.message ?? 'Message text was not retained for this older analysis.'}</p>
          {turn.english && <p><strong>English rendering</strong> · {turn.english}</p>}
          <p>Score {turn.score.toFixed(2)} · Threshold {item.threshold.toFixed(2)}</p>
          {turn.indicators.length > 0 && <p>Rule-based indicators: {turn.indicators.join(', ')}</p>}
          <button className="secondary" disabled={busy} onClick={() => void run(async () => {
            show(await api<Result>('analyses/' + item.id));
            setCurrent(turn.turn);
          })}>Review this turn</button>
        </div>)}
      </article>)}
    </section>);
  }

  function renderChild() {
    return <section className="panel"><h2>Set up your phone</h2>
      <p>With your parent, <a href="https://github.com/arjunyadhav/ChildPredator/raw/refs/heads/main/android/ConversationReviewFamily-debug.apk">download the Android test app</a> and open its Child device section.</p>
      <ol>
        <li>Enter <code>{familyRelay}</code> and the pairing code from your parent’s phone.</li>
        <li>Choose whether to share a short flagged message and the sender or chat title. By default your parent sees the app, time and warning categories.</li>
        <li>Tap <strong>Save pairing and start monitoring</strong> and grant notification access to check incoming WhatsApp and Discord previews.</li>
        <li>Tap <strong>Send a sample advisory alert</strong>. Ask your parent to refresh alerts on their phone.</li>
      </ol>
      <p>You can keep chatting and can stop sharing at any time using <strong>Stop monitoring and clear child pairing</strong>.</p>
    </section>;
  }
  const views = {dashboard: renderDashboard, upload: renderUpload, review: renderAnalysis, history: renderHistory, incidents: renderIncidents, child: renderChild};

  return <div className={session ? 'shell workspace' : 'shell entry'}>
    {session && <aside className="sidebar">
      <div className="brand"><span aria-hidden="true">CR</span><div>Conversation Review<small>Moderator workspace</small></div></div>
      <nav className="modules" aria-label="Project modules" onPointerLeave={() => setHoveredModule(null)}>
        {modules.map((module, index) => <div key={module.id} className="module-slot"
          onPointerEnter={event => { if (event.pointerType !== 'touch') setHoveredModule(index); }}>
          <button type="button" disabled={busy}
          style={{transform: hoveredModule === null ? undefined : 'scale(' + (index === hoveredModule ? 1.10 : 1 - .06 * Math.abs(index - hoveredModule)) + ')'}}
          className={activeModule === module.id ? undefined : 'secondary'}
          aria-current={activeModule === module.id ? 'page' : undefined}
          onClick={() => setActiveModule(module.id)}>{module.label}</button></div>)}
      </nav>
      <button disabled={busy} className="logout" onClick={() => void run(async () => {
        await api('logout', {method:'POST', body:''});
        setSession(null); setResult(null); setSource(null); setHistory([]); setFile(null); setTokens([]); setActiveModule('dashboard'); setMode('demo');
      })}>Sign out</button>
    </aside>}
    <header className="workspace-header"><strong>AI Grooming Detection</strong>
      <button type="button" className="secondary theme-icon" aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'} title={dark ? 'Switch to light mode' : 'Switch to dark mode'} onClick={() => setDark(!dark)}>{dark ? '☀︎' : '☾'}</button>
      {session && <div className="account"><span>{session.username}</span></div>}
    </header>
    <main>
    {error && <p role="alert" className="error">{error}</p>}
    {!session && activeModule === 'child' ? <>{renderChild()}<button onClick={() => setActiveModule('dashboard')}>Back to reviewer sign-in</button></> : !ready ? <p role="status">Loading workspace…</p> : !session ?
      <><section className="project-summary"><h1>Conversation Review</h1>
        <p>Review chats for signs of possible grooming, such as pressure to keep a conversation secret. Flagged messages give a reviewer or parent a reason to look more closely.</p>
      </section><div className="entry-sections"><section><h2>Reviewer sign-in</h2>
        <p>Upload a conversation and examine flagged messages in context.</p>
        <form onSubmit={login}><label>Username<input name="username" autoComplete="username" required /></label>
          <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
          <button disabled={busy}>Sign in</button></form>
      </section><div className="family-sections"><section><h2>Parent</h2>
        <p>Open the Android app, enter <code>{familyRelay}</code> and select <strong>Create pairing</strong> to connect your child’s phone and receive alerts.</p>
        <a href="https://github.com/arjunyadhav/ChildPredator/raw/refs/heads/main/android/ConversationReviewFamily-debug.apk">Download the Android test app</a>
      </section><section><h2>Child</h2>
        <p>Pair your phone with your parent and choose whether flagged alerts include a message preview.</p>
        <button className="secondary" onClick={() => setActiveModule('child')}>Child device setup</button>
      </section></div></div></> :
      <><div className="intro"><h1>{moduleTitle}</h1></div>

      {busy && <p role="status">Working…</p>}
      {views[activeModule]()}
      </>}
    </main>
  </div>;
}
createRoot(document.getElementById('root')!).render(<App />);
