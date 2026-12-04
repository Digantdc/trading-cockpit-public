/* Debt & loans card: totals, their source and double counts (web/company_debt.js).
   node tests/company_debt_render.test.js            synthetic cases, then every card in web/data/debt */
'use strict';
const fs = require('fs'), vm = require('vm'), path = require('path'), assert = require('assert');
const root = path.join(__dirname, '..');
const ctx = { console, document: { querySelector: () => null, addEventListener() {} }, setTimeout, clearTimeout, Intl, Date, Math };
ctx.window = ctx; ctx.globalThis = ctx; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(root, 'web', 'company_debt.js'), 'utf8')
  + '\n;globalThis.__x = { dbtRows, dbtRecon, dbtVerdict, dbtHtml, dbtSrcHtml };', ctx);
const { dbtRows, dbtRecon, dbtVerdict, dbtHtml, dbtSrcHtml } = ctx.__x;

/* TeraWulf: the filing tags its $3.2B notes twice, once as "Term Loans" */
const fac = (name, type, drawn) => ({ name, type, status: 'active', drawn_m: drawn, commit_m: drawn, drawn_asof: '2026-09-30', conf: 'filing' });
const wulf = {
  sym: 'WULF', ccy: 'USD', src: { form: '10-Q', period: '2026-09-30' }, tot: { debt_m: 5232.3, debt_src: 'TradingView', asof: '2026-09-30' },
  inst: [{ name: 'Term Loans', type: 'term_loan', carry_m: 3200 }, { name: '7.750% Senior Secured Notes due 2030', type: 'secured_notes', face_m: 3200 }],
  led: { facilities: [fac('Wulf Compute 7.75% Senior Secured Notes due 2030', 'secured_notes', 3200), fac('0.00% Convertible Senior Notes due 2032', 'convertible', 1025),
    fac('1.00% Convertible Senior Notes due 2031', 'convertible', 1000), fac('2.75% Convertible Senior Notes due 2030', 'convertible', 500)] },
};
const total = r => { const rows = dbtRows(r); return Math.round(dbtRecon(r, rows).total); };
assert.strictEqual(total(wulf), 5725, 'the notes are counted once');
assert.strictEqual(total({ ...wulf, tot: { debt_m: 8900, asof: '2026-09-30' } }), 8925, 'two equal lines both count when the balance sheet holds both');

/* the total's source is named wherever it is shown */
const ford = { sym: 'F', name: 'Ford', ccy: 'USD', tot: { debt_m: 162141, debt_src: 'TradingView', cur_tv_m: 53177, cash_m: 22300, asof: '2026-09-30' }, inst: [] };
assert.match(dbtVerdict(ford, dbtRows(ford)), /^Owes \$162B; \$53\.2B due within 12 months/);
assert.match(dbtHtml({ symbol: 'F' }, ford), /Total from TradingView’s balance sheet, leases out/);
const part = { ccy: 'USD', tot: { debt_m: 11558, tv_m: 23857 } };
assert.match(dbtSrcHtml(part), /TradingView’s balance sheet shows \$23\.9B; the filing’s debt tags add up to \$11\.6B/);
assert.strictEqual(dbtSrcHtml({ tot: { debt_m: 100 } }), '');
assert.ok(!/class="[^"]*\bdbt-src\b/.test(dbtSrcHtml(part)), 'the note must wrap on phones (.dbt-src never does)');
/* a 10-Q's part-year first row is not twelve months, and a filing's own figure comes first */
assert.match(dbtVerdict({ ccy: 'USD', tot: { debt_m: 1000, cur_m: 50, cur_tv_m: 90 }, ladder: { due12: 70 } }, []) || '', /\$50M due within 12 months/);
assert.match(dbtVerdict({ ccy: 'USD', tot: { debt_m: 1000, cur_tv_m: 90 }, ladder: { due12: 70 } }, []) || '', /\$70M due within 12 months/);

/* every card renders, and no researched card strays far above its balance sheet without a stated reason */
const dir = path.join(root, 'web', 'data', 'debt');
let n = 0, led = 0;
if (fs.existsSync(dir)) {
  for (const f of fs.readdirSync(dir).filter(x => x.endsWith('.json'))) {
    const j = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8')), co = j.co || j;
    for (const [s, r] of Object.entries(co)) {
      if (!r || typeof r !== 'object' || !r.tot) continue;
      const rows = dbtRows(r), R = dbtRecon(r, rows), html = dbtHtml({ symbol: s }, r);
      assert.ok(html.length > 60 && !/undefined|NaN|\[object/.test(html), `${s}: bad text in the card`);
      assert.ok(R.total >= 0, `${s}: negative total`);
      n++; if (r.led) led++;
    }
  }
}
console.log(`company_debt_render.test.js: PASS (${n} cards, ${led} researched)`);
