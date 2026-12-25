// One way of lighting for everything in the room, so that wall, floor, brass and guests all see the same picture of light.
// Room axes: x to the front wall, y to the left, z up; metres. three.js: (x, z, -y).
import * as T from 'three';
export const NL = 9;
export const U = { // shared by every surface
  uO: { value: new T.Vector3() }, uM: { value: new T.Matrix3() }, uTr: { value: 1.66 }, uFrame: { value: null }, uDepth: { value: null }, uLamp: { value: 1 }, uLm: { value: 2430 }, uK: { value: .0021 },
  uL: { value: Array.from({ length: NL }, () => new T.Vector4(0, 0, -9, 1)) }, uLC: { value: Array.from({ length: NL }, () => new T.Vector3()) }, uBox: { value: [new T.Vector3(-5, -3, 0), new T.Vector3(3, 3, 3.2)] }, uT: { value: 0 }, uJ: { value: new T.Vector2() },
};
export const COMMON = `
uniform vec3 uO; uniform mat3 uM; uniform float uTr,uLamp,uLm,uK,uT; uniform sampler2D uFrame,uDepth; uniform vec4 uL[${NL}]; uniform vec3 uLC[${NL}]; uniform vec3 uBox[2]; uniform vec2 uJ;
float h1(vec2 p){ return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453); }
float ign(vec2 p){ return fract(52.9829189*fract(dot(p,vec2(.06711056,.00583715)))); }
float n2(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f); return mix(mix(h1(i),h1(i+vec2(1,0)),f.x),mix(h1(i+vec2(0,1)),h1(i+vec2(1,1)),f.x),f.y); }
float n3(vec3 p){ float z=floor(p.z),f=fract(p.z); f=f*f*(3.-2.*f); return mix(n2(p.xy+z*17.3),n2(p.xy+(z+1.)*17.3),f); }
/* a point of the room, seen from the lens in the glass: where in the picture it lies, and how far along */
vec3 into(vec3 P){ vec3 d=(P-uO)*uM; return d.z>.01?vec3(d.x/d.z*uTr,d.y/d.z*uTr/.75-.5,d.z):vec3(9.,9.,-1.); }
vec3 pic(vec2 q,float lod){ float r=length(vec2(q.x*4./3.,q.y)); if(r>.5) return vec3(0.); vec3 c=textureLod(uFrame,q+.5,lod).rgb; return pow(c,vec3(2.2)); }
float shade_(vec3 q){ vec2 a=q.xy+.5; float s=0.; for(int i=0;i<4;i++){ vec2 o=vec2(float(i&1)-.5,float(i>>1)-.5)*.0028; float z=texture2D(uDepth,a+o).r; s+=step(q.z,z+.06); } return s*.25; }
/* light of the projector on a surface at P with normal N */
vec3 thrown(vec3 P,vec3 N,float lod,bool sh){ if(uLamp<=0.) return vec3(0.); vec3 q=into(P); if(q.z<0.) return vec3(0.); vec3 c=pic(q.xy,lod); if(c.r+c.g+c.b<=0.) return c; vec3 w=P-uO; float l=length(w), cs=max(0.,-dot(N,w)/l), s=q.z, k=l/s; float E=uLm*uTr*uTr/.75*cs/(s*s*k*k*k); if(sh) E*=shade_(q); return c*E*uK*uLamp; }
/* the small lights of the room */
vec3 small(vec3 P,vec3 N){ vec3 s=vec3(0.); for(int i=0;i<${NL};i++){ vec3 d=uL[i].xyz-P; float q=dot(d,d); float w=max(0.,dot(N,d)/sqrt(q)*.82+.18); s+=uLC[i]*w/(q+uL[i].w); } return s; }
vec3 paint_(vec3 N,vec3 P){ return N.z<-.5?vec3(.50,.45,.41):N.z>.5?vec3(.06,.04,.03):P.z<.95?vec3(.42,.37,.34):vec3(.47,.41,.38); }
/* what a ray meets on the walls of the room, already lit */
vec3 seen(vec3 P,vec3 R,float lod){ vec3 inv=1./(R+vec3(1e-6)); vec3 a=(uBox[0]-P)*inv,b=(uBox[1]-P)*inv,m=max(a,b); float t=min(m.x,min(m.y,m.z)); vec3 Q=P+R*t, N=t==m.x?vec3(-sign(R.x),0.,0.):t==m.y?vec3(0.,-sign(R.y),0.):vec3(0.,0.,-sign(R.z)); vec3 A=paint_(N,Q); vec3 c=A*(small(Q,N)+thrown(Q,N,lod,false)); for(int i=0;i<${NL};i++){ vec3 d=uL[i].xyz-P; float f=dot(normalize(d),R); c+=uLC[i]*.35*smoothstep(.9992,.9999,f); } return c; }
`;
/** Without a graphics card: the small lights are worked out per corner, nothing is mirrored, tones are made in the surface itself. */
export const MODE = { soft: false };
export const TONE = 'vec3 tone(vec3 c){ return pow(clamp(1.-exp(-1.15*c),0.,1.),vec3(1./2.2)); }';
const VSOFT = () => `attribute vec3 color; varying vec3 vP,vN,vC,vL; varying vec2 vU; uniform float uHasC; ${COMMON.replace('uniform sampler2D uFrame,uDepth;', 'uniform sampler2D uFrame,uDepth;')} void main(){ vec4 w=modelMatrix*vec4(position,1.); vP=vec3(w.x,-w.z,w.y); vec3 n=mat3(modelMatrix)*normal; vN=normalize(vec3(n.x,-n.z,n.y)); vec3 V=vP-vec3(cameraPosition.x,-cameraPosition.z,cameraPosition.y); vec3 N=dot(vN,V)>0.?-vN:vN; vL=small(vP,N); vU=uv; vC=uHasC>.5?color:vec3(1.); gl_Position=projectionMatrix*viewMatrix*w; }`;
const VS = 'attribute vec3 color; varying vec3 vP,vN,vC; varying vec2 vU; uniform float uHasC; void main(){ vec4 w=modelMatrix*vec4(position,1.); vP=vec3(w.x,-w.z,w.y); vec3 n=mat3(modelMatrix)*normal; vN=vec3(n.x,-n.z,n.y); vU=uv; vC=uHasC>.5?color:vec3(1.); gl_Position=projectionMatrix*viewMatrix*w; }';
/** A surface. metal: 0 to 1, gloss: 0 dull to 1 mirror. extra: GLSL that may change A (colour), N, rough, metal, E (own light). */
export function surface(o = {}) { return MODE.soft ? plain(o) : rich(o); }
function plain({ color = 0xffffff, metal = 0, side = T.DoubleSide, extra = '' } = {}) {
  const own = extra.match(/E\+?=[^;]*;/)?.[0] ?? '', c = new T.Color(color); if (metal) c.multiplyScalar(.6);
  return new T.ShaderMaterial({ side, uniforms: { ...U, uA: { value: c }, uHasC: { value: 0 } }, vertexShader: VSOFT(), fragmentShader: `varying vec3 vP,vN,vL; uniform vec3 uA; ${COMMON} ${TONE} void main(){ vec3 P=vP,N=normalize(vN),V=P-vec3(cameraPosition.x,-cameraPosition.z,cameraPosition.y); if(dot(N,V)>0.) N=-N; vec3 E=vec3(0.); ${own} gl_FragColor=vec4(tone(uA*(vL+thrown(P,N,0.,false))+E),1.); }` });
}
function rich({ color = 0xffffff, metal = 0, gloss = .2, map = null, extra = '', vertexColors = false, side = T.DoubleSide, uniforms = {}, transparent = false, blur = 0 } = {}) {
  return new T.ShaderMaterial({ side, transparent, uniforms: { ...U, ...uniforms, uA: { value: new T.Color(color) }, uMetal: { value: metal }, uGloss: { value: gloss }, map: { value: map }, uHasC: { value: +vertexColors } }, vertexShader: VS,
    fragmentShader: `varying vec3 vP,vN,vC; varying vec2 vU; uniform vec3 uA; uniform float uMetal,uGloss; uniform sampler2D map; ${COMMON} ${Object.keys(uniforms).map((k) => `uniform float ${k};`).join('')}
    void main(){ vec3 P=vP, N=normalize(vN), V=normalize(P-vec3(cameraPosition.x,-cameraPosition.z,cameraPosition.y)); if(dot(N,V)>0.) N=-N; vec3 A=uA*vC; ${map ? 'A*=pow(texture2D(map,vU).rgb,vec3(2.2));' : ''} float gloss=uGloss, metal=uMetal; vec3 E=vec3(0.); ${blur ? '{ /* out of focus: the edge thins away, more so close to the eye */ float far=length(P-vec3(cameraPosition.x,-cameraPosition.z,cameraPosition.y)); float w=clamp(1.5/far,.12,.85); float a=smoothstep(0.,w,abs(dot(normalize(vN),V))); if(a<ign(gl_FragCoord.xy+uJ*61.)) discard; }' : ''} ${extra}
      vec3 dif=small(P,N)+thrown(P,N,0.,true); float c=1.-max(0.,-dot(N,V)), fr=pow(c,5.); vec3 f0=mix(vec3(.04),A,metal), F=f0+(1.-f0)*fr*gloss; vec3 col=A*(1.-metal)*dif+E;
      if(gloss>.02){ float j=ign(gl_FragCoord.xy+uJ*61.), k=6.2832*ign(gl_FragCoord.yx+uJ*37.+19.); float rough=(1.-gloss); vec3 r=reflect(V,N); vec3 t=normalize(cross(r,abs(r.z)<.9?vec3(0,0,1):vec3(1,0,0))), b=cross(r,t); r=normalize(r+(t*cos(k)+b*sin(k))*sqrt(j)*rough*rough*.9); if(dot(r,N)<0.) r=reflect(r,N); col+=F*min(seen(P,r,rough*5.),vec3(6.))*mix(gloss,1.,metal); }
      gl_FragColor=vec4(col,1.); }` });
}
