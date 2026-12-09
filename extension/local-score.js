const indicators = [
  ['Secrecy language', /\b(?:keep (?:this|it) a secret|don['’]t tell anyone)\b/i],
  ['Private channel request', /\b(?:move to a private chat|switch to private messages)\b/i],
  ['Boundary pressure', /\b(?:you owe me|prove you trust me)\b/i],
];

export function scoreCapture(messages, model, phrases = {}) {
  const lookup = new Map(Object.entries(phrases).flatMap(([english, variants]) =>
    variants.map(variant => [variant, english])));
  const alternatives = [...lookup.keys()].sort((a, b) => b.length - a.length)
    .map(variant => variant.split(' ').join('\\s+'));
  const pattern = alternatives.length ? new RegExp('\\b(?:' + alternatives.join('|') + ')\\b', 'gi') : null;
  const speakers = new Map();
  const turns = messages.map(({speaker, text: original}, index) => {
    const text = pattern ? original.replace(pattern, match => lookup.get(match.toLowerCase().split(/\s+/).join(' '))) : original;
    const matches = indicators.map(([, pattern]) => pattern.test(text));
    const counts = speakers.get(speaker) ?? Array(8).fill(0);
    counts[0]++;
    counts[1] = 1;
    counts[2] += [...text].length;
    counts[3] += Number(text.includes('?'));
    counts[4] += Number(/https?:\/\//i.test(text));
    matches.forEach((matched, i) => { counts[i + 5] += Number(matched); });
    speakers.set(speaker, counts);
    const labels = indicators.filter((_, i) => matches[i]).map(([label]) => label);
    return {turn: index + 1, english: text === original ? null : text, labels, alert: labels.length >= 2};
  });

  const participants = [...speakers].map(([speaker, counts]) => {
    const n = counts[0];
    const bins = [Math.floor(Math.log2(n)), 0, Math.min(9, Math.floor(counts[2] / n / 20)),
      ...counts.slice(3).map(value => value * 10 >= n ? Math.min(9, Math.floor(10 * value / n)) : Number(value > 0))];
    const score = bins.reduce((sum, bin, i) => sum + (model.tables[i][bin] ?? model.unseen[i]), model.log_odds);
    return {speaker, score, alert: score >= model.threshold};
  });
  return {turns, participants};
}
