// Page d'état des visiteurs (1.0.73) : rien que ce que page.json contient, écrit avec textContent. Relue toutes les 30 s.
"use strict";

var DEMO = { tout_va_bien: true, message: "Serveur ouvert ce week-end, pseudo à me donner avant.", jeux: [{ nom: "Minecraft", en_ligne: true, adresse: "mc.exemple.fr" }], maj: Math.floor(Date.now() / 1000) };
function el(tag, cls, texte) { var e = document.createElement(tag); if (cls) e.className = cls; if (texte != null) e.textContent = texte; return e; }

function carte(j) {
  var c = el("div", "carte-jeu"), tete = el("div", "jeu-tete"), p = el("span", "jeu-pastille " + (j.en_ligne ? "en-ligne" : "hors"));
  tete.appendChild(el("h2", "jeu-nom", String(j.nom || "Serveur")));
  p.appendChild(el("i", "pt"));
  p.appendChild(el("span", null, j.en_ligne ? "En marche" : "Éteint"));
  tete.appendChild(p);
  c.appendChild(tete);
  if (j.adresse) {
    var l = el("div", "jeu-ligne");
    l.appendChild(el("span", "cle", "Pour rejoindre"));
    l.appendChild(el("span", "val adresse", String(j.adresse)));
    c.appendChild(l);
  }
  return c;
}

function rendre(d) {
  if (!d || typeof d !== "object") return;
  var e = document.getElementById("etat"), m = document.getElementById("message"), jeux = document.getElementById("jeux");
  e.hidden = typeof d.tout_va_bien !== "boolean";
  document.getElementById("etat-point").className = "point " + (d.tout_va_bien ? "ok" : "warn");
  document.getElementById("etat-texte").textContent = d.tout_va_bien ? "Tout va bien" : "Souci en cours";
  m.hidden = typeof d.message !== "string";
  m.textContent = typeof d.message === "string" ? d.message : "";
  jeux.textContent = "";
  (Array.isArray(d.jeux) ? d.jeux : []).slice(0, 6).forEach(function (j) { if (j) jeux.appendChild(carte(j)); });
  var h = new Date(1000 * Number(d.maj));
  document.getElementById("horloge").textContent = isNaN(h) ? "" : "Mis à jour à " + h.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

var demo = false;
try { demo = new URLSearchParams(location.search).get("demo") === "1"; } catch (e) { /* sans démonstration */ }
function charger() {
  if (demo) { rendre(DEMO); return; }
  fetch("page.json", { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).then(rendre).catch(function () { /* la tour reviendra */ });
}
charger();
if (!demo) setInterval(charger, 30000);
