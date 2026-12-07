// Nœud « Normaliser la météo et choisir la catégorie ». 100 % déterministe, aucune IA.
const { cfg, today } = $('Configuration et garde-fou').first().json;
const owm = $('OpenWeatherMap (prévisions)').first().json;
const om = $('Open-Meteo (UV et secours)').first().json;

const WMO = { 0: 'ciel dégagé', 1: 'principalement dégagé', 2: 'partiellement nuageux', 3: 'couvert', 45: 'brouillard',
  48: 'brouillard givrant', 51: 'bruine légère', 53: 'bruine modérée', 55: 'bruine dense', 61: 'pluie faible',
  63: 'pluie modérée', 65: 'pluie forte', 71: 'neige faible', 73: 'neige modérée', 75: 'neige forte', 80: 'averses faibles',
  81: 'averses modérées', 82: 'averses violentes', 95: 'orage', 96: 'orage avec grêle faible', 99: 'orage avec grêle forte' };
const r1 = x => Math.round(x * 10) / 10;
const localDate = ts => new Date(ts * 1000).toLocaleDateString('en-CA', { timeZone: cfg.timezone });

let weather;
const daily = (om && om.daily) || {};
const uv = daily.uv_index_max && daily.uv_index_max[0] != null ? r1(daily.uv_index_max[0]) : null;

if (owm && Array.isArray(owm.list) && owm.list.length) {
  // Source principale : OpenWeatherMap, agrégation des créneaux de 3 h du jour local
  let slots = owm.list.filter(s => localDate(s.dt) === today);
  if (!slots.length) slots = owm.list.slice(0, 8);
  const temps = slots.map(s => s.main.temp);
  const mins = slots.map(s => s.main.temp_min ?? s.main.temp);
  const maxs = slots.map(s => s.main.temp_max ?? s.main.temp);
  weather = {
    date: today, city: cfg.city, source: 'openweathermap',
    temp_current: r1(temps[0]),
    temp_min: r1(Math.min(...mins, ...temps)),
    temp_max: r1(Math.max(...maxs, ...temps)),
    humidity: Math.round(slots.reduce((a, s) => a + (s.main.humidity || 0), 0) / slots.length),
    wind_kmh: r1(Math.max(...slots.map(s => (s.wind?.speed || 0) * 3.6))),
    rain_mm: r1(slots.reduce((a, s) => a + ((s.rain && s.rain['3h']) || 0), 0)),
    rain_prob: Math.round(Math.max(...slots.map(s => s.pop || 0)) * 100),
    uv_max: uv,
    description: (slots[0].weather && slots[0].weather[0] && slots[0].weather[0].description) || 'conditions inconnues',
  };
} else if (daily.time) {
  // Secours : Open-Meteo
  const cur = om.current || {};
  const d = k => (daily[k] && daily[k][0] != null ? daily[k][0] : null);
  const code = d('weather_code') ?? cur.weather_code;
  weather = {
    date: today, city: cfg.city, source: 'open-meteo',
    temp_current: r1(cur.temperature_2m ?? d('temperature_2m_max') ?? 0),
    temp_min: r1(d('temperature_2m_min') ?? 0), temp_max: r1(d('temperature_2m_max') ?? 0),
    humidity: Math.round(cur.relative_humidity_2m ?? 0),
    wind_kmh: r1(d('wind_speed_10m_max') ?? cur.wind_speed_10m ?? 0),
    rain_mm: r1(d('precipitation_sum') ?? 0), rain_prob: Math.round(d('precipitation_probability_max') ?? 0),
    uv_max: uv, description: WMO[code] || `code météo ${code}`,
  };
} else {
  throw new Error('Aucune source météo disponible (OpenWeatherMap et Open-Meteo en échec)');
}

// ---- Choix déterministe de la catégorie ----
const CATS = ['santé et bien-être', 'vêtements', 'activités extérieures', 'transport et déplacements',
  'hydratation', 'protection contre la pluie', 'protection solaire/UV', 'vie quotidienne'];
const valid = ['santé et bien-être', 'vêtements', 'activités extérieures', 'transport et déplacements', 'hydratation', 'vie quotidienne'];
if (weather.rain_prob >= 40 || weather.rain_mm >= 1) valid.push('protection contre la pluie');
if (weather.uv_max != null && weather.uv_max >= 5) valid.push('protection solaire/UV');

const store = $getWorkflowStaticData('global');
const history = store.history || [];
const dayMs = 86400000;
const t = Date.parse(today + 'T00:00:00Z');
const iso = ms => new Date(ms).toISOString().slice(0, 10);
const yesterday = iso(t - dayMs), start30 = iso(t - 30 * dayMs);
const yCat = (history.find(h => h.date === yesterday) || {}).category;
let candidates = CATS.filter(c => valid.includes(c) && c !== yCat);
if (!candidates.length) candidates = ['vie quotidienne'];

let category, reason;
if (weather.temp_max >= 28 && candidates.includes('hydratation')) {
  category = 'hydratation'; reason = `temp max ${weather.temp_max} °C >= 28 °C (prioritaire)`;
} else {
  const recent = history.filter(h => h.date >= start30 && h.date < today);
  const count = c => recent.filter(h => h.category === c).length;
  const last = c => recent.filter(h => h.category === c).map(h => h.date).sort().pop() || '';
  candidates.sort((a, b) => count(a) - count(b) || (last(a) < last(b) ? -1 : last(a) > last(b) ? 1 : 0) || CATS.indexOf(a) - CATS.indexOf(b));
  category = candidates[0]; reason = `moins utilisée sur 30 j (${count(category)} fois), veille=${yCat || 'aucune'}`;
}

return [{ json: { cfg, today, weather, category, reason, attempt: 1, tooClose: null, retried429: false, rejected: [] } }];
