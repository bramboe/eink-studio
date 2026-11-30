// in:  Uint8ClampedArray RGBA, exactly 400*300*4 (resized)
// out: Uint8Array(30000)
const W = 400, H = 300;
const PAL = [[0,0,0],[255,255,255],[255,255,0],[255,0,0]];
const LW  = [0.299, 0.587, 0.114];                  // BT.601

function toPicPak(rgba) {
  // float work buffers (upright); error accumulates UNclamped
  const r = new Float32Array(W*H), g = new Float32Array(W*H), b = new Float32Array(W*H);
  for (let i = 0; i < W*H; i++) { r[i]=rgba[i*4]; g[i]=rgba[i*4+1]; b[i]=rgba[i*4+2]; }
  const code = new Uint8Array(W*H);
  const K = [[1,0],[2,0],[-1,1],[0,1],[1,1],[0,2]]; // Atkinson, 1/8 each

  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = y*W + x, R = r[i], G = g[i], B = b[i];
    let best = 0, bd = Infinity;
    for (let k = 0; k < 4; k++) {
      const dr=R-PAL[k][0], dg=G-PAL[k][1], db=B-PAL[k][2];
      const d = LW[0]*dr*dr + LW[1]*dg*dg + LW[2]*db*db;
      if (d < bd) { bd = d; best = k; }
    }
    code[i] = best;
    const eR=(R-PAL[best][0])/8, eG=(G-PAL[best][1])/8, eB=(B-PAL[best][2])/8;
    for (const [dx,dy] of K) {
      const nx=x+dx, ny=y+dy;
      if (nx>=0 && nx<W && ny>=0 && ny<H) { const j=ny*W+nx; r[j]+=eR; g[j]+=eG; b[j]+=eB; }
    }
  }

  // vertical flip + pack (2 bpp, MSB-first)
  const out = new Uint8Array(W*H/4);
  let o = 0;
  for (let y = H-1; y >= 0; y--) for (let x = 0; x < W; x += 4) {
    const base = y*W + x;
    out[o++] = (code[base]<<6)|(code[base+1]<<4)|(code[base+2]<<2)|code[base+3];
  }
  return out; // 30000 bytes
}

// --- golden generator (not part of the reference) ---
// Deterministic test charts; must match make_inputs() in test_render_golden.py.
function makeInputs() {
  const charts = {};
  const mk = (fn) => { const a = new Uint8ClampedArray(W*H*4); for (let y=0;y<H;y++) for (let x=0;x<W;x++){const i=(y*W+x)*4; const [R,G,B]=fn(x,y); a[i]=R;a[i+1]=G;a[i+2]=B;a[i+3]=255;} return a; };
  charts.grey_ramp = mk((x)=>{const v=Math.floor(x*255/(W-1)); return [v,v,v];});
  charts.green_ramp = mk((x)=>[0,Math.floor(x*255/(W-1)),0]);
  charts.rgb_gradient = mk((x,y)=>[Math.floor(x*255/(W-1)), Math.floor(y*255/(H-1)), (x*y)%256]);
  let s = 12345; const rnd = ()=>{ s = (s*48271) % 2147483647; return (s >> 8) & 255; };
  charts.lcg_noise = mk(()=>[rnd(),rnd(),rnd()]);
  charts.swatches = mk((x,y)=>{const p=[[0,0,0],[255,255,255],[255,255,0],[255,0,0],[0,128,0],[0,0,255],[128,128,128],[255,128,0]]; return p[(Math.floor(x/50)+8*Math.floor(y/150))%8];});
  return charts;
}
const crypto = require('crypto');
const out = {};
for (const [name, rgba] of Object.entries(makeInputs())) out[name] = crypto.createHash('sha256').update(toPicPak(rgba)).digest('hex');
console.log(JSON.stringify(out, null, 2));
