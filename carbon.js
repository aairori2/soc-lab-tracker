/* ══════════════════════════════════════
   CARBON RESULTS — stock conversion + rule-based QC
   Pure functions, no DOM. Loaded by index.html and tested with
   `node --test tests/carbon.test.js`.

   The same formulas and default limits live in qc/soc_qc.py so the
   app and the Python QC pipeline agree. Change both together.
══════════════════════════════════════ */
(function (root) {
  'use strict';

  // Fractions in protocol order. DOM carbon is entered in mg C/L (TOC analyzer);
  // every other fraction is % C by mass (combustion analyzer).
  const FRACTIONS = [
    { key: 'BULK',     label: 'Bulk soil', unit: '% C' },
    { key: 'FPOM',     label: 'FPOM',      unit: '% C' },
    { key: 'DOM',      label: 'DOM',       unit: 'mg C/L' },
    { key: 'OPOM',     label: 'OPOM',      unit: '% C' },
    { key: 'MAOM',     label: 'MAOM',      unit: '% C' },
  ];

  // Default QC limits. Plausible ranges are starting points for sandy
  // Nebraska soils; edit them for other soils.
  const LIMITS = {
    cRange: {
      BULK:     [0.1, 15],
      FPOM:     [2, 50],
      DOM:      [0.5, 200],   // mg C/L
      OPOM:     [0.05, 50],
      MAOM:     [0.1, 10],
    },
    bulkDensity: [0.9, 1.8],    // g/cm³
    maxRepCvPct: 10,            // replicate coefficient of variation
    massRecovery: [0.90, 1.05], // sum of solid fractions / soil mass
    carbonRecovery: [0.80, 1.10], // sum of fraction C / bulk C
  };

  /** "1.82, 1.79; 1.85" -> [1.82, 1.79, 1.85]. Blank or junk -> []. */
  function parseReps(value) {
    if (value === null || value === undefined) return [];
    if (Array.isArray(value)) return value.map(Number).filter(Number.isFinite);
    return String(value)
      .split(/[,;\s]+/)
      .filter(s => s !== '')
      .map(Number)
      .filter(Number.isFinite);
  }

  function toNum(v) {
    if (v === null || v === undefined || v === '') return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  function mean(xs) {
    return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null;
  }

  /** Sample standard deviation (n − 1). */
  function sd(xs) {
    if (xs.length < 2) return null;
    const m = mean(xs);
    return Math.sqrt(xs.reduce((a, x) => a + (x - m) ** 2, 0) / (xs.length - 1));
  }

  function cvPct(xs) {
    const m = mean(xs);
    const s = sd(xs);
    return s === null || !m ? null : (s / m) * 100;
  }

  /**
   * Carbon stock (Mg C/ha) from carbon content (g C/kg soil).
   * Mg/ha = g/kg × BD (g/cm³) × depth (cm) × 0.1 × (1 − coarse fragments)
   * Check: 1 % C (10 g/kg), BD 1.3, 30 cm -> 39 Mg C/ha.
   */
  function stockMgHa(cGkg, bulkDensity, depthCm, coarseFrag) {
    if (cGkg === null || !(bulkDensity > 0) || !(depthCm > 0)) return null;
    const cf = coarseFrag > 0 ? coarseFrag : 0;
    return cGkg * bulkDensity * depthCm * 0.1 * (1 - cf);
  }

  /**
   * Compute per-fraction carbon content and stock, plus rule-based flags.
   *
   * input = {
   *   totalSoilG,   // Part I exact soil mass (step 1, ≈20 g)
   *   subsampleG,   // Part II exact soil mass (step 8, ≈10 g of the Part I residue)
   *   bulkDensity, depthCm, coarseFrag (0–1, optional),
   *   domVolumeMl,
   *   massHints,    // optional { KEY: 'what to enter' } added to a missing-mass flag
   *   dryFpomMassG, // optional: dry FPOM mass weighed before it is combined with wet FPOM
   *   fractions: { BULK:{cReps}, FPOM:{massG,cReps}, DOM:{cReps},
   *                OPOM:{massG,cReps}, MAOM:{massG,cReps} }
   * }
   *
   * FPOM is one fraction: the dry (electrostatic, Part I) and wet
   * (flotation, Part II-A) separations are combined into one cup, weighed
   * once and analyzed once.
   *
   * Subsample correction: dry FPOM is removed from the whole Part I soil
   * (W), then a subsample (sub) of what is left goes on to Parts II–III.
   * So sub g of residue stands for sub × W / (W − dry FPOM) g of original soil.
   *
   * Combined FPOM basis: the dry part came from W, the wet part from the
   * subsample. If dryFpomMassG is given the share is exact:
   *   d / W + (M − d) / subEquiv.
   * Without it the share is M / W, which is exact when the whole Part I
   * residue goes on to Part II, and otherwise understates the wet part.
   * A note says so in that case.
   */
  function computeCarbon(input, limits) {
    const L = limits || LIMITS;
    const flags = [];
    const flag = (fraction, check, message, value) =>
      flags.push({ fraction, check, message, value: value === undefined ? null : value });

    const W = toNum(input.totalSoilG);
    const sub = toNum(input.subsampleG);
    const bd = toNum(input.bulkDensity);
    const depth = toNum(input.depthCm);
    const cf = toNum(input.coarseFrag) || 0;
    const domVol = toNum(input.domVolumeMl);
    const fr = input.fractions || {};
    const notes = [];

    // Sample-level inputs
    if (!(W > 0)) flag('SAMPLE', 'MISSING_OR_ZERO', 'Soil mass (Part I) is missing or zero.', W);
    if (!(sub > 0)) flag('SAMPLE', 'MISSING_OR_ZERO', 'Part II soil mass is missing or zero.', sub);
    if (!(bd > 0)) {
      flag('SAMPLE', 'MISSING_OR_ZERO', 'Bulk density is missing or zero, so no stock is calculated.', bd);
    } else if (bd < L.bulkDensity[0] || bd > L.bulkDensity[1]) {
      flag('SAMPLE', 'RANGE', `Bulk density ${bd} g/cm³ is outside ${L.bulkDensity[0]}–${L.bulkDensity[1]}. Check for a missing core segment or a data entry error.`, bd);
    }
    if (!(depth > 0)) flag('SAMPLE', 'MISSING_OR_ZERO', 'Depth is missing or zero, so no stock is calculated.', depth);

    const fpomMass = toNum(fr.FPOM && fr.FPOM.massG);
    let dryMass = toNum(input.dryFpomMassG);
    if (!(dryMass > 0) || (fpomMass > 0 && dryMass > fpomMass)) dryMass = null;
    // Original-soil mass that the Part II subsample stands for
    const subEquiv = W > 0 && sub > 0 && W > (dryMass || 0) ? (sub * W) / (W - (dryMass || 0)) : null;
    if (W > 0 && sub > 0 && dryMass === null && sub < 0.98 * W) {
      notes.push(`Part II used ${round(sub, 4)} g of the ${round(W, 4)} g Part I soil, so FPOM is shared over the Part I soil and the wet part is slightly understated. Enter the dry FPOM mass before combining for an exact share.`);
    }

    const out = {};
    FRACTIONS.forEach(({ key }) => {
      const f = fr[key] || {};
      const reps = parseReps(f.cReps);
      const cMean = mean(reps);
      const cv = cvPct(reps);
      const massG = toNum(f.massG);
      let proportion = null; // fraction mass per g original soil
      let cGkg = null;       // g C per kg original soil

      if (!reps.length) {
        flag(key, 'MISSING_OR_ZERO', `No carbon value entered for ${key}.`, null);
      } else if (reps.some(r => r <= 0)) {
        flag(key, 'MISSING_OR_ZERO', `A carbon replicate for ${key} is zero or negative.`, reps.join('; '));
      } else {
        const [lo, hi] = L.cRange[key];
        if (cMean < lo || cMean > hi) {
          flag(key, 'RANGE', `${key} mean carbon ${round(cMean, 3)} is outside ${lo}–${hi} (${key === 'DOM' ? 'mg C/L' : '% C'}).`, cMean);
        }
        if (cv !== null && cv > L.maxRepCvPct) {
          flag(key, 'REP_CV', `${key} replicates disagree: CV ${round(cv, 1)} % is above ${L.maxRepCvPct} %. Rerun or drop the outlier.`, cv);
        }
      }

      if (key === 'BULK') {
        proportion = 1;
        if (cMean !== null) cGkg = cMean * 10; // % C -> g C/kg
      } else if (key === 'DOM') {
        if (!(domVol > 0)) {
          flag('DOM', 'MISSING_OR_ZERO', 'DOM volume is missing or zero.', domVol);
        } else if (cMean !== null && subEquiv) {
          // mg C/L × L ÷ g soil = mg C/g = g C/kg
          cGkg = (cMean * domVol / 1000) / subEquiv;
        }
      } else {
        if (!(massG > 0)) {
          flag(key, 'MISSING_OR_ZERO', `Dry mass for ${key} is missing or zero.${input.massHints && input.massHints[key] ? ' ' + input.massHints[key] : ''}`, massG);
        } else if (key === 'FPOM') {
          if (W > 0 && dryMass !== null && subEquiv) proportion = dryMass / W + (massG - dryMass) / subEquiv;
          else if (W > 0) proportion = massG / W;
        } else if (subEquiv) {
          proportion = massG / subEquiv;
        }
        // % C of the fraction × fraction mass share = g C per kg SOIL,
        // not per kg fraction. Using % C of the fraction alone is the
        // mistake that makes MAOM look higher than bulk soil.
        if (cMean !== null && proportion !== null) cGkg = cMean * 10 * proportion;
      }

      out[key] = {
        n: reps.length,
        cMean,
        cvPct: cv,
        massG,
        proportion,
        cGkg,
        stockMgHa: stockMgHa(cGkg, bd, depth, cf),
      };
    });

    // Mass balance: solid fractions should add back to ~100 % of the soil
    const solid = ['FPOM', 'OPOM', 'MAOM'];
    let massRecovery = null;
    if (solid.every(k => out[k].proportion !== null)) {
      massRecovery = solid.reduce((a, k) => a + out[k].proportion, 0);
      const [lo, hi] = L.massRecovery;
      if (massRecovery < lo || massRecovery > hi) {
        flag('SAMPLE', 'MASS_RECOVERY', `Fraction masses add up to ${round(massRecovery * 100, 1)} % of the soil, outside ${lo * 100}–${hi * 100} %. Check cup tares and transfers.`, massRecovery);
      }
    }

    // Carbon balance: fractions should add back to ~bulk carbon
    const parts = ['FPOM', 'DOM', 'OPOM', 'MAOM'];
    let carbonRecovery = null;
    const bulkC = out.BULK.cGkg;
    if (bulkC > 0) {
      parts.forEach(k => {
        if (out[k].cGkg !== null && out[k].cGkg > bulkC) {
          flag(k, 'FRACTION_GT_BULK', `${k} holds ${round(out[k].cGkg, 2)} g C/kg soil, more than the bulk soil (${round(bulkC, 2)}). Check the fraction mass, and that % C of the fraction was converted to a per-kg-soil basis.`, out[k].cGkg);
        }
      });
      if (parts.every(k => out[k].cGkg !== null)) {
        carbonRecovery = parts.reduce((a, k) => a + out[k].cGkg, 0) / bulkC;
        const [lo, hi] = L.carbonRecovery;
        if (carbonRecovery < lo || carbonRecovery > hi) {
          flag('SAMPLE', 'C_RECOVERY', `Fractions add up to ${round(carbonRecovery * 100, 1)} % of bulk carbon, outside ${lo * 100}–${hi * 100} %.`, carbonRecovery);
        }
      }
    }

    return { fractions: out, massRecovery, carbonRecovery, flags, notes, subEquiv };
  }

  function round(x, d) {
    if (x === null || x === undefined || !Number.isFinite(x)) return x;
    const p = 10 ** d;
    return Math.round(x * p) / p;
  }

  const api = { FRACTIONS, LIMITS, parseReps, mean, sd, cvPct, stockMgHa, computeCarbon, round };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SOCCarbon = api;
})(typeof window !== 'undefined' ? window : globalThis);
