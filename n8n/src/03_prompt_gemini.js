// Nœud « Préparer la requête Gemini ». Prompt identique à la version Python. Pas de temperature/top_p/top_k.
const s = $input.first().json;
const { cfg, weather, category } = s;
const ANGLES = ['astuce pratique', 'fait surprenant', 'question au lecteur', 'mini-défi du jour', 'conseil pour le soir',
  'idée pour le trajet', 'geste malin et économique', 'conseil express en une minute'];
const JOURS = ['dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi'];
const d = new Date(weather.date + 'T12:00:00Z');
const dayIndex = Math.floor(d.getTime() / 86400000);
const angle = ANGLES[(dayIndex + s.attempt - 1) % ANGLES.length];

const store = $getWorkflowStaticData('global');
const recent = (store.history || []).filter(h => h.date < weather.date).sort((a, b) => (a.date < b.date ? 1 : -1))
  .slice(0, 20).map(h => `- ${h.advice}`).join('\n') || "- (aucun pour l'instant)";

const system = `Tu es un assistant météo amical qui envoie chaque matin un court message à un particulier.
Règles impératives :
- Écris dans la langue suivante : ${cfg.language}.
- Le message complet (weather_summary + advice) fait de 3 à 5 lignes au maximum.
- Utilise au maximum 1 emoji dans tout le message.
- weather_summary : 1 ou 2 phrases qui résument la météo du jour à partir des données fournies, sans inventer de chiffres.
- advice : 1 ou 2 phrases, un seul conseil concret, original et utile, strictement dans la catégorie imposée et adapté à la météo du jour.
- Le conseil ne doit ni reprendre ni paraphraser un conseil de la liste « à ne pas répéter ».
- category : recopie exactement la catégorie imposée.
- Réponds uniquement avec un objet JSON {"weather_summary": string, "advice": string, "category": string}.`;

let user = `Ville : ${cfg.city}
Date : ${JOURS[d.getUTCDay()]} ${weather.date}
Données météo du jour :
- description : ${weather.description}
- température actuelle : ${weather.temp_current} °C (min ${weather.temp_min} °C, max ${weather.temp_max} °C)
- humidité : ${weather.humidity} %
- vent max : ${weather.wind_kmh} km/h
- pluie prévue : ${weather.rain_mm} mm (probabilité max ${weather.rain_prob} %)
- indice UV max : ${weather.uv_max ?? 'inconnu'}

Catégorie imposée pour le conseil : ${category}
Angle à adopter pour le conseil : ${angle}

Conseils récents à NE PAS répéter (ni reformuler) :
${recent}`;
if (s.tooClose) {
  user += `

ATTENTION : ta proposition précédente était trop proche de ce conseil déjà envoyé :
« ${s.tooClose} »
Propose une idée réellement différente (autre action, autre moment de la journée, autre objet), avec l'angle « ${angle} ».`;
}

const geminiBody = {
  systemInstruction: { parts: [{ text: system }] },
  contents: [{ role: 'user', parts: [{ text: user }] }],
  generationConfig: {
    responseMimeType: 'application/json',
    responseSchema: {
      type: 'OBJECT',
      properties: { weather_summary: { type: 'STRING' }, advice: { type: 'STRING' }, category: { type: 'STRING' } },
      required: ['weather_summary', 'advice', 'category'],
      propertyOrdering: ['weather_summary', 'advice', 'category'],
    },
  },
};
return [{ json: { ...s, angle, geminiBody } }];
