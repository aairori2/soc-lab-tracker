// Run with: node --test tests/carbon.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const C = require('../carbon.js');

// Worked example: a clean Sandhills sample (same numbers as S01 in
// qc/sample_data/results.csv, so the app and the Python pipeline agree).
function cleanSample() {
  return {
    totalSoilG: 20, subsampleG: 10, bulkDensity: 1.45, depthCm: 15, coarseFrag: 0,
    domVolumeMl: 100,
    fractions: {
      BULK:     { cReps: '0.90, 0.91, 0.89' },
      DRY_FPOM: { massG: 0.04, cReps: '30.0' },
      WET_FPOM: { massG: 0.12, cReps: '20.0' },
      DOM:      { cReps: '40' },
      OPOM:     { massG: 8.6,  cReps: '0.35' },
      MAOM:     { massG: 1.05, cReps: '2.10, 2.08, 2.12' },
    },
  };
}
const close = (a, b, tol = 1e-3) => assert.ok(Math.abs(a - b) < tol, `${a} vs ${b}`);
const checks = r => r.flags.map(f => `${f.fraction}:${f.check}`);

test('parseReps reads commas, semicolons and spaces', () => {
  assert.deepEqual(C.parseReps('1.82, 1.79;1.85  1.80'), [1.82, 1.79, 1.85, 1.80]);
  assert.deepEqual(C.parseReps(''), []);
  assert.deepEqual(C.parseReps(null), []);
});

test('stock formula: 1 % C, BD 1.3, 30 cm = 39 Mg C/ha', () => {
  close(C.stockMgHa(10, 1.3, 30, 0), 39);
  close(C.stockMgHa(10, 1.3, 30, 0.1), 35.1); // 10 % coarse fragments
  assert.equal(C.stockMgHa(10, 0, 30, 0), null);
});

test('clean sample converts to per-kg-soil carbon and stock with no flags', () => {
  const r = C.computeCarbon(cleanSample());
  const f = r.fractions;
  const subEquiv = 10 * 20 / (20 - 0.04);
  close(f.BULK.cGkg, 9.0);
  close(f.BULK.stockMgHa, 9.0 * 1.45 * 15 * 0.1); // 19.575
  close(f.DRY_FPOM.cGkg, 30 * 10 * (0.04 / 20));
  close(f.MAOM.cGkg, 2.10 * 10 * (1.05 / subEquiv));
  close(f.DOM.cGkg, (40 * 0.1) / subEquiv);
  close(r.carbonRecovery, 0.9554);
  close(r.massRecovery, 0.9770);
  assert.deepEqual(r.flags, []);
});

test('MAOM carbon is per kg soil, never % C of the fraction', () => {
  const f = C.computeCarbon(cleanSample()).fractions;
  // 2.1 % C of the fraction would read 21 g/kg; per kg soil it is ~2.2
  assert.ok(f.MAOM.cGkg < f.BULK.cGkg);
  close(f.MAOM.cGkg, 2.2006);
});

test('bulk density of 0 is flagged and no stock is calculated', () => {
  const s = cleanSample(); s.bulkDensity = 0;
  const r = C.computeCarbon(s);
  assert.ok(checks(r).includes('SAMPLE:MISSING_OR_ZERO'));
  assert.equal(r.fractions.BULK.stockMgHa, null);
});

test('low bulk density (missing core segment) is flagged as out of range', () => {
  const s = cleanSample(); s.bulkDensity = 0.82;
  assert.ok(checks(C.computeCarbon(s)).includes('SAMPLE:RANGE'));
});

test('one odd replicate trips the replicate CV flag', () => {
  const s = cleanSample(); s.fractions.BULK.cReps = '0.92, 0.89, 1.45';
  assert.ok(checks(C.computeCarbon(s)).includes('BULK:REP_CV'));
});

test('cup gross weight typed as fraction mass trips mass balance and fraction > bulk', () => {
  const s = cleanSample(); s.fractions.OPOM.massG = 60.52; // tare not subtracted
  const c = checks(C.computeCarbon(s));
  assert.ok(c.includes('SAMPLE:MASS_RECOVERY'));
  assert.ok(c.includes('OPOM:FRACTION_GT_BULK'));
  assert.ok(c.includes('SAMPLE:C_RECOVERY'));
});

test('missing carbon value is flagged', () => {
  const s = cleanSample(); s.fractions.MAOM.cReps = '';
  assert.ok(checks(C.computeCarbon(s)).includes('MAOM:MISSING_OR_ZERO'));
});
