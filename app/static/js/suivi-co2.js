// A07 V11 — one authenticated snapshot, one owner of all four dashboard views.
(() => {
  "use strict";
  const LIMIT = 200;
  const BUDGET_PER_PERSON_KG = 2000;
  const HOUSEHOLD_KEY = "honoua_household_size";
  const $ = id => document.getElementById(id);
  const set = (id, value) => { $(id).textContent = value; };
  const format = (n, digits = 3) => n.toLocaleString("fr-FR", {maximumFractionDigits: digits});
  const kg = g => format(g / 1000) + " kg";
  const dateParts = new Intl.DateTimeFormat("fr-FR", {timeZone:"Europe/Paris", year:"numeric", month:"2-digit", day:"2-digit"});
  const parisDate = date => {
    const parts = dateParts.formatToParts(date);
    const n = type => Number(parts.find(p => p.type === type).value);
    return new Date(Date.UTC(n("year"), n("month") - 1, n("day")));
  };
  const monthKey = date => date.toISOString().slice(0,7);
  function weekKey(date) {
    const d = new Date(date);
    d.setUTCDate(d.getUTCDate() + 4 - (d.getUTCDay() || 7));
    const first = new Date(Date.UTC(d.getUTCFullYear(),0,1));
    const week = Math.ceil(((d - first) / 86400000 + 1) / 7);
    return d.getUTCFullYear() + "-W" + String(week).padStart(2,"0");
  }
  const percent = (a,b) => b > 0 ? (a-b)*100/b : null;
  const percentText = v => v === null ? "— %" : (v > 0 ? "+" : "") + format(v,1) + " %";
  let household = 1, period = "month", metric = "co2", snapshot = null;
  let running = null, generation = 0, queued = false;
  let ready = false;
  const buttons = () => [$("sync-refresh"), $("co2-challenges-refresh")];
  const sections = ["suivi-budget","suivi-evolution","co2-cart-history-section","co2-challenges-section"];

  function renderBudget(rows, now, incomplete) {
    const year = parisDate(now).getUTCFullYear();
    const used = rows.filter(r => parisDate(new Date(r.created_at)).getUTCFullYear() === year)
      .reduce((sum,r) => sum + r.total_co2_g,0);
    const total = BUDGET_PER_PERSON_KG * household;
    const pct = used / 1000 / total * 100;
    set("budget-total", format(total) + " kg");
    set("co2-consomme", kg(used) + (incomplete ? " (minimum connu)" : ""));
    set("budget-used", incomplete ? "— %" : format(pct,1) + " %");
    set("budget-left", incomplete ? "— kg (— %)" : format(Math.max(0,total-used/1000)) + " kg (" + format(Math.max(0,100-pct),1) + " %)");
    $("budget-progress-bar").style.width = incomplete ? "0%" : Math.min(pct,100) + "%";
    const level = incomplete || pct > 100 ? "red" : pct > 80 ? "orange" : "green";
    $("budget-status").className = "suivi-budget-status status-" + level;
    set("budget-status", incomplete
      ? "Historique potentiellement incomplet : limite de 200 reçus atteinte. Budget annuel non exhaustif ; solde et trajectoire indisponibles."
      : (pct > 100 ? "Budget dépassé" : pct > 80 ? "Budget à surveiller" : "Budget maîtrisé") + " — " + format(pct,1) + " % du budget utilisé en " + year);
  }

  function seriesFrom(rows) {
    const map = new Map();
    for (const row of rows) {
      const date = parisDate(new Date(row.created_at));
      const key = period === "month" ? monthKey(date) : weekKey(date);
      const point = map.get(key) || {key, co2:0, distance:0};
      point.co2 += row.total_co2_g / 1000;
      point.distance += row.total_distance_km;
      map.set(key,point);
    }
    return [...map.values()].sort((a,b) => a.key.localeCompare(b.key));
  }
  function drawChart(points) {
    const canvas = $("evo-chart"), ctx = canvas.getContext("2d");
    if (!ctx) return;
    const w=Math.max(200,canvas.clientWidth), h=Math.min(260,Math.max(180,Math.round(w*0.56)));
    const dpr=window.devicePixelRatio || 1;
    canvas.style.height=h+"px";canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
    ctx.setTransform(dpr,0,0,dpr,0,0);
    const left=36,right=36,top=12,bottom=h-29;
    ctx.clearRect(0,0,w,h);
    ctx.font="11px sans-serif";
    ctx.fillStyle="#555";
    if (!points.length) { ctx.textAlign="center"; ctx.fillText("Aucune donnée disponible",w/2,h/2); return; }
    const max=Math.max(1,...points.map(p=>p[metric]));
    const x=i=>points.length===1 ? (left+w-right)/2 : left+i*(w-right-left)/(points.length-1);
    const y=v=>bottom-v/max*(bottom-top);
    ctx.strokeStyle="#ddd";
    ctx.beginPath(); ctx.moveTo(left,top); ctx.lineTo(left,bottom); ctx.lineTo(w-right,bottom); ctx.stroke();
    ctx.strokeStyle="#062909"; ctx.lineWidth=2; ctx.beginPath();
    points.forEach((p,i)=> i ? ctx.lineTo(x(i),y(p[metric])) : ctx.moveTo(x(i),y(p[metric])));
    ctx.stroke();
    ctx.fillStyle="#062909";
    points.forEach((p,i)=>{ctx.beginPath();ctx.arc(x(i),y(p[metric]),3,0,Math.PI*2);ctx.fill();});
    ctx.textAlign="center"; ctx.fillStyle="#555";
    const step=Math.max(1,Math.ceil(points.length/5));
    points.forEach((p,i)=>{if(i%step===0 || i===points.length-1) ctx.fillText(p.key,x(i),bottom+15);});
  }
  function renderEvolution(rows, incomplete) {
    const points=seriesFrom(rows), last=points.at(-1), previous=points.at(-2);
    set("evo-current-period",last?.key || "—");
    set("evo-current-co2",last ? format(last.co2) + " kg" : "— kg");
    set("evo-current-distance",last ? format(last.distance) + " km" : "— km");
    set("evo-co2-change",last && previous && !incomplete ? percentText(percent(last.co2,previous.co2)) : "— %");
    set("evo-distance-change",last && previous && !incomplete ? percentText(percent(last.distance,previous.distance)) : "— %");
    set("evo-legend","Graphique : " + (metric==="co2" ? "CO₂ (kg)" : "Distance (km)") + " par période" + (incomplete ? " — historique potentiellement incomplet" : ""));
    drawChart(points);
  }
  function renderHistory(rows) {
    const list=$("co2-cart-history-list");
    list.replaceChildren();
    if (!rows.length) { list.textContent="Aucun panier enregistré."; return; }
    for (const row of rows) {
      const card=document.createElement("article");
      card.className="co2-cart-history-item";card.dataset.receiptId=String(row.id);
      const date=new Date(row.created_at).toLocaleString("fr-FR",{timeZone:"Europe/Paris"});
      card.textContent="Reçu n° "+row.id+" · "+date+" · "+row.nb_articles+" article(s) · "+kg(row.total_co2_g)+" CO₂e · "+format(row.total_distance_km)+" km";
      list.append(card);
    }
  }
  function render(data) {
    const {rows,now,incomplete,version}=data;
    renderHistory(rows);
    renderBudget(rows,now,incomplete);
    renderEvolution(rows,incomplete);
    window.honouaChallengeView.render(rows,now);
    set("sync-status","Historique synchronisé : "+rows.length+" reçu(s)."+(incomplete?" Limite de 200 atteinte : historique potentiellement incomplet.":""));
    sections.forEach(id=>{$(id).dataset.historyVersion=String(version);});
  }
  function unavailable(message) {
    snapshot=null;
    set("sync-status",message);
    set("co2-cart-history-list",message);
    set("budget-total",format(BUDGET_PER_PERSON_KG*household)+" kg");
    set("co2-consomme","— kg");set("budget-used","— %");set("budget-left","— kg (— %)");
    $("budget-progress-bar").style.width="0%";
    $("budget-status").className="suivi-budget-status status-red";
    set("budget-status",message);
    renderEvolution([],false);
    window.honouaChallengeView.render([],new Date(),message);
    sections.forEach(id=>{delete $(id).dataset.historyVersion;});
  }
  function freshRows(rows) {
    if (!Array.isArray(rows) || rows.length>LIMIT || new Set(rows.map(r=>r.id)).size!==rows.length ||
        rows.some(r=>!Number.isSafeInteger(r.id)||r.id<1||!Number.isFinite(Date.parse(r.created_at))||
          !Number.isSafeInteger(r.total_co2_g)||r.total_co2_g<0||!Number.isFinite(r.total_distance_km)||r.total_distance_km<0||
          !Number.isInteger(r.nb_articles)||r.nb_articles<0)) throw new Error("Historique non exploitable.");
    return Object.freeze(rows.map(row=>Object.freeze({...row})));
  }
  // User clicks while busy coalesce. A confirmation during a read queues exactly
  // one subsequent read and invalidates the older generation before it can render.
  function refresh(forceAfterConfirmation=false) {
    if (running) {
      if (forceAfterConfirmation) {generation++;queued=true;}
      return running;
    }
    generation++;
    unavailable("Lecture des paniers enregistrés…");
    buttons().forEach(b=>b.disabled=true);
    running=(async()=>{
      do {
        queued=false;
        const version=generation;
        try {
          const rows=freshRows(await cartSync.read(LIMIT));
          if (version!==generation) continue;
          const data=Object.freeze({rows,now:new Date(),incomplete:rows.length===LIMIT,version});
          render(data);snapshot=data;
        } catch(e) {
          if (version!==generation) continue;
          unavailable(e.code===401
            ? "Session expirée ou révoquée. Synchronisation suspendue ; votre identité est conservée."
            : "Lecture impossible. "+cartSync.errorText(e.code)+" Réessayez avec Actualiser.");
        }
      } while(queued);
    })().finally(()=>{running=null;buttons().forEach(b=>b.disabled=false);});
    return running;
  }
  window.honouaHistory={
    refresh:()=>refresh(),
    read:async()=>{if(running) await running; else if(!snapshot) await refresh(); if(!snapshot) throw new Error("Historique indisponible");return snapshot.rows;}
  };
  function init() {
    if(ready) return;
    ready=true;
    const input=$("household-size-input");
    try {const n=Number(localStorage.getItem(HOUSEHOLD_KEY) || localStorage.getItem("honoua_foyer_size"));if(Number.isInteger(n)&&n>=1&&n<=10) household=n;} catch {}
    input.value=String(household);
    function saveHousehold(){
      household=Math.min(10,Math.max(1,Math.round(Number(input.value)||1)));input.value=String(household);
      try {localStorage.setItem(HOUSEHOLD_KEY,String(household)); localStorage.setItem("honoua_foyer_size",String(household));} catch {}
      if(snapshot) renderBudget(snapshot.rows,snapshot.now,snapshot.incomplete);
      else set("budget-total",format(BUDGET_PER_PERSON_KG*household)+" kg");
    }
    $("household-size-save").addEventListener("click",saveHousehold);
    input.addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();saveHousehold();}});
    for (const value of ["month","week"]) $("evo-period-"+value).addEventListener("click",()=>{
      period=value;for(const option of ["month","week"]) $("evo-period-"+option).classList.toggle("evo-period-btn-active",option===period);
      if(snapshot) renderEvolution(snapshot.rows,snapshot.incomplete);
    });
    for (const [value,id] of [["co2","evo-metric-co2"],["distance","evo-metric-distance"]]) $(id).addEventListener("click",()=>{
      metric=value;$("evo-metric-co2").classList.toggle("evo-metric-btn-active",metric==="co2");$("evo-metric-distance").classList.toggle("evo-metric-btn-active",metric==="distance");
      if(snapshot) renderEvolution(snapshot.rows,snapshot.incomplete);
    });
    buttons().forEach(b=>b.addEventListener("click",()=>refresh()));
    window.addEventListener("cart-confirmed",()=>refresh(true));
    window.addEventListener("pageshow",e=>{if(e.persisted) refresh(true);});
    const links=[...document.querySelectorAll("#suivi-co2-nav a")];
    const active=id=>links.forEach(l=>l.classList.toggle("is-active",l.hash==="#"+id));
    links.forEach(l=>l.addEventListener("click",()=>active(l.hash.slice(1))));
    active("suivi-budget");
    if("IntersectionObserver" in window){
      const observer=new IntersectionObserver(entries=>{
        const best=entries.filter(e=>e.isIntersecting).sort((a,b)=>b.intersectionRatio-a.intersectionRatio)[0];
        if(best) active(best.target.id);
      },{rootMargin:"-30% 0px -55% 0px",threshold:[0.01,0.1,0.4]});
      links.forEach(l=>observer.observe($(l.hash.slice(1))));
    }
    window.addEventListener("resize",()=>drawChart(snapshot ? seriesFrom(snapshot.rows) : []));
    window.setupCo2ChallengesMvp();
  }
  document.addEventListener("DOMContentLoaded",init,{once:true});
})();
