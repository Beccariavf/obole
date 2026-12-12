// Obole — partie « Résultats » de la section Thèse & Société (#46).
//
// Elle réunit, dans cet ordre : la bande « Suivi » (markup et comportement
// inchangés, rendue ailleurs), les **sources de la société** (site relations
// investisseurs, ISIN, LEI — saisie humaine, jamais écrite par le MCP), le
// bouton **Copier la consigne** (même texte que le prompt MCP) et l'**historique
// des fiches** (période, date, sources en liens, dépliage du markdown, suppression).
//
// Alignement de fiche OBLIGATOIRE, comme `suivi.js` : sans le ticker suivi, les
// sources et les fiches d'une valeur s'afficheraient sous une autre, et une
// suppression viserait la mauvaise. Aucun calcul métier ici : la validation vit
// côté serveur (`data/earnings.py`), le front ne fait que transporter et rendre.
import { api } from "./api.js";
import { renderThesis } from "./markdown.js";

// Libellés français des types fermés de source (mêmes clés que `config.py`).
const SOURCE_LABELS = {
  communique: "communiqué",
  presentation: "présentation",
  transcription: "transcription",
  rapport: "rapport",
  autre: "autre",
};

function blankSources() {
  return { ir_url: "", isin: "", lei: "" };
}

export const earningsMixin = {
  // --- état -----------------------------------------------------------------
  earnTicker: null,
  earnLoaded: false,
  earnLoading: false,
  earnError: "",
  earnMsg: "",
  earnSources: blankSources(), // formulaire
  earnSourcesSaved: blankSources(), // dernier état serveur (badge « renseigné »)
  earnSavingSources: false,
  earnReports: [],
  earnOpen: {}, // période -> déplié ?
  earnBusy: false, // mutation en vol (suppression sérialisée)
  earnCopied: false,

  // --- visibilité et libellés ----------------------------------------------

  // L'onglet « Résultats » n'existe que pour une action : les fiches de résultats
  // n'ont pas de sens sur un ratio ou un indice.
  earnVisible() {
    return this.data?.kind_payload === "stock";
  },

  earnIsinHint() {
    return this.data?.identity?.isin || "";
  },

  earnIsinPlaceholder() {
    return this.earnIsinHint() || "12 caractères";
  },

  // La consigne est utilisable même sans site IR : elle demande alors à l'IA de
  // le proposer. Le badge ne cache rien, il informe.
  earnSourcesFilled() {
    return Boolean(this.earnSourcesSaved.ir_url || this.earnSourcesSaved.isin || this.earnSourcesSaved.lei);
  },

  earnSourceLabel(kind) {
    return SOURCE_LABELS[kind] || kind || "source";
  },

  earnSourceTitle(source) {
    const label = this.earnSourceLabel(source?.type);
    const date = source?.date ? ` — ${source.date}` : "";
    return `${label} : ${source?.title || ""}${date}`;
  },

  earnReportOpen(report) {
    return Boolean(this.earnOpen?.[report?.period]);
  },

  // --- chargement -----------------------------------------------------------

  resetEarnings() {
    this.earnTicker = null;
    this.earnLoaded = false;
    this.earnLoading = false;
    this.earnError = "";
    this.earnMsg = "";
    this.earnSources = blankSources();
    this.earnSourcesSaved = blankSources();
    this.earnReports = [];
    this.earnOpen = {};
    this.earnCopied = false;
  },

  async loadEarnings() {
    if (!this.earnVisible()) return;
    const ticker = this.data?.identity?.ticker;
    if (!ticker) return;
    if (this.earnTicker !== ticker) this.resetEarnings();
    this.earnLoading = true;
    this.earnError = "";
    try {
      const [sources, reports] = await Promise.all([
        api.earningsSources(ticker),
        api.earningsReports(ticker),
      ]);
      // Course inter-fiches : une réponse tardive du ticker précédent ne doit
      // jamais écraser l'état du ticker courant (sinon une suppression viserait
      // la mauvaise fiche, avec une période lue sur une autre société).
      if (!this._earnStillCurrent(ticker)) return;
      this.earnTicker = ticker;
      this.earnSourcesSaved = {
        ir_url: sources?.ir_url || "",
        isin: sources?.isin || "",
        lei: sources?.lei || "",
      };
      this.earnSources = { ...this.earnSourcesSaved };
      this.earnReports = Array.isArray(reports) ? reports : [];
    } catch (e) {
      // Une liste vide est la réponse normale d'un titre sans fiche ; toute
      // autre erreur reste visible, jamais avalée.
      if (!this._earnStillCurrent(ticker)) return;
      this.earnTicker = ticker;
      this.earnSourcesSaved = blankSources();
      this.earnSources = blankSources();
      this.earnReports = [];
      this.earnError = String(e?.message || e);
    } finally {
      // Le chargement courant seul éteint l'indicateur : une réponse périmée
      // laisserait sinon la fiche courante en « Chargement… ».
      if (this._earnStillCurrent(ticker)) {
        this.earnLoading = false;
        this.earnLoaded = true;
      }
    }
  },

  // Le ticker demandé est-il encore celui de la fiche affichée ?
  _earnStillCurrent(ticker) {
    return this.data?.identity?.ticker === ticker;
  },

  // --- sources de la société ------------------------------------------------

  async earnSaveSources(ev) {
    ev?.preventDefault?.();
    const ticker = this.data?.identity?.ticker;
    if (!ticker || this.earnSavingSources) return;
    this.earnSavingSources = true;
    this.earnError = "";
    this.earnMsg = "";
    // Un champ vidé doit EFFACER la valeur serveur : on envoie la chaîne vide,
    // que le service normalise en None (jamais `undefined`, qui vaudrait « ne
    // touche pas au champ » côté lecture du corps JSON).
    const payload = {
      ir_url: String(this.earnSources.ir_url || "").trim(),
      isin: String(this.earnSources.isin || "").trim(),
      lei: String(this.earnSources.lei || "").trim(),
    };
    try {
      const res = await api.saveEarningsSources(ticker, payload);
      // Même garde que le chargement : la réponse d'une ancienne fiche ne doit
      // pas repeupler le formulaire de la fiche courante.
      if (!this._earnStillCurrent(ticker)) return;
      if (!res.ok) {
        this.earnError = res.data?.detail || `Enregistrement impossible (${res.status})`;
        return;
      }
      this.earnSourcesSaved = {
        ir_url: res.data?.ir_url || "",
        isin: res.data?.isin || "",
        lei: res.data?.lei || "",
      };
      this.earnSources = { ...this.earnSourcesSaved };
      this.earnMsg = "Sources enregistrées.";
    } catch (e) {
      // Une panne réseau rejette la promesse : sans ce filet, le bouton
      // resterait désactivé et l'erreur invisible.
      this.earnError = String(e?.message || e);
    } finally {
      this.earnSavingSources = false;
    }
  },

  // --- consigne -------------------------------------------------------------

  async earnCopyPrompt() {
    const ticker = this.data?.identity?.ticker;
    if (!ticker) return;
    this.earnError = "";
    this.earnCopied = false;
    try {
      const payload = await api.earningsPrompt(ticker);
      if (!this._earnStillCurrent(ticker)) return;
      const text = payload?.prompt || "";
      if (!text) {
        this.earnError = "Consigne vide : impossible de la copier.";
        return;
      }
      // Le retour visuel ne s'affiche QUE si la copie a réellement abouti :
      // afficher « Consigne copiée » sur un presse-papiers refusé ferait perdre
      // la consigne sans le dire.
      const copied = await this.earnWriteClipboard(text);
      if (!this._earnStillCurrent(ticker)) return;
      if (!copied) {
        this.earnError = "Copie impossible : autorise le presse-papiers ou sélectionne le texte.";
        return;
      }
      this.earnCopied = true;
      setTimeout(() => {
        this.earnCopied = false;
      }, 2500);
    } catch (e) {
      this.earnError = String(e?.message || e);
    }
  },

  // Même procédé que `thesis.js::_writeClipboard` (presse-papiers moderne, repli
  // sur `execCommand` quand l'API est absente), mais avec un **résultat** : le
  // mixin reste testable seul et l'écran ne peut pas mentir sur une copie.
  earnWriteClipboard(text) {
    const fallback = () => {
      if (typeof document === "undefined") return false;
      const el = document.createElement("textarea");
      el.value = text;
      document.body.appendChild(el);
      el.select();
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch {
        ok = false;
      } finally {
        document.body.removeChild(el);
      }
      return ok;
    };
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      return navigator.clipboard.writeText(text).then(
        () => true,
        fallback,
      );
    }
    return Promise.resolve(fallback());
  },

  // --- historique -----------------------------------------------------------

  // Le markdown n'est rendu qu'au dépliage (une fiche peut être longue : rendre
  // toutes les publications à l'ouverture de la section coûterait cher pour un
  // contenu que personne ne lit).
  earnToggleReport(report) {
    if (!report?.period) return;
    const open = !this.earnReportOpen(report);
    if (open && !report.html) report.html = renderThesis(report.content || "").html;
    this.earnOpen = { ...this.earnOpen, [report.period]: open };
  },

  async earnDelete(report) {
    if (!report?.period || this.earnBusy) return;
    // Le ticker est CAPTURÉ et nommé dans la confirmation : la fiche supprimée
    // est celle qu'on croit lire, même si un chargement a changé la fiche entre
    // l'affichage et le geste.
    const ticker = this.data?.identity?.ticker;
    if (!ticker) return;
    const ok =
      typeof confirm === "function"
        ? confirm(`Supprimer la fiche ${report.period} de ${ticker} ?`)
        : true;
    if (!ok) return;
    this.earnBusy = true;
    this.earnError = "";
    this.earnMsg = "";
    try {
      const res = await api.deleteEarningsReport(ticker, report.period);
      if (!this._earnStillCurrent(ticker)) return;
      if (!res.ok && res.status !== 404) {
        this.earnError = res.data?.detail || `Suppression impossible (${res.status})`;
        return;
      }
      this.earnReports = this.earnReports.filter((r) => r.period !== report.period);
      this.earnMsg = "Fiche supprimée.";
    } catch (e) {
      this.earnError = String(e?.message || e);
    } finally {
      this.earnBusy = false;
    }
  },
};
