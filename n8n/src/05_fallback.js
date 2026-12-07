// Nœud « Fallback (modèles de texte) ». Message sans IA, avec les vraies données météo.
const s = $input.first().json;
const w = s.weather;
const v = {
  tmin: w.temp_min, tmax: w.temp_max, humidity: w.humidity, wind: w.wind_kmh, rain_mm: w.rain_mm, rain_prob: w.rain_prob,
  uv: w.uv_max ?? 'élevé', description: w.description, laundry: w.humidity >= 75 ? "à l'intérieur" : 'dehors',
};
const T = {
  'santé et bien-être': [`Avec ${v.tmin} à ${v.tmax} °C, offrez-vous 5 minutes d'étirements au réveil pour bien démarrer.`,
    `Humidité à ${v.humidity} % : aérez votre chambre 10 minutes ce matin pour un air plus sain.`,
    `Profitez des ${v.tmax} °C de l'après-midi pour une courte marche digestive après le déjeuner.`,
    'Ce soir, coupez les écrans 30 minutes avant de dormir : votre sommeil vous dira merci.'],
  'vêtements': [`Entre ${v.tmin} et ${v.tmax} °C, misez sur plusieurs couches faciles à retirer dans la journée.`,
    `Vent jusqu'à ${v.wind} km/h : une veste coupe-vent légère fera toute la différence.`,
    `Matinée à ${v.tmin} °C : un foulard léger dans le sac évitera le coup de froid du matin.`,
    `Avec ${v.tmax} °C au plus chaud, privilégiez des matières respirantes comme le coton ou le lin.`],
  'activités extérieures': [`Avec ${v.description} et ${v.tmax} °C, c'est le moment idéal pour une balade en fin de journée.`,
    `Vent à ${v.wind} km/h : choisissez un parcours abrité pour votre sortie sportive.`,
    `Programmez votre activité extérieure en milieu de journée, quand il fera ${v.tmax} °C.`,
    `Pourquoi ne pas déjeuner dehors aujourd'hui ? ${v.description}, jusqu'à ${v.tmax} °C.`],
  'transport et déplacements': [`Prévoyez 10 minutes de marge pour vos trajets : ${v.description} et vent à ${v.wind} km/h.`,
    `Avec ${v.tmin} °C ce matin, laissez le pare-brise désembuer avant de partir.`,
    `Et si vous faisiez un trajet à pied ou à vélo aujourd'hui ? Jusqu'à ${v.tmax} °C annoncés.`,
    `Vérifiez la pression de vos pneus : les écarts de température (${v.tmin}-${v.tmax} °C) la font varier.`],
  'hydratation': [`Jusqu'à ${v.tmax} °C aujourd'hui : gardez une gourde à portée de main et buvez par petites gorgées.`,
    'Ajoutez quelques rondelles de citron ou de menthe à votre eau pour boire plus facilement.',
    `Mangez des fruits riches en eau (pastèque, orange, concombre) avec ${v.tmax} °C annoncés.`,
    "Fixez-vous un rappel toutes les deux heures pour boire un verre d'eau aujourd'hui."],
  'protection contre la pluie': [`Pluie probable à ${v.rain_prob} % : glissez un parapluie compact dans votre sac.`,
    `${v.rain_mm} mm attendus : privilégiez des chaussures imperméables aujourd'hui.`,
    'Protégez votre téléphone et vos papiers dans une pochette étanche, la pluie est annoncée.',
    `Avec ${v.rain_prob} % de risque d'averse, prévoyez un plan B à l'abri pour vos activités.`],
  'protection solaire/UV': [`Indice UV de ${v.uv} : appliquez une crème solaire avant de sortir, même en ville.`,
    `UV à ${v.uv} : lunettes de soleil et casquette sont vos alliées entre 12 h et 16 h.`,
    `Cherchez l'ombre aux heures les plus chaudes, l'indice UV monte jusqu'à ${v.uv}.`,
    `Renouvelez la crème solaire toutes les 2 heures si vous restez dehors (UV ${v.uv}).`],
  'vie quotidienne': [`Avec ${v.humidity} % d'humidité, c'est un bon jour pour étendre le linge ${v.laundry}.`,
    "Profitez de la lumière du jour pour ouvrir grand les rideaux et économiser l'électricité.",
    'Préparez dès ce soir vos affaires de demain pour une matinée plus sereine.',
    "Arrosez vos plantes tôt le matin ou en soirée pour limiter l'évaporation."],
};
// Choix déterministe : le modèle le moins utilisé récemment (rotation selon le jour)
const list = T[s.category] || T['vie quotidienne'];
const store = $getWorkflowStaticData('global');
const used = new Set((store.history || []).map(h => h.advice));
const day = Math.floor(Date.parse(s.today + 'T00:00:00Z') / 86400000);
const advice = list.map((_, i) => list[(i + day) % list.length]).find(a => !used.has(a)) || list[day % list.length];
const emoji = /pluie|averse|bruine/.test(w.description) ? '☔' : /orage/.test(w.description) ? '⛈️' : /nuag|couvert/.test(w.description) ? '⛅' : '☀️';
const uvTxt = w.uv_max != null ? `, UV ${w.uv_max}` : '';
const summary = `${emoji} Bonjour ! À ${s.cfg.city} aujourd'hui : ${w.description}, de ${w.temp_min} à ${w.temp_max} °C, ` +
  `vent ${w.wind_kmh} km/h, pluie ${w.rain_prob} % (${w.rain_mm} mm)${uvTxt}.`;
return [{ json: { ...s, text: `${summary}\nConseil du jour : ${advice}`, advice, source: 'fallback', angle: null } }];
