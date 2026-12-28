function crossoverSchedule() {
  "use strict";
  const names = ["uniform_partial", "skew_cluster", "uniform_alternate",
                 "skew_alternate", "skew_partial", "uniform_cluster"];
  const arms = {M:"main", O:"off", F:"fence"};
  const modes = ["ids", "http"];
  // Each code gives layout, three consecutive workers, and four phase IDs.
  const rows = [
    "0OFM1023 2OMF3021 1MOF3210 4MOF2103 2FMO0123 5OFM3210 3OMF1032 0MFO2301 4FOM2301 1FOM1230 5MFO0132 3FMO0312",
    "1FMO3201 0FOM3120 2OFM0132 3OFM0321 0MOF0312 4FMO2130 5FOM1203 1OMF1203 3MFO1023 2MFO3012 4OMF2310 5MOF2031",
    "2MOF1203 1MFO2013 0FMO1032 5FMO2310 1OFM2031 3MOF3102 4MFO3120 2FOM0231 5OMF0123 0OMF3201 3FOM0312 4OFM1320"
  ].map(line => line.split(" ").map((s, i) => ({
    layout:names[+s[0]], mode:modes[i%2], order:s.slice(1,4), phase:s.slice(4)
  })));
  const rev = s => [...s].reverse().join("");
  const mate = row => [...row].reverse().map(r => ({
    ...r, order:rev(r.order), phase:rev(r.phase)
  }));
  const blocks = [...rows, mate(rows[1]), mate(rows[0]), mate(rows[2])];
  const study = [];
  function check(ok, msg) { if (!ok) throw Error(msg); }
  function balance(values, n, low, high=low) {
    const counts = new Map();
    for (const v of values) counts.set(v, (counts.get(v) || 0) + 1);
    check(counts.size === n && [...counts.values()].every(x => low <= x && x <= high),
          "unbalanced " + JSON.stringify([...counts]));
  }
  function phaseSlots(rs, low, high=low) {
    for (let s=0; s<4; ++s) balance(rs.map(r => r.phase[s]), 4, low, high);
  }
  const armEdges = [], apiEdges = [], layoutEdges = [];
  for (const [block, groups] of blocks.entries()) {
    check(groups.length === 12, "block width");
    balance(groups.map(r => r.mode + r.layout), 12, 1);
    phaseSlots(groups, 3);
    for (const mode of modes) {
      const rs = groups.filter(r => r.mode === mode);
      balance(rs.map(r => r.order), 6, 1);
      phaseSlots(rs, 1, 2);
      for (const degree of ["uniform","skew"]) {
        const order = suffix => rs.find(r => r.layout === degree + "_" + suffix).order;
        check(order("partial") === rev(order("cluster")), "accepted contrast");
      }
    }
    for (const layout of names) {
      const [a,b] = groups.filter(r => r.layout === layout);
      check(a.order === rev(b.order), "API mirror");
    }
    for (const [j,r] of groups.entries()) {
      check([...r.order].sort().join("") === "FMO", "arm names");
      check([...r.phase].sort().join("") === "0123", "phase names");
      if (j) {
        const p = groups[j-1];
        check(p.mode !== r.mode && p.layout !== r.layout, "adjacent groups");
        const a = p.order[2], b = r.order[0];
        apiEdges.push(p.mode + a + r.mode + b);
        layoutEdges.push(p.mode + p.layout + "/" + r.mode + r.layout);
      }
      for (const [position,letter] of [...r.order].entries()) {
        const {layout, mode} = r, arm = arms[letter];
        study.push({id:"b"+block+"-"+layout+"-"+mode+"-"+arm,
                    block, position, layout, mode, arm, phases:[...r.phase].map(Number)});
      }
    }
  }
  const all = blocks.flat();
  check(new Set(study.map(r => r.id)).size === 216, "unique worker IDs");
  for (let j=0; j<36; j++) {
    const slot = study.filter((_, i) => i % 36 === j);
    balance(slot.map(r => r.mode + r.arm), 6, 1);
  }
  for (const mode of modes) for (const layout of names) {
    const cell = all.filter(r => r.mode === mode && r.layout === layout);
    balance(cell.map(r => r.order), 6, 1);
    phaseSlots(cell, 1, 2);
    const adjacent = cell.filter(r => r.order[1] !== "M");
    phaseSlots(adjacent, 1);
    for (const sign of [-1,1]) {
      const led = cell.filter(r => Math.sign(r.order.indexOf("O") - r.order.indexOf("F")) === sign);
      balance(led.map(r => r.phase[0]), 3, 1);
    }
    for (const arm of Object.values(arms)) {
      const indices = study.map((r,i) => r.mode===mode && r.layout===layout && r.arm===arm ? i : -1)
                           .filter(i => i>=0);
      balance(indices.map(i => Math.floor(i % 36 / 6)), 6, 1);
      for (const half of [0,3]) balance(indices.slice(half,half+3).map(i=>i%3),3,1);
      check(indices.reduce((s,i)=>s+i,0) === 645, "mean launch position");
    }
    const phaseEdges = [];
    for (const r of cell) {
      const seq = r.phase.repeat(2);
      for (let j=1; j<8; j++) phaseEdges.push(seq.slice(j-1,j+1));
    }
    balance(phaseEdges,12,3,4);
    for (const e of new Set(phaseEdges)) {
      check(phaseEdges.filter(x=>x===e).length === phaseEdges.filter(x=>x===rev(e)).length,
            "phase predecessor direction");
    }
  }
  for (const order of new Set(all.map(r => r.order))) {
    const rows = all.filter(r => r.order===order);
    phaseSlots(rows,3);
    for (const mode of modes) phaseSlots(rows.filter(r=>r.mode===mode),1,2);
  }
  for (const [a,b] of [[0,4],[1,3],[2,5]]) {
    const same = JSON.stringify(mate(blocks[a])) === JSON.stringify(blocks[b]);
    check(same, "mirror pairing");
  }
  balance(layoutEdges,60,1,2);
  balance(apiEdges,18,3,4);
  const chain = all.map(r=>r.order).join("");
  for (let i=1; i<chain.length; i++) {
    if (i%3===0) check(all[i/3-1].layout!==all[i/3].layout, "layout across seam");
    armEdges.push(chain.slice(i-1,i+1));
  }
  for (const a of "MOF") for (const b of "MOF") {
    const edge = a+b, n = armEdges.filter(e=>e===edge).length;
    check(n === (a===b ? 6 : edge==="MO" ? 32 : 33), "full arm adjacency");
  }
  return study;
}

console.log(JSON.stringify(crossoverSchedule(), null, 2));
