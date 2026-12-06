import {useEffect, useState} from 'react';
import type {FormEvent} from 'react';
import {createRoot} from 'react-dom/client';
import './style.css';

type Turn = {turn:number; speaker:string; score:number; alert:boolean; stage:string; indicators:string[]};
type Summary = {id:string; mode:string; model_version:string; threshold:number; message_count:number; overall_score:number; first_alert:number|null; analyzed_at:string};
type Result = Summary & {timeline:Turn[]};
type Token = {token:string; contribution:number};
type Session = {username:string; checkpoint_loaded:boolean};

async function api<T>(path:string, options?:RequestInit):Promise<T> {
  const response = await fetch('/api/' + path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Request failed (' + response.status + ').');
  }
  return response.status === 204 ? undefined as T : response.json();
}

function App() {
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
  const refresh = async () => setHistory(await api<Summary[]>('analyses'));

  useEffect(() => {
    api<Session>('session').then(async next => {setSession(next); await refresh();})
      .catch(() => {}).finally(() => setReady(true));
    const receive = (event:MessageEvent) => {
      if (event.source === window && event.origin === location.origin &&
          event.data?.type === 'review-fixture' && typeof event.data.text === 'string' && event.data.text.length <= 4096) {
        setFile(new File([event.data.text], 'browser-fixture.txt', {type:'text/plain'}));
      }
    };
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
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
  return <div className="shell">
    <header><div className="brand"><span aria-hidden="true">CR</span><div>Conversation Review<small>Moderator workspace</small></div></div>
      {session && <div className="account"><span>{session.username}</span><button disabled={busy} className="secondary" onClick={() => void run(async () => {
        await api('logout', {method:'POST', body:''});
        setSession(null); setResult(null); setSource(null); setHistory([]); setFile(null); setTokens([]);
      })}>Sign out</button></div>}
    </header>
    <main>
    {error && <p role="alert" className="error">{error}</p>}
    {!ready ? <p role="status">Loading workspace…</p> : !session ?
      <section className="panel login"><h1>Reviewer sign-in</h1>
        <form onSubmit={login}><label>Username<input name="username" autoComplete="username" required /></label>
          <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
          <button disabled={busy}>Sign in</button></form>
      </section> :
      <><div className="intro"><h1>Review conversations</h1><p>Upload an authorized chat or try the synthetic example. Alerts are advisory and require human review.</p></div>
      <div className="grid">
        <section className="panel">
          <h2>New analysis</h2>
          <form onSubmit={event => {event.preventDefault(); if (file) void run(() => upload(file, mode));}}>
            <label>Analysis mode<select value={mode} onChange={e => setMode(e.target.value)}><option value="demo">Synthetic demo</option>
              <option value="model" disabled={!session.checkpoint_loaded}>Trained model {session.checkpoint_loaded ? '' : '(unavailable)'}</option></select></label>
            <label>Chat file<input type="file" accept=".txt,.csv,.json" onChange={e => setFile(e.target.files?.[0] ?? null)} /></label>
            <p className="muted">{file ? file.name : 'TXT, CSV, JSON · up to 512 KiB'}</p>
            <div className="actions"><button disabled={busy || !file}>Analyze upload</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => void run(async () => {
              const res = await fetch('/api/demo/fixture');
              if (!res.ok) throw new Error('Example is unavailable.');
              await upload(new File([await res.blob()], 'example.txt'), 'demo');
            })}>Try example</button></div>
          </form>
        </section>
        <section className="panel history"><h2>Analysis history</h2>
          {history.length === 0 && <p className="muted">Your saved runs will appear here.</p>}
          <ul>{history.map(item => <li key={item.id}>
            <button className="row-button" disabled={busy} onClick={() => void run(async () => show(await api<Result>('analyses/' + item.id)))}>
              <strong>{item.mode} · {item.message_count} turns</strong><small>{new Date(item.analyzed_at).toLocaleString()}</small></button>
            <button className="secondary" disabled={busy} aria-label={'Delete ' + item.mode + ' run from ' + item.analyzed_at} onClick={() => {
              if (window.confirm('Delete this saved analysis?')) void run(async () => {
                await api('analyses/' + item.id, {method:'DELETE'});
                if (result?.id === item.id) {setResult(null);setSource(null);setTokens([]);}
                await refresh();
              });
            }}>Delete</button>
          </li>)}</ul>
        </section>
      </div>
      {busy && <p role="status">Working…</p>}
      {result && selectedTurn && <section className="panel result"><div className="result-head"><div><h2>{result.first_alert === null ? 'No advisory alert' : 'Review recommended'}</h2>
        <p className="muted">{result.mode} · {result.model_version} · {new Date(result.analyzed_at).toLocaleString()}</p></div><div className="score">{result.overall_score.toFixed(2)}<small>Peak score</small></div></div>
        {result.mode === 'synthetic demo' && <p className="notice">Demo scores are computed from illustrative rules.</p>}
        <p>{result.message_count} turns · Alert threshold {result.threshold.toFixed(2)}{result.first_alert !== null && ' · First flagged turn ' + result.first_alert}</p>
        <h3>Turn timeline</h3><div className="timeline" aria-label="Turn timeline">{result.timeline.map(turn => <button key={turn.turn}
          disabled={busy} className={turn.alert ? 'flag' : 'secondary'} aria-pressed={turn.turn === current}
          onClick={() => {setCurrent(turn.turn);setTokens([]);}}>{turn.turn}<small>{turn.score.toFixed(2)}</small></button>)}</div>
        <div className="details"><h3>Turn {selectedTurn.turn} · {selectedTurn.speaker}</h3><p>{selectedTurn.stage}</p>
        <h4>Rule-based indicators</h4>{selectedTurn.indicators.length ? <ul>{selectedTurn.indicators.map(label => <li key={label}>{label}</li>)}</ul> : <p className="muted">No indicators matched.</p>}
        {result.mode === 'trained model' && <><h4>SHAP token attribution</h4>{source ?
          <button disabled={busy} className="secondary" onClick={() => void run(async () => {
            const form = new FormData();form.append('file', source);
            setTokens((await api<{tokens:Token[]}>('model/explanations/' + current, {method:'POST', body:form})).tokens);
          })}>Explain this turn</button> : <p className="muted">Run a new analysis of the authorized upload to request attribution.</p>}
          {tokens.length > 0 && <ul>{tokens.map((item, index) => <li key={index}>{item.token} ({item.contribution.toFixed(4)})</li>)}</ul>}</>}
        </div>
      </section>}
      <section className="panel integration"><h2>Browser extension fixture</h2><p id="review-fixture" hidden>{'Alex: The club meeting starts at four.\nSam: Let’s move to a private chat and keep this a secret.'}</p><p className="muted">On localhost, use the extension to load the synthetic conversation into the upload form.</p></section>
      </>}
    </main>
  </div>;
}
createRoot(document.getElementById('root')!).render(<App />);
