// Nœud « Enregistrer le statut d'envoi ». Succès = HTTP 200 et status.groupName différent de REJECTED.
const s = $('Message final').first().json;
const res = $input.first().json; // { statusCode, body }
const body = typeof res.body === 'string' ? JSON.parse(res.body || '{}') : (res.body || {});
const msg = (body.messages && body.messages[0]) || body;
const group = (msg.status && msg.status.groupName) || '';
const ok = res.statusCode === 200 && group !== 'REJECTED';

const store = $getWorkflowStaticData('global');
const rec = (store.history || []).find(h => h.date === s.today);
if (rec) {
  rec.status = ok ? 'sent' : 'failed';
  rec.provider_message_id = msg.messageId || null;
  rec.sent_at = ok ? new Date().toISOString() : null;
}
// On ne garde que 400 jours d'historique (365 j nécessaires pour l'anti-doublons)
const cutoff = new Date(Date.now() - 400 * 86400000).toISOString().slice(0, 10);
store.history = (store.history || []).filter(h => h.date >= cutoff);

const report = {
  statut: ok ? 'sent' : 'failed', date: s.today, ville: s.cfg.city, categorie: s.category, angle: s.angle, source: s.source,
  essais: s.attempt, similarite_max: s.similarityMax ?? null, rejets: s.rejected, messageId: msg.messageId || null,
  infobip: group || `HTTP ${res.statusCode}`, message: s.text,
};
if (!ok) throw new Error(`Envoi WhatsApp échoué : ${JSON.stringify(report)}`); // exécution en erreur -> visible dans n8n
return [{ json: report }];
