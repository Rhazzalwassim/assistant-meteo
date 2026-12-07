// Nœud « Message final ». Point de jonction des chemins IA et fallback. Enregistre le message en « pending ».
const s = $input.first().json;
const store = $getWorkflowStaticData('global');
store.history = (store.history || []).filter(h => h.date !== s.today);
store.history.push({
  date: s.today, city: s.cfg.city, category: s.category, weather: s.weather, text: s.text, advice: s.advice,
  source: s.source, attempts: s.attempt, similarity: s.similarityMax ?? null, status: 'pending', created_at: new Date().toISOString(),
});
const infobipBody = { from: s.cfg.whatsappSender, to: s.cfg.whatsappTo, content: { text: s.text } };
return [{ json: { ...s, infobipBody } }];
