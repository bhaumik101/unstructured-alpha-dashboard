// What every 3D scene here is made of: the palette, the glass, the floor and the treemap.
import { Color } from 'three';

export const ICE = new Color('#9fd8ff'), HEAT = new Color('#ff3d14'), GOLD = new Color('#ffc400'), FOG = new Color('#5d6b7a');
let __;
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const mix = (a, b, t) => a + (b - a) * t;
export const spring = (x) => (x >= 1 ? 1 : 1 - Math.exp(-6 * x) * Math.cos(7.5 * x));

export const GLASS = `
  uniform float uTime;
  vec3 studio(vec3 r){                       // two softboxes and a horizon, so the glass has something to reflect
    float a = smoothstep(.12,.0,abs(r.x*.8+r.z*.35-.42))*smoothstep(-.1,.5,r.y);
    float b = smoothstep(.07,.0,abs(r.x*.5-r.z*.7+.5))*smoothstep(-.3,.3,r.y)*.7;
    float h = smoothstep(.16,.0,abs(r.y))*.28;
    return vec3(1.,.98,.94)*(a+b)+vec3(.45,.7,1.)*h;
  }
  vec4 glass(vec3 n, vec3 v, vec3 tint, float edge, float lift, float up){
    float f = pow(1.-abs(dot(n,v)),2.4);
    vec3 c = tint*(.10+.26*lift+.55*f)+studio(reflect(-v,n))*(.22+.6*f);
    c += tint*edge*1.35 + vec3(1.)*edge*.22;
    float al = .13+.20*lift+.42*f+.75*edge+.10*up;
    return vec4(c, clamp(al,0.,.94));
  }`;

export const TOWER_V = `
  varying vec3 vN; varying vec3 vV; varying vec3 vP; uniform vec3 uSize;
  void main(){ vP=(position+.5)*uSize; vec4 w=modelMatrix*vec4(position,1.); vN=normalize(mat3(modelMatrix)*normal);
    vN=normalize(normal*sign(vec3(1.,modelMatrix[1][1],1.))); vV=normalize(cameraPosition-w.xyz); gl_Position=projectionMatrix*viewMatrix*w; }`;
export const TOWER_F = `
  ${GLASS}
  uniform vec3 uTint; uniform vec3 uSize; uniform float uFade; uniform float uHot; uniform float uHover;
  varying vec3 vN; varying vec3 vV; varying vec3 vP;
  void main(){
    vec3 d=min(vP,uSize-vP); float w=.022+.012*uHover;
    float x=smoothstep(w,0.,d.x), y=smoothstep(w,0.,d.y), z=smoothstep(w,0.,d.z);
    float edge=clamp(x*y+y*z+x*z,0.,1.);
    float lift=pow(1.-clamp(vP.y/max(uSize.y,.001),0.,1.),1.8);
    float rim=smoothstep(.16,0.,uSize.y-vP.y)*uHot;          // the broken top glows while it is losing
    vec4 g=glass(normalize(vN),vV,uTint,edge,lift,uHover);
    g.rgb+=uTint*rim*1.1+uTint*uHover*.22; g.a=clamp(g.a+rim*.4,0.,.95);
    gl_FragColor=vec4(g.rgb,g.a*uFade);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`;

export const FLOOR_F = `
  varying vec2 vUv; uniform vec3 uGlow; uniform float uHeat;
  void main(){ vec2 p=(vUv-.5)*vec2(22.,22.); float r=length(p*vec2(.62,1.));
    vec3 c=vec3(.012,.018,.03);
    c+=mix(vec3(.04,.10,.20),vec3(.30,.06,.015),uHeat)*exp(-r*r*.16)*1.15;
    vec2 g=abs(fract(p*1.25)-.5); float line=smoothstep(.485,.5,max(g.x,g.y)); c+=vec3(.16,.22,.30)*line*exp(-r*.55)*.55;
    float ring=smoothstep(.03,.0,abs(r-3.6)); float q=step(0.,p.x*p.y);
    c+=vec3(1.,.78,.0)*ring*.55*mix(.25,1.,q);
    float a=smoothstep(10.5,3.,length(p)); gl_FragColor=vec4(c,a);
    #include <colorspace_fragment>
  }`;

/** Squarified treemap: [{key, v}] into a w×d plate, footprints proportional to v. */
export function treemap(items, w, d) {
  const all = items.filter((i) => i.v > 0).sort((a, b) => b.v - a.v);
  const sum = all.reduce((a, i) => a + i.v, 0) || 1;
  const out = {}; let x = 0, z = 0, rw = w, rd = d;
  let q = all.map((i) => ({ k: i.key, a: (i.v / sum) * w * d }));
  const worst = (row, side) => { const s = row.reduce((a, r) => a + r.a, 0); return Math.max(...row.map((r) => Math.max((side * side * r.a) / (s * s), (s * s) / (side * side * r.a)))); };
  while (q.length) {
    const side = Math.min(rw, rd), row = [q[0]]; let n = 1;
    while (n < q.length && worst([...row, q[n]], side) <= worst(row, side)) row.push(q[n++]);
    const s = row.reduce((a, r) => a + r.a, 0), thick = s / side; let at = 0;
    for (const r of row) {
      const len = r.a / thick;
      out[r.k] = rw >= rd ? { x, z: z + at, w: thick, d: len } : { x: x + at, z, w: len, d: thick };
      at += len;
    }
    if (rw >= rd) { x += thick; rw -= thick; } else { z += thick; rd -= thick; }
    q = q.slice(n);
  }
  for (const r of Object.values(out)) { r.x += r.w / 2 - w / 2; r.z += r.d / 2 - d / 2; }
  return out;
}

