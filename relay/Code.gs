// مستقبل تنبيهات المليوني (Google Apps Script على حساب أحمد) — 1 ديسمبر 2026
// TradingView يرسل التنبيه (webhook) هنا مباشرة → ينحفظ فوراً → البوت يقراه كل دقيقة (GET).
// بدون حد TradingView وبدون ntfy (اللي كان يرجّع 429).
// GET يرجّع بس التنبيهات اللي رمزها k يطابق ?k= (نفس NTFY_KEY عند البوت).

var KEEP_SEC = 3 * 86400;

function doPost(e) {
  var raw = (e && e.postData && e.postData.contents) || '';
  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    var p = PropertiesService.getScriptProperties();
    var now = Date.now();
    var id = String(now) + '-' + Math.floor(Math.random() * 1e6);
    p.setProperty('m_' + id, JSON.stringify({id: id, at: Math.floor(now / 1000), message: raw.slice(0, 2000)}));
    var all = p.getProperties();
    for (var k in all) {
      if (k.indexOf('m_') === 0 && now - Number(k.slice(2).split('-')[0]) > KEEP_SEC * 1000) p.deleteProperty(k);
    }
  } finally {
    lock.releaseLock();
  }
  return ContentService.createTextOutput('ok');
}

function doGet(e) {
  var key = (e && e.parameter && e.parameter.k) || '';
  var since = (e && e.parameter && e.parameter.since) || '';
  var all = PropertiesService.getScriptProperties().getProperties();
  var out = [];
  for (var k in all) {
    if (k.indexOf('m_') !== 0) continue;
    var ev;
    try { ev = JSON.parse(all[k]); } catch (err) { continue; }
    if (since && ev.id <= since) continue;
    var x;
    try { x = JSON.parse(ev.message); } catch (err) { continue; }
    if (!key || !x || x.k !== key) continue;
    out.push(ev);
  }
  out.sort(function (a, b) { return a.id < b.id ? -1 : 1; });
  return ContentService.createTextOutput(JSON.stringify({ok: true, events: out}))
    .setMimeType(ContentService.MimeType.JSON);
}
