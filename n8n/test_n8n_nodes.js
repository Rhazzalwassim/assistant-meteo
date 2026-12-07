// Banc de test du workflow n8n : exécute le code RÉEL des nœuds (lu dans assistant_meteo_n8n.json)
// en simulant l'environnement n8n ($input, $(), $getWorkflowStaticData) et les API (aucun appel réseau).
//     node n8n/test_n8n_nodes.js
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const wf = JSON.parse(fs.readFileSync(path.join(__dirname, 'assistant_meteo_n8n.json'), 'utf8'));
const CODE = Object.fromEntries(wf.nodes.filter(n => n.type === 'n8n-nodes-base.code').map(n => [n.name, n.parameters.jsCode]));

function makeRunner(store) {
  const outputs = {}; // dernière sortie de chaque nœud (comme $('Nœud') dans n8n)
  const run = (name, input) => {
    const fn = new Function('$input', '$', '$getWorkflowStaticData', `return (function(){ ${CODE[name]} })();`);
    const out = fn({ first: () => input[0], all: () => input }, n => ({ first: () => outputs[n][0] }), () => store);
    outputs[name] = out;
    return out;
  };
  const set = (name, items) => { outputs[name] = items; };
  return { run, set };
}

const TODAY = new Date().toLocaleDateString('en-CA', { timeZone: 'Africa/Casablanca' });
const ts = h => Math.floor(Date.parse(`${TODAY}T${String(h).padStart(2, '0')}:00:00Z`) / 1000);
const OWM = { list: [7, 10, 13, 16].map((h, i) => ({ dt: ts(h), main: { temp: 12 + i * 2, temp_min: 11 + i * 2, temp_max: 13 + i * 2, humidity: 70 },
  wind: { speed: 4 }, pop: [0.1, 0.6, 0.3, 0.1][i], rain: i === 1 ? { '3h': 1.5 } : undefined, weather: [{ description: 'légère pluie' }] })) };
const OM = { daily: { time: [TODAY], uv_index_max: [3.8] }, current: {} };
const gem = (advice, extra = {}) => ({ statusCode: 200, body: { candidates: [{ content: { parts: [{ text: JSON.stringify(
  { weather_summary: 'Légère pluie à Rabat, de 11 à 19 °C. ☔ 🌧️', advice, category: 'x', ...extra }) }] } }] } });
const INFOBIP_OK = { statusCode: 200, body: { messageId: 'MSG-1', status: { groupName: 'PENDING' } } };

// Simule un passage complet dans le workflow, en suivant les connexions (boucle de régénération incluse)
function execute(store, geminiResponses, infobip = INFOBIP_OK, owm = OWM) {
  const r = makeRunner(store);
  const cfg = r.run('Configuration et garde-fou', [{ json: {} }]);
  if (!cfg.length) return { stopped: true };
  r.set('OpenWeatherMap (prévisions)', [{ json: owm }]);
  r.set('Open-Meteo (UV et secours)', [{ json: OM }]);
  let item = r.run('Normaliser météo et catégorie', [{ json: {} }]);
  let calls = 0, waits = 0, decision;
  for (;;) {
    const prep = r.run('Préparer la requête Gemini', item);
    const resp = geminiResponses[Math.min(calls++, geminiResponses.length - 1)];
    item = r.run('Valider le JSON et les doublons', [{ json: resp }]);
    decision = item[0].json.decision;
    if (decision === 'retry') { waits++; continue; }   // Envoyer ? non -> Régénérer ? oui -> Attendre 5 s -> boucle
    break;
  }
  if (decision === 'fallback') item = r.run('Fallback (modèles de texte)', item);
  const fin = r.run('Message final', item);
  let report;
  try { report = r.run("Enregistrer le statut d'envoi", [{ json: infobip }])[0].json; } catch (e) { report = { error: e.message }; }
  return { report, calls, waits, final: fin[0].json };
}

let passed = 0;
const test = (name, fn) => { fn(); passed++; console.log(`  ✓ ${name}`); };

console.log('Workflow n8n : tests du code des nœuds');
test('JSON du workflow : 15 nœuds, déclencheur cron 10:07, fuseau Africa/Casablanca', () => {
  assert.strictEqual(wf.nodes.length, 15);
  assert.strictEqual(wf.nodes[0].parameters.rule.interval[0].expression, '7 10 * * *');
  assert.strictEqual(wf.settings.timezone, 'Africa/Casablanca');
  const gemini = wf.nodes.find(n => n.name === 'Gemini generateContent');
  assert.ok(!/temperature|topP|topK/.test(JSON.stringify(gemini)), 'pas de temperature/top_p/top_k');
  for (const n of wf.nodes) for (const c of Object.values(n.credentials || {})) assert.strictEqual(c.id, 'REMPLACER');
});

test('Cas normal : météo agrégée, message IA envoyé, historique « sent »', () => {
  const store = {};
  const res = execute(store, [gem('Glissez un parapluie compact dans votre sac avant de partir ce matin.')]);
  assert.strictEqual(res.report.statut, 'sent');
  assert.strictEqual(res.report.source, 'ai');
  assert.strictEqual(res.final.weather.temp_max, 19);
  assert.strictEqual(res.final.weather.rain_prob, 60);
  assert.strictEqual(res.final.weather.rain_mm, 1.5);
  assert.strictEqual((res.final.text.match(/\p{Extended_Pictographic}/gu) || []).length, 1, '1 emoji max');
  assert.strictEqual(store.history[0].status, 'sent');
  assert.strictEqual(store.history[0].provider_message_id, 'MSG-1');
});

test('Jamais deux envois le même jour : 2e exécution arrêtée', () => {
  const store = {};
  execute(store, [gem('Prenez un thermos de thé chaud au gingembre pour le trajet.')]);
  assert.deepStrictEqual(execute(store, [gem('autre conseil assez long pour être valide')]), { stopped: true });
});

test('Doublon au 1er essai (paraphrase) -> régénération avec le conseil à éviter, 2e essai accepté', () => {
  const old = 'Pensez à prendre une veste légère car le vent souffle fort ce matin.';
  const store = { history: [{ date: '2026-01-01', category: 'vêtements', advice: old, status: 'sent' }] };
  store.history[0].date = new Date(Date.parse(TODAY) - 10 * 86400000).toISOString().slice(0, 10);
  const res = execute(store, [gem('Pensez à prendre une veste légère, le vent souffle fort ce matin !'),
    gem('Glissez une paire de gants fins dans votre poche pour le trajet du soir.')]);
  assert.strictEqual(res.report.source, 'ai');
  assert.strictEqual(res.report.essais, 2);
  assert.strictEqual(res.report.rejets[0].reason, 'doublon');
});

test('JSON invalide -> régénération', () => {
  const res = execute({}, [{ statusCode: 200, body: { candidates: [{ content: { parts: [{ text: '{oups' }] } }] } },
    gem('Optez pour un pull en laine fine, facile à retirer à midi.')]);
  assert.strictEqual(res.report.source, 'ai');
  assert.strictEqual(res.report.rejets[0].reason, 'json_invalide');
});

test('Gemini 429 -> attente puis 1 nouvel essai réussi', () => {
  const res = execute({}, [{ statusCode: 429, body: {} }, gem('Superposez un t-shirt et une chemise ouverte aujourd\'hui.')]);
  assert.strictEqual(res.report.source, 'ai');
  assert.strictEqual(res.waits, 1);
});

test('Gemini 500 -> fallback avec les vraies données météo', () => {
  const res = execute({}, [{ statusCode: 500, body: {} }]);
  assert.strictEqual(res.report.source, 'fallback');
  assert.ok(res.final.text.includes('19') && res.final.text.includes('Rabat'));
});

test('Réponse bloquée (sans candidates) -> fallback', () => {
  const res = execute({}, [{ statusCode: 200, body: { promptFeedback: { blockReason: 'SAFETY' } } }]);
  assert.strictEqual(res.report.source, 'fallback');
});

test('OpenWeatherMap en échec -> secours Open-Meteo', () => {
  const store = {};
  const r = execute(store, [gem('Prenez un thermos de thé chaud au gingembre pour le trajet.')], INFOBIP_OK, { error: { message: '401' } });
  assert.strictEqual(r.final.weather.source, 'open-meteo');
});

test('Infobip REJECTED -> exécution en erreur et historique « failed »', () => {
  const store = {};
  const r = execute(store, [gem('Prenez un thermos de thé chaud au gingembre pour le trajet.')],
    { statusCode: 200, body: { messageId: 'M', status: { groupName: 'REJECTED' } } });
  assert.ok(r.report.error.includes('échoué'));
  assert.strictEqual(store.history[0].status, 'failed');
});

console.log(`\n${passed} tests réussis`);
