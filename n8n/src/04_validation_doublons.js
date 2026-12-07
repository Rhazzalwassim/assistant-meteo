// Nœud « Valider le JSON et contrôler les doublons ». Décide : send | retry | fallback.
const s = $('Préparer la requête Gemini').first().json;
const res = $input.first().json; // réponse complète du nœud HTTP : { statusCode, body }
const store = $getWorkflowStaticData('global');

// ---- Similarité (identique à similarity.py) : 0.5 x cosinus(trigrammes) + 0.5 x Jaccard(mots) ----
const STOP = new Set(('a au aux avec ce ces cet cette dans de des du elle en et eux il ils je la le les leur leurs lui ma mais me meme ' +
  'mes moi mon ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos ' +
  'votre vous c d j l m n s t y ete etre avoir fait faire est sont as ai avez ont sera plus moins tres bien ' +
  'aujourd hui aujourdhui ca cela si tout tous toute toutes comme donc alors aussi peu deja encore chaque quand ' +
  'the and of to in is it for on with your you').split(/\s+/));
const normalize = txt => txt.toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '')
  .replace(/[^a-z0-9]+/g, ' ').split(' ').filter(w => w.length > 1 && !STOP.has(w)).join(' ');
const tri = txt => { const p = `  ${txt}  `, m = new Map(); for (let i = 0; i < p.length - 2; i++) { const g = p.slice(i, i + 3); m.set(g, (m.get(g) || 0) + 1); } return m; };
const cosine = (a, b) => { const ta = tri(a), tb = tri(b); let dot = 0; for (const [k, v] of ta) if (tb.has(k)) dot += v * tb.get(k);
  const n = m => Math.sqrt([...m.values()].reduce((x, v) => x + v * v, 0)); return dot / (n(ta) * n(tb) || 1); };
const jaccard = (a, b) => { const A = new Set(a.split(' ')), B = new Set(b.split(' ')); const inter = [...A].filter(x => B.has(x)).length;
  return inter / (new Set([...A, ...B]).size || 1); };
const similarity = (a, b) => { const na = normalize(a), nb = normalize(b); if (!na || !nb) return 0; if (na === nb) return 1;
  return Math.round((0.5 * cosine(na, nb) + 0.5 * jaccard(na, nb)) * 10000) / 10000; };

const next = (decision, extra = {}) => [{ json: { ...s, ...extra, decision } }];
const retryOrFallback = (why, extra = {}) =>
  s.attempt < s.cfg.maxAttempts
    ? next('retry', { ...extra, attempt: s.attempt + 1, rejected: [...s.rejected, { attempt: s.attempt, reason: why }] })
    : next('fallback', { ...extra, fallbackReason: `${s.cfg.maxAttempts} essais sans résultat valide`, rejected: [...s.rejected, { attempt: s.attempt, reason: why }] });

// ---- Erreurs HTTP Gemini ----
const code = res.statusCode;
if (code === 429 && !s.retried429) return next('retry', { retried429: true });            // attendre puis 1 nouvel essai
if (code !== 200) return next('fallback', { fallbackReason: `Gemini HTTP ${code}` });     // 429 répété, 5xx, 400/403/404

// ---- Réponse bloquée ou vide ----
const body = typeof res.body === 'string' ? JSON.parse(res.body) : res.body;
const cand = (body && body.candidates) || [];
const text = cand.length && cand[0].content && cand[0].content.parts ? cand[0].content.parts.map(p => p.text || '').join('') : '';
if (!text.trim()) return next('fallback', { fallbackReason: 'réponse bloquée ou vide (filtres de sécurité)' });

// ---- Validation du JSON ----
let out;
try { out = JSON.parse(text); } catch (e) { return retryOrFallback('json_invalide'); }
for (const k of ['weather_summary', 'advice', 'category']) {
  if (typeof out[k] !== 'string' || !out[k].trim()) return retryOrFallback(`champ manquant : ${k}`);
}
const summary = out.weather_summary.trim(), advice = out.advice.trim();
// 1 emoji maximum dans le message
let n = 0;
const message = `${summary}\n${advice}`.replace(/\p{Extended_Pictographic}️?/gu, m => (++n <= 1 ? m : '')).replace(/[ \t]{2,}/g, ' ').trim();
if (advice.length < 15 || message.split('\n').filter(l => l.trim()).length > 5 || message.length > 700) return retryOrFallback('format');

// ---- Anti-doublons sur 365 jours ----
const t = Date.parse(s.today + 'T00:00:00Z');
const start = new Date(t - 365 * 86400000).toISOString().slice(0, 10);
const previous = (store.history || []).filter(h => h.date >= start && h.date < s.today).map(h => h.advice);
let best = 0, closest = null;
for (const p of previous) { const sc = similarity(advice, p); if (sc > best) { best = sc; closest = p; } }
if (best > s.cfg.similarityThreshold) return retryOrFallback('doublon', { tooClose: closest, lastScore: best });

return next('send', { text: message, advice, source: 'ai', similarityMax: best });
