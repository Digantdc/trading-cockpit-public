/* markets — the flagship, one minute: Sung Jinwoo clears the Markets tab in three moves
   (Performance → Fundamentals → Leaderboard). Scenes from web/tutor_chars.js; `voice` lines are
   recorded by tutorials/build_voice.py (data-independent); `say` captions may carry live numbers. */
Tutor.register({
  id: 'markets',
  title: 'Markets in one minute',
  tagline: 'Performance → Fundamentals → Leaderboard',
  short: 'Markets',
  where: { tab: 'rotation', face: 'perf' },
  minutes: 1, level: 'beginner', group: 'cockpit', flagship: true, vibe: 'nebula', audio: 'markets', cinematic: true,
  cast: {
    A: { pick: ['KO', 'PEP', 'MCD'], label: 'Coca-Cola', emoji: '🥤', color: '#e63946' },
    B: { pick: ['PEP', 'KO', 'SBUX'], label: 'Pepsi', emoji: '🥫', color: '#2f6df6' }
  },
  chapters: [
    { id: 'quest', title: 'Quest', steps: [
      { system: { title: '[ SYSTEM ]', lines: ['DAILY QUEST · Read the Markets tab.', 'Target: two companies, three moves.', 'Reward: never read a stock table the same way.'] },
        voice: 'A new quest: the Markets tab. Two companies, three moves. Let us clear it.', say: 'DAILY QUEST · read the Markets tab in three moves', bg: 'nebula' },
      { intro: { think: ['A', 'B'] }, voice: 'Today’s gate: Coke versus Pepsi. Which business is really stronger? Three moves answer it.', say: 'Today’s gate: {A} vs {B}', bg: 'synth' }
    ] },
    { id: 'perf', title: '1 · Performance', steps: [
      { route: { tab: 'rotation', face: 'perf' }, dur: 1.2 },
      { spot: '#f-face-perf', click: true, voice: 'Move one: Performance. What the share price did: a week, a month, a year.', say: 'Performance = what the PRICE did' },
      { race: { roles: ['A', 'B'], field: 'r_6m', label: 'Six-month price path · indexed to 100' }, voice: 'The six-month race: each share price, indexed to one hundred. Whoever ends higher had the stronger run. The price, not the business.', say: 'Six months: {A} {A:path_6m} · {B} {B:path_6m}', bg: 'synth' }
    ] },
    { id: 'fund', title: '2 · Fundamentals', steps: [
      { spot: '#f-face-fund', click: true, voice: 'Move two: Fundamentals. Same companies, but the columns now describe the business: sales, profit, growth.', say: 'Fundamentals = the BUSINESS behind the price' },
      { slice: { roles: ['A', 'B'], field: 'f.op_margin', label: 'Operating margin · kept from every $1 of sales' }, voice: 'Operating margin: of every dollar of sales, the slice left after running the whole company.', say: '{A}: {A:f.op_margin} · {B}: {B:f.op_margin} of every $1', bg: 'lava' },
      { tags: { roles: ['A', 'B'], field: 'f.fwd_pe', label: 'Price / earnings ratio · years of profit in the price', unit: 'years of profit' }, voice: 'Price to earnings ratio: how many years of profit you pay for one share. Lower looks cheaper; higher expects growth.', say: 'Price / earnings ratio · {A}: {A:f.fwd_pe} · {B}: {B:f.fwd_pe} years of profit', bg: 'nebula' }
    ] },
    { id: 'lead', title: '3 · Leaderboard', steps: [
      { spot: '#f-rotlead', click: true, voice: 'Move three: the Leaderboard. The table flips to sectors: where money is rotating in. Click one to filter.', say: 'Leaderboard = sectors ranked · where money rotates in' },
      { podium: { field: 'r_1m', region: 'United States', label: 'US sectors this month · cap-weighted return' }, voice: 'Every US sector, ranked by this month\u2019s return. The top three are where money is rotating in.', say: 'US sectors ranked · this month', bg: 'aurora' }
    ] },
    { id: 'done', title: 'Quest complete', steps: [
      { stage: { with: ['A', 'B'] }, voice: 'Price. Business. Money. Quest complete.', say: 'Price · Business · Money', bg: 'synth' },
      { end: { title: 'Quest complete', recap: ['Performance: what the price did', 'Fundamentals: what the business earns', 'Leaderboard: where money rotates in'] }, dur: 6 }
    ] }
  ]
});
