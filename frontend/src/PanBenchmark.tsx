import benchmark from './pan12-results.json';

const percent = new Intl.NumberFormat(undefined, {style:'percent', maximumFractionDigits:2});

export function PanBenchmark() {
  const {test, trainingParticipants} = benchmark;
  const metrics = [
    ['Precision', percent.format(test.precision)],
    ['Recall', percent.format(test.recall)],
    ['F1', percent.format(test.f1)],
    ['Labeled positives caught', test.true_alerts + ' of ' + test.positives],
    ['Labeled positives missed', test.missed_positives],
    ['False alerts', test.false_alerts],
  ];

  return <section className="panel benchmark">
    <h2>PAN12 benchmark</h2>
    <p>Participant-level evaluation on a stratified 70/30 split.</p>
    <p className="muted">{trainingParticipants.toLocaleString()} training participants · {test.participants.toLocaleString()} test participants</p>
    <dl>{metrics.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    <p>The trained baseline scores a participant across their messages. Message Review displays the results of the selected chat analysis mode.</p>
  </section>;
}
