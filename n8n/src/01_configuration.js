// Nœud « Configuration et garde-fou ». Réglages non secrets + règle « jamais deux envois le même jour ».
// Les clés ne sont PAS ici : elles sont dans les Credentials n8n.
const cfg = {
  city: 'Rabat',
  lat: 34.0209,
  lon: -6.8416,
  timezone: 'Africa/Casablanca',
  language: 'fr',
  model: 'gemini-3.5-flash-lite',
  infobipBaseUrl: 'https://api.infobip.com',
  whatsappSender: '447860088970',   // expéditeur Infobip (chiffres, sans +)
  whatsappTo: '212600000000',       // À REMPLACER : votre numéro (indicatif pays, sans + ni 0)
  similarityThreshold: 0.55,
  maxAttempts: 4,
};

// « Aujourd'hui » dans le fuseau du lieu (le Maroc est en UTC+0 depuis le 20/09/2026)
const today = new Date().toLocaleDateString('en-CA', { timeZone: cfg.timezone }); // AAAA-MM-JJ

// Historique persistant (équivalent de la table SQLite). Conservé entre les exécutions de production (workflow actif).
const store = $getWorkflowStaticData('global');
store.history = store.history || [];

const already = store.history.find(h => h.date === today && h.status === 'sent');
if (already) {
  // Déjà envoyé aujourd'hui : on arrête le workflow ici (aucun item en sortie).
  return [];
}
return [{ json: { cfg, today } }];
