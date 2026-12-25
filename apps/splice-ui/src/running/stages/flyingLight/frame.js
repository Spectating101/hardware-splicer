// What the projector shows: the shader of the light's own screen page (app/stage.js), word for word where it matters, so the picture is bent here exactly as
// the app bends it. Only the test patterns are left out.
import * as T from 'three';
const FS = `precision highp float; varying vec2 q;
uniform vec3 O; uniform mat3 M; uniform float tr, tall, R, line, hc, low, gain, mixv, len, round_;
uniform vec4 W[4]; uniform vec2 WS[4]; uniform float on; uniform vec4 C; uniform vec2 Tn; uniform float zoom;
uniform vec3 spot; uniform sampler2D A, B; uniform float hasA, hasB; uniform vec2 shA, shB;
vec3 pic(sampler2D t, vec2 l, vec2 h){ vec2 a=l/h; vec2 e=smoothstep(vec2(1.),vec2(.985),abs(a)); return texture2D(t,vec2(.5+.5*a.x,.5-.5*a.y)).rgb*e.x*e.y; }
void main(){
  float u=q.x*.5, v=q.y*.5*tall; vec3 col=vec3(0.); float rad=length(vec2(u*4./3.,v)), edge=smoothstep(.5*R,.5*R*.965,rad);
  vec3 d=M*vec3(u/tr,(v+.5)*.75/tr,1.); float best=1e6, s=0.; vec3 P=vec3(0.);
  for(int i=0;i<4;i++){ float D=d.x*W[i].w-d.y*W[i].z; vec2 e=W[i].xy-O.xy; float t=(e.x*W[i].w-e.y*W[i].z)/D, k=(e.x*d.y-e.y*d.x)/D; if(t>0.&&t<best&&k>-.001&&k<WS[i].y+.001){ best=t; s=WS[i].x+k; } }
  float onC=0.; if(d.z>0.){ float t=(hc-O.z)/d.z; if(t<best){ best=t; onC=1.; } }
  vec2 l; float ok=0.;
  if(on==2.){ vec2 n=spot.xy; float t=(spot.z-dot(O.xy,n))/dot(d.xy,n); P=O+d*t; if(t>0.){ l=vec2(P.x*n.y-P.y*n.x,P.z-C.y); ok=1.; } }
  else { P=O+d*best; if(best<1e5){ if(on==0.&&onC==0.){ float ds=s-C.x; if(round_==1.) ds-=len*floor(ds/len+.5); l=vec2(ds,P.z-C.y); ok=1.; }
    if(on==1.&&onC==1.){ vec2 U=-normalize(C.xy), e=P.xy-C.xy; l=vec2(dot(e,vec2(-U.y,U.x)),dot(e,U)); ok=1.; } } }
  if(ok==1.){ l=vec2(l.x*Tn.x+l.y*Tn.y,-l.x*Tn.y+l.y*Tn.x); l/=zoom; if(hasA==1.) col+=pic(A,l,C.z*shA)*(1.-mixv); if(hasB==1.) col+=pic(B,l,C.z*shB)*mixv; }
  float safe=max(low,smoothstep(line,line+.03,P.z)); gl_FragColor=vec4(pow(max(col*edge*safe*gain,0.),vec3(1./2.2)),1.);
}`;
export function frameMaterial(room, line, hc) {
  const v = (x) => ({ value: x }); return new T.ShaderMaterial({ depthTest: false, depthWrite: false, vertexShader: 'varying vec2 q; void main(){ q=position.xy; gl_Position=vec4(position.xy,0.,1.); }', fragmentShader: FS, uniforms: { O: v(new T.Vector3()), M: v(new T.Matrix3()), tr: v(1.66), tall: v(1), R: v(1), line: v(line), hc: v(hc), low: v(0), gain: v(0), mixv: v(1), len: v(room.length), round_: v(1), W: v(room.walls.map((w) => new T.Vector4(...w.a, ...w.d))), WS: v(room.walls.map((w) => new T.Vector2(w.s, w.len))), on: v(0), C: v(new T.Vector4(0, 0, 1, 0)), Tn: v(new T.Vector2(1, 0)), zoom: v(1), spot: v(new T.Vector3()), A: v(null), B: v(null), hasA: v(0), hasB: v(0), shA: v(new T.Vector2(1, 1)), shB: v(new T.Vector2(1, 1)) } });
}
export function drawWords(text, ink) { const c = document.createElement('canvas'), g = c.getContext('2d'), F = '600 190px "Noto Serif CJK TC","Noto Serif","Liberation Serif",Georgia,serif'; g.font = F; const w = Math.min(2000, g.measureText(text).width + 90); c.width = w; c.height = 330; g.fillStyle = '#000'; g.fillRect(0, 0, c.width, c.height); g.font = F; g.fillStyle = ink; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(text, w / 2, 172, w - 60); return c; }
