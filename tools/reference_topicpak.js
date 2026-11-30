// Exact copy of toPicPak from reference/image-pipeline.md §7 (open-PicPak, MPL-2.0).
// Usage: node reference_topicpak.js in.rgb out.bin   (input = 400*300*3 RGB bytes)
const fs = require("fs");
const W = 400, H = 300;
const PAL = [[0,0,0],[255,255,255],[255,255,0],[255,0,0]];
const LW  = [0.299, 0.587, 0.114];

function toPicPak(rgba) {
  const r = new Float32Array(W*H), g = new Float32Array(W*H), b = new Float32Array(W*H);
  for (let i = 0; i < W*H; i++) { r[i]=rgba[i*4]; g[i]=rgba[i*4+1]; b[i]=rgba[i*4+2]; }
  const code = new Uint8Array(W*H);
  const K = [[1,0],[2,0],[-1,1],[0,1],[1,1],[0,2]];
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
  const out = new Uint8Array(W*H/4);
  let o = 0;
  for (let y = H-1; y >= 0; y--) for (let x = 0; x < W; x += 4) {
    const base = y*W + x;
    out[o++] = (code[base]<<6)|(code[base+1]<<4)|(code[base+2]<<2)|code[base+3];
  }
  return out;
}

const rgb = fs.readFileSync(process.argv[2]);
const rgba = new Uint8ClampedArray(W*H*4);
for (let i = 0; i < W*H; i++) { rgba[i*4]=rgb[i*3]; rgba[i*4+1]=rgb[i*3+1]; rgba[i*4+2]=rgb[i*3+2]; rgba[i*4+3]=255; }
fs.writeFileSync(process.argv[3], Buffer.from(toPicPak(rgba)));
