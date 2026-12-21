// A02. One atomic record per origin. Only one unresolved validation at a time.
const cartSync = (() => {
  'use strict';
  const key = 'honoua.a02.v1';
  const state = () => JSON.parse(localStorage.getItem(key) || '{}');
  const save = s => localStorage.setItem(key, JSON.stringify(s));
  const lock = fn => navigator.locks.request(key, async () => fn(state()));
  const el = id => document.getElementById(id);
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
  const invalid = () => { throw Error('Réponse non confirmée'); };
  const errorText = code => ({
    401:'Session expirée ou révoquée. Synchronisation suspendue.',
    409:'Conflit de validation. Vérifiez le reçu dans le suivi avant toute nouvelle saisie.',
    400:'Demande refusée. Vérification nécessaire.',
    422:'Données refusées. Vérification nécessaire.'
  }[code] || 'Service indisponible ou réponse incomplète.');
  function show(message, retry=false, ok=false) {
    const box = el('sync-status');
    if (!box) return;
    box.textContent = message + ' ';
    if (retry) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = 'Réessayer';
      button.onclick = () => submit();
      box.append(button);
    }
    if (ok && !el('sync-list')) {
      const link = document.createElement('a');
      link.href = 'suivi-co2.html#co2-cart-history-section';
      link.textContent = 'Consulter mon historique';
      box.append(link);
    }
  }
  async function request(s, path, method, entry) {
    const headers = {Accept:'application/json'};
    if (s.token) headers.Authorization = 'Bearer ' + s.token;
    if (entry) {
      headers['Idempotency-Key'] = entry.uuid;
      headers['Content-Type'] = 'application/json';
    }
    for (let n=0; n<3; n++) {
      try {
        const res = await fetch('https://api.honoua.com/api/' + path, {
          method, headers, body:entry?.body, credentials:'omit', cache:'no-store',
          redirect:'error', signal:AbortSignal.timeout(8000)
        });
        if (res.status === 401) {
          s.suspended = true;
          if ((await res.clone().json().catch(()=>null))?.detail?.code === 'TOKEN_REVOKED') delete s.token;
          save(s);
        }
        if (res.status !== (path === 'anonymous-sessions' ? 201 : 200))
          throw Object.assign(Error(), {code:res.status});
        return await res.json();
      } catch (e) {
        if (n===2 || (e.code && e.code<500 && e.name!=='TimeoutError')) throw e;
        await delay(350 * (n+1));
      }
    }
  }
  async function session(s) {
    if (s.suspended) throw Object.assign(Error(), {code:401});
    if (s.token) return;
    if (s.bound) invalid();
    const r = await request(s,'anonymous-sessions','POST');
    if (r.token_type!=='Bearer' || !/^[\w-]{43}$/.test(r.token || '')) invalid();
    s.token=r.token;
    s.bound=true;
    save(s);
  }
  // Share simultaneous dashboard reads, never cache a completed request.
  let reading;
  function read(limit) {
    if (!reading) {
      const current = fetchRows(el('sync-list') ? 200 : limit);
      reading = current;
      const release = () => { if (reading === current) reading = null; };
      current.then(release, release);
    }
    return reading.then(rows => rows.slice(0,limit));
  }
  addEventListener('cart-confirmed', () => { reading = null; });
  async function fetchRows(limit) {
    return lock(async s => {
      await session(s);
      const rows = await request(s,'cart/history?limit='+Number(limit),'GET');
      if (!Array.isArray(rows) || rows.some(r=>!Number.isSafeInteger(r.id) ||
        !Number.isFinite(Date.parse(r.created_at)) || !Number.isFinite(r.total_co2_g) ||
        !Number.isFinite(r.total_distance_km) || !Number.isInteger(r.nb_articles))) invalid();
      return rows;
    });
  }
  let busy=false;
  async function submit(payload) {
    if (busy) return false;
    busy=true;
    show('Enregistrement en attente…');
    try {
      return await lock(async s=>{
        if (s.pending && payload) {
          show('Nouveau panier non envoyé. Une validation précédente reste en attente. '+
            (s.blocked ? errorText(s.blocked) : ''), !s.blocked);
          return false;
        }
        if (payload) {
          s.pending={uuid:crypto.randomUUID(),body:JSON.stringify(payload)};
          save(s);
        }
        if (!s.pending) { show(s.receipt ? 'Dernier panier enregistré.' : '',false,!!s.receipt); return false; }
        try {
          if (s.blocked) throw Object.assign(Error(),{code:s.blocked});
          await session(s);
          const receipt = await request(s,'cart/history','POST',s.pending);
          if (receipt.status!=='ok' || !Number.isSafeInteger(receipt.id) || receipt.id<1) invalid();
          s.receipt={id:receipt.id,uuid:s.pending.uuid};
          delete s.pending;
          save(s);
          show('Panier enregistré · reçu n° '+receipt.id+'.',false,true);
          dispatchEvent(new Event('cart-confirmed'));
          return true;
        } catch(e) {
          if ([400,401,409,422].includes(e.code)) { s.blocked=e.code; save(s); }
          show('Enregistrement non confirmé. '+errorText(e.code), !s.blocked);
          return false;
        }
      });
    } catch {
      show('Enregistrement non confirmé. Vérifiez le stockage et la compatibilité du navigateur.');
      return false;
    } finally { busy=false; }
  }
  function restore() {
    try {
      const s=state();
      if (s.suspended) show(errorText(401));
      else if (s.pending) show('Enregistrement non confirmé. '+(s.blocked ? errorText(s.blocked) : 'Validation en attente.'), !s.blocked);
      else if (s.receipt) show('Dernier panier enregistré · reçu n° '+s.receipt.id+'.',false,true);
      else show('');
    } catch { show('Stockage local inaccessible.'); }
  }
  addEventListener('DOMContentLoaded',restore);
  addEventListener('storage',e=>{
    if (e.key===key || e.key===null) {
      restore();
      if (!e.newValue || JSON.parse(e.newValue).receipt?.uuid!==JSON.parse(e.oldValue||'{}').receipt?.uuid)
        dispatchEvent(new Event('cart-confirmed'));
    }
  });
  return {submit, read, show, errorText};
})();
