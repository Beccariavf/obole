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

  // La section « these » n'existe que pour une action : les fiches de résultats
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
      this.earnTicker = ticker;
      this.earnSourcesSaved = blankSources();
      this.earnSources = blankSources();
      this.earnReports = [];
      this.earnError = String(e?.message || e);
    } finally {
      this.earnLoading = false;
      this.earnLoaded = true;
    }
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
    const res = await api.saveEarningsSources(ticker, payload);
    this.earnSavingSources = false;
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
  },

  // --- consigne -------------------------------------------------------------

  earnCopyPrompt() {
    const ticker = this.data?.identity?.ticker;
    if (!ticker) return;
    this.earnError = "";
    this.earnCopied = false;
    api.earningsPrompt(ticker).then(
      (payload) => {
        const text = payload?.prompt || "";
        if (!text) {
          this.earnError = "Consigne vide : impossible de la copier.";
          return;
        }
        this.earnWriteClipboard(text);
        this.earnCopied = true;
        setTimeout(() => {
          this.earnCopied = false;
        }, 2500);
      },
      (e) => {
        this.earnError = String(e?.message || e);
      },
    );
  },

  // Même procédé que `thesis.js::_writeClipboard` (presse-papiers moderne, repli
  // sur `execCommand` quand l'API est absente) — dupliqué ici pour que le mixin
  // reste testable seul, sans dépendre d'un autre domaine.
  earnWriteClipboard(text) {
    const fallback = () => {
      if (typeof document === "undefined") return;
      const el = document.createElement("textarea");
      el.value = text;
      document.body.appendChild(el);
      el.select();
      try {
        document.execCommand("copy");
      } finally {
        document.body.removeChild(el);
      }
    };
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).catch(fallback);
    } else {
      fallback();
    }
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
    const ok =
      typeof confirm === "function"
        ? confirm(`Supprimer la fiche ${report.period} ?`)
        : true;
    if (!ok) return;
    const ticker = this.data?.identity?.ticker;
    if (!ticker) return;
    this.earnBusy = true;
    this.earnError = "";
    this.earnMsg = "";
    const res = await api.deleteEarningsReport(ticker, report.period);
    this.earnBusy = false;
    if (!res.ok && res.status !== 404) {
      this.earnError = res.data?.detail || `Suppression impossible (${res.status})`;
      return;
    }
    this.earnReports = this.earnReports.filter((r) => r.period !== report.period);
    this.earnMsg = "Fiche supprimée.";
  },
};
