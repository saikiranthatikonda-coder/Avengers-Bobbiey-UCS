/* PLANET · the real Earth behind 3D GLOBE and ORBITAL in the Global Activity Map.
   The graphics card draws it on one screen-sized triangle (WebGL2): no 3D library and no model to build, so it
   appears at once and never freezes the page.
   What is real: NASA Blue Marble (day side, archival composite), NASA Black Marble (city lights, 2016), the sun's
   position (computed), EUMETSAT's world cloud picture (infrared, new every 3 h, its capture time is reported) and
   NOAA's aurora forecast. The stars are decoration; the Milky Way band sits where it really is.
   Pictures come straight from NASA / EUMETSAT and are kept in this browser, so the next start needs no network.
   window.Planet.create(host, options) -> controller (see the end). Nothing here knows about events or layers. */
(function () {
  "use strict";
  const RAD = Math.PI / 180, FOV = 34, T = Math.tan(FOV / 2 * RAD);
  const GIBS = "https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/";
  const DAY = (z, r, c) => `${GIBS}BlueMarble_ShadedRelief_Bathymetry/default/500m/${z}/${r}/${c}.jpeg`;
  const NIGHT = (z, r, c) => `${GIBS}VIIRS_Black_Marble/default/2016-01-01/500m/${z}/${r}/${c}.png`;
  const EUM = "https://view.eumetsat.int/geoserver/";
  const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
  const wrap = l => ((l + 540) % 360 + 360) % 360 - 180;
  const vec = (lat, lon, r) => { const a = lat * RAD, o = lon * RAD, c = Math.cos(a) * (r || 1); return [c * Math.sin(o), Math.sin(a) * (r || 1), c * Math.cos(o)]; };
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

  // ───────── where the sun and the Milky Way are (computed, no network)
  function gmst(t) { return (280.46061837 + 360.98564736629 * (t / 86400 + 2440587.5 - 2451545.0)) % 360; }
  function sunAt(t) {
    const n = t / 86400 + 2440587.5 - 2451545.0, g = (357.528 + 0.9856003 * n) * RAD;
    const lam = (280.46 + 0.9856474 * n + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * RAD, eps = (23.439 - 4e-7 * n) * RAD;
    const ra = Math.atan2(Math.cos(eps) * Math.sin(lam), Math.cos(lam)) / RAD;
    return { lat: Math.asin(Math.sin(eps) * Math.sin(lam)) / RAD, lon: wrap(ra - gmst(t)) };
  }

  // ───────── shaders
  const VS = `#version 300 es
out vec2 p;void main(){vec2 a=vec2((gl_VertexID<<1)&2,gl_VertexID&2);p=a*2.-1.;gl_Position=vec4(p,0.,1.);}`;
  const FS = `#version 300 es
precision highp float;
in vec2 p;out vec4 o;
uniform vec3 P,R,U,F,S,A,Gp,Gc,Q;uniform vec2 V;
uniform float px,time,mDay,mNight,mCloud,mLine,mAur,mGrid,real;
uniform sampler2D tBase,tDay,tNight,tCloud,tLine,tAur,tNoise;
const float PI=3.14159265;
float h1(vec3 q){q=fract(q*.1031);q+=dot(q,q.zyx+31.32);return fract((q.x+q.y)*q.z);}
vec3 h3(vec3 q){q=fract(q*vec3(.1031,.1030,.0973));q+=dot(q,q.yxz+33.33);return fract((q.xxy+q.yxx)*q.zyx);}
float N(vec2 x){vec2 i=floor(x),f=x-i;f=f*f*(3.-2.*f);return textureLod(tNoise,(i+f+.5)/256.,0.).r;}
vec3 star(vec3 d,float n,float keep,float gain){vec3 c=floor(d*n),h=h3(c),s=normalize(c+.3+.4*h)*n;if(any(notEqual(floor(s),c))||h1(c+3.7)>keep)return vec3(0);
 float r=length(cross(d,s/n))/px,k=h.z;return mix(vec3(.64,.78,1.),vec3(1.,.84,.66),h.y)*exp(-r*r*mix(2.1,.75,k*k*k*k))*(pow(k,14.)*3.4+pow(k,3.)*.30+.03)*gain;}
vec2 geo(vec3 n){return vec2(atan(n.x,n.z)/(2.*PI)+.5,.5-asin(clamp(n.y,-1.,1.))/PI);}
float puff(float x){return smoothstep(.34,.90,x);}
void main(){
 vec3 d=normalize(F+p.x*V.x*R+p.y*V.y*U);
 float b=dot(P,d),m2=dot(P,P)-b*b,m=sqrt(max(m2,0.)),far=max(-b,.0001);
 float cover=b<0.?clamp((1.-m)/(px*far)+.5,0.,1.):0.;
 vec3 q=normalize(P+d*far),n=normalize(P+d*(far-sqrt(max(1.-m2,0.))));          // nearest point of a passing ray · the point that is hit
 vec2 uv=geo(n),dx=dFdx(uv),dy=dFdy(uv);dx.x=fract(dx.x+.5)-.5;dy.x=fract(dy.x+.5)-.5;       // no seam at 180 degrees
 vec3 sky=vec3(0),col=vec3(0);
 float sd=max(dot(d,S),0.),sunny=Q.z;
 if(cover<1.){
  float g=dot(d,Gp),gc=dot(d,Gc),ga=atan(dot(d,cross(Gp,Gc)),gc);vec2 gu=vec2(ga,g);gc=.5+.5*gc;
  float cloudy=N(gu*vec2(7.,13.))*.55+N(gu*vec2(17.,34.)+9.)*.3+N(gu*vec2(41.,83.)+31.)*.15,wide=.045+.05*gc*gc;
  float band=exp(-g*g/wide/wide*.5)*(.25+.75*gc*gc),lane=1.-.75*exp(-pow((g+.03*(cloudy-.5))/.028,2.))*smoothstep(.35,.7,cloudy)*gc;
  sky=star(d,30.,.30,1.)+star(d,71.,.20+.5*band,.42);
  sky+=band*lane*(.35+1.1*cloudy)*mix(vec3(.030,.040,.070),vec3(.085,.068,.058),gc);
  sky+=(pow(sd,14000.)*26.+pow(sd,2200.)*1.4)*vec3(1.,.96,.90);
  if(b<0.){
   float h=max(m-1.,0.),l=dot(q,S),lit=mix(1.,smoothstep(-.26,.42,l),real),back=1.+5.*pow(sd,9.)*sunny,thin=exp(-h*74.),haze=exp(-h*15.);
   vec3 tone=mix(vec3(1.,.50,.24),vec3(.24,.56,1.),mix(1.,smoothstep(-.12,.24,l),real));
   sky=sky*(1.-thin*.85)+tone*(thin*1.0+haze*.13)*lit*back+A*(thin*.22+haze*.045)*(1.-lit*.8);
   float a=texture(tAur,geo(q)).r*mAur,k=(h-.017)/.013;vec2 gq=geo(q);
   sky+=vec3(.12,1.,.52)*a*exp(-k*k)*(1.-smoothstep(-.10,.24,l)*real)*(.45+.75*N(vec2(gq.x*256.+time*.25,time*.1)));
  }
 }
 if(cover>0.){
  float l=dot(n,S),v=max(dot(n,-d),0.),lum=mix(1.,smoothstep(-.09,.15,l)*(.32+.82*max(l,0.)),real),dark=(1.-smoothstep(-.17,.02,l))*real;
  vec3 plain=textureGrad(tBase,uv,dx,dy).rgb,land=pow(mix(plain,textureGrad(tDay,uv,dx,dy).rgb,mDay),vec3(2.1));
  float water=(1.-smoothstep(.18,.36,plain.g))*mDay,grey=dot(land,vec3(.3,.6,.1));
  land=max(mix(vec3(grey),land,mix(1.16,.86,water)),0.)*mix(vec3(1.06,1.,.95),vec3(.50,.70,.74),water);
  vec3 sun=mix(vec3(1.),mix(vec3(1.32,.60,.30),vec3(1.),smoothstep(-.03,.25,l)),real);
  col=land*(sun*lum*1.42+.006)+land*vec3(.25,.5,1.)*dark*mix(.55,.09,mDay);
  vec3 nc=normalize(P+d*(far-sqrt(max(1.0121-m2,0.))));
  float cl=puff(textureGrad(tCloud,geo(nc),dx,dy).r)*mCloud,up=puff(textureGrad(tCloud,geo(normalize(nc+S*.010)),dx,dy).r)*mCloud,shade=puff(textureGrad(tCloud,geo(normalize(n+S*.018)),dx,dy).r)*mCloud;
  float hn=max(dot(n,normalize(S-d)),0.);
  col*=1.-.45*shade*(1.-dark);
  col+=vec3(1.,.88,.68)*water*(pow(hn,420.)*.34+pow(hn,60.)*.085+pow(hn,12.)*.026)*smoothstep(0.,.2,l)*real*(1.-cl);
  float nt=textureGrad(tNight,uv,dx,dy).r,bloom=textureGrad(tNight,uv,dx*7.,dy*7.).r;nt=max(nt-.15,0.)/.85;bloom=max(bloom-.17,0.)/.83;
  col+=(vec3(1.,.74,.42)*(pow(nt,1.25)*3.6)+vec3(1.,.55,.20)*pow(bloom,1.3)*1.5)*dark*mNight*(1.-.6*cl);
  col=mix(col,vec3(.95,.975,1.)*(sun*lum*(.86+1.1*(cl-up))+.010*dark),cl*.88);
  float line=textureGrad(tLine,uv,dx,dy).r*mLine;
  col=mix(col,A*A*(1.-.35*lum),line*(.30+.30*dark));
  vec2 fw=max(vec2(length(vec2(dx.x,dy.x))*24.,length(vec2(dx.y,dy.y))*12.),1e-5),gg=abs(fract(uv*vec2(24.,12.)-.5)-.5)/fw;
  col+=A*A*(1.-min(min(gg.x,gg.y),1.))*mGrid*smoothstep(0.,.3,v);
  float a=texture(tAur,uv).r*mAur*(1.-smoothstep(-.14,.10,l)*real);
  if(a>.004){float ray=N(vec2(uv.x*211.+time*.16,uv.y*46.-time*.05))*.55+N(vec2(uv.x*977.-time*.21,uv.y*90.))*.45;col+=mix(vec3(.05,.85,.44),vec3(.10,.62,.66),smoothstep(.0,.5,1.-a))*a*(.10+.62*ray*ray);}
  float f=1.-v,sunside=mix(1.,smoothstep(-.24,.34,l),real),back=1.+4.*pow(sd,9.)*sunny;
  vec3 tone=mix(vec3(1.,.52,.28),vec3(.22,.52,1.),mix(1.,smoothstep(-.12,.24,l),real));
  col=mix(col,vec3(.28,.54,.95)*lum,.03+.15*f*f);
  col+=tone*pow(f,3.7)*.92*sunside*back+A*pow(f,5.)*.22*(1.-sunside);
 }
 vec3 c=mix(sky,col,cover);
 if(sunny>0.){vec2 e=(p-Q.xy)*vec2(V.x/V.y,1.);
  c+=sunny*(vec3(1.,.88,.70)*pow(sd,520.)*.60+vec3(1.,.66,.36)*pow(sd,90.)*.070+vec3(1.,.55,.28)*pow(sd,14.)*.0045+vec3(.62,.80,1.)*(exp(-abs(e.y)*85.)*exp(-abs(e.x)*1.7)*.26+exp(-abs(e.x)*110.)*exp(-abs(e.y)*7.)*.12));}
 c=pow(1.-exp(-c*1.6),vec3(1./2.2));
 o=vec4(c+(h1(vec3(gl_FragCoord.xy,3.))-.5)/200.,1.);
}`;
  const CAM = `uniform vec3 P,R,U,F;uniform vec2 V;
float hidden(vec3 q){vec3 d=q-P;float L=length(d);d/=L;float b=dot(P,d),h=b*b-dot(P,P)+1.;return h>0.&&-b-sqrt(max(h,0.))<L-.003?1.:0.;}
vec4 clip(vec3 q){vec3 d=q-P;return vec4(dot(d,R)/V.x,dot(d,U)/V.y,0.,dot(d,F));}`;
  const PVS = `#version 300 es
precision highp float;layout(location=0) in vec3 q;layout(location=1) in vec4 c;layout(location=2) in vec2 s;
${CAM}uniform float dpr,time,grow;out vec4 vc;out float ph;
void main(){vec4 k=clip(q);vec3 e=normalize(P-q);float low=length(q)<1.04?smoothstep(.0,.22,dot(normalize(q),e)):1.;
 vc=c;ph=s.y;gl_PointSize=s.x*dpr*grow;gl_Position=hidden(q)>.5||k.w<=.01||low<=.01||s.x<=0.?vec4(2.,2.,2.,1.):k;}`;
  // c.a = the shape: 0 dot · 1 diamond · 2 triangle · 3 square · 4 ring · 5 spreading ring (alarm) · 6 soft spark
  const PFS = `#version 300 es
precision highp float;in vec4 vc;in float ph;uniform float time,still;out vec4 o;
void main(){vec2 u=gl_PointCoord*2.-1.;float r=length(u),w=fwidth(r)*1.2,k=vc.a+.5,d,a=0.,halo=0.;vec3 c=vc.rgb;
 if(k<1.)d=r-.46;else if(k<2.)d=(abs(u.x)+abs(u.y))-.60;else if(k<3.)d=max(abs(u.x)*.87-u.y*.5,u.y)-.36;else if(k<4.)d=max(abs(u.x),abs(u.y))-.40;else if(k<5.)d=abs(r-.46)-.13;
 else if(k<6.){float t=still>.5?.7:fract(time*.42+ph);a=smoothstep(w*2.+.03,0.,abs(r-t*.94))*(1.-t);o=vec4(c*a,a*.4);return;}
 else{a=exp(-r*r*7.);o=vec4(c*a*1.25,a*.25);return;}
 a=1.-smoothstep(-w,w,d);float rim=1.-smoothstep(-w,w,d-.13);halo=exp(-r*r*3.4)*.5*(1.-r);
 vec3 core=mix(c,vec3(1.),.22*(1.-r));o=vec4(core*a+c*max(halo,0.),max(a,rim*.62));}`;
  const SVS = `#version 300 es
precision highp float;layout(location=0) in vec3 a;layout(location=1) in vec3 b;layout(location=2) in vec4 ca;layout(location=3) in vec4 cb;layout(location=4) in float w;
${CAM}uniform vec2 half_;uniform float dpr;out vec4 vc;out float vk;
void main(){float e=float(gl_VertexID&1),k=float(gl_VertexID>>1)*2.-1.;vec4 A=clip(a),B=clip(b);
 vec2 t=B.xy/B.w*half_-A.xy/A.w*half_;t/=max(length(t),1e-4);vec4 c=e<.5?A:B;c.xy+=vec2(-t.y,t.x)*k*w*dpr/half_*c.w;
 vc=e<.5?ca:cb;vc.a*=1.-hidden(e<.5?a:b);vk=k;gl_Position=A.w<=.01||B.w<=.01?vec4(2.,2.,2.,1.):vec4(c.xy,0.,c.w);}`;
  const SFS = `#version 300 es
precision highp float;in vec4 vc;in float vk;out vec4 o;void main(){float a=vc.a*(1.-vk*vk);o=vec4(vc.rgb*a,a*.35);}`;

  // ───────── pictures, kept in this browser after the first download
  const CACHE = "bucs-planet-1";
  async function picture(url) {
    let store = null, res = null;
    try { store = window.caches && await caches.open(CACHE); res = store && await store.match(url); } catch (e) { store = null; }
    if (!res) {
      res = await fetch(url, { mode: "cors", credentials: "omit", referrerPolicy: "no-referrer" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      if (store) store.put(url, res.clone()).catch(() => 0);
    }
    return res.blob();
  }
  // EUMETSAT's world cloud map: ask for the newest frame's time first, so the picture can carry it
  let cloudJob = null, cloudAsked = 0;
  const cloudUrl = t => EUM + `wms?service=WMS&version=1.3.0&request=GetMap&layers=mumi:worldcloudmap_ir108&styles=&crs=EPSG:4326&bbox=-90,-180,90,180&width=2048&height=1024&format=image/jpeg&time=${t}`;
  const cloudPic = async t => ({ time: Date.parse(t) / 1000, blob: await picture(cloudUrl(t)), source: "EUMETSAT · all weather satellites, infrared" });
  function clouds(newest) {                                     // without `newest`: the last picture this browser has, at once
    if (cloudJob && (!newest || performance.now() - cloudAsked < 60000)) return cloudJob;
    let last = null; try { last = localStorage.getItem("gm.cloudtime"); } catch (e) { /* no storage */ }
    if (!newest && last && Date.now() - Date.parse(last) < 24 * 3600e3) return cloudPic(last);
    cloudAsked = performance.now();
    cloudJob = (async () => {
      let time = last;
      try {
        const x = await (await fetch(EUM + "mumi/worldcloudmap_ir108/ows?service=WMS&request=GetCapabilities&version=1.3.0", { credentials: "omit", referrerPolicy: "no-referrer" })).text();
        time = (x.match(/<Dimension[^>]*name="time"[^>]*default="([\dT:.Z-]+)"/) || [])[1] || last;
      } catch (e) { /* no network: the last picture may still be here */ }
      if (!time) throw new Error("no cloud picture available");
      const c = await cloudPic(time); try { localStorage.setItem("gm.cloudtime", time); } catch (e) { /* no storage */ }
      if (window.caches && last && last !== time) caches.open(CACHE).then(k => k.delete(cloudUrl(last))).catch(() => 0);
      return c;
    })();
    cloudJob.catch(() => { cloudJob = null; });
    return cloudJob;
  }

  // GeoJSON polygons onto a flat 360 x 180 degree picture
  function geoPath(c, g, W, H) {
    const polys = !g ? [] : g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : [];
    c.beginPath();
    for (const p of polys) for (const ring of p) {
      let add = 0, lo = 1e9, hi = -1e9; const pts = ring.map((q, n) => { if (n) { const j = q[0] - ring[n - 1][0]; if (j > 180) add -= 360; else if (j < -180) add += 360; } const x = (q[0] + add + 180) / 360 * W; lo = Math.min(lo, x); hi = Math.max(hi, x); return [x, (90 - q[1]) / 180 * H]; });
      for (const off of [0, lo < 0 ? W : 0, hi > W ? -W : 0].filter((o, n, all) => !n || (o && all.indexOf(o) === n))) pts.forEach((q, n) => c[n ? "lineTo" : "moveTo"](q[0] + off, q[1]));      // twice when it crosses 180 degrees
    }
  }

  function create(host, opt) {
    const O = Object.assign({ min: 1.16, max: 9, accent: "#00d9ff", still: false, wheel: null }, opt || {});
    const cv = document.createElement("canvas"), hud = document.createElement("canvas"), hc = hud.getContext("2d");
    cv.className = "pl-gl"; hud.className = "pl-hud"; hud.setAttribute("aria-hidden", "true"); host.append(cv, hud);
    const gl = cv.getContext("webgl2", { alpha: false, antialias: false, depth: false, stencil: false });
    if (!gl) { cv.remove(); hud.remove(); throw new Error("this browser has no WebGL2 (graphics acceleration)"); }
    const par = gl.getExtension("KHR_parallel_shader_compile"), aniso = gl.getExtension("EXT_texture_filter_anisotropic"), clock = gl.getExtension("EXT_disjoint_timer_query_webgl2");
    const cur = { lat: 20, lon: 0, dist: 4, tilt: 0, bearing: 0 }, goal = Object.assign({}, cur), hooks = { draw: [], view: [], lost: [], stop: [], load: [] };
    const mix = { mDay: 0, mNight: 0, mCloud: 0 }, want = { clouds: 1, lines: .9, aurora: 1, grid: .05, real: 1 };
    let W = 0, H = 0, dpr = 1, scale = 1, raf = 0, on = false, last = 0, drawn = 0, dead = false, flight = null, spin = 0, dirty = true, cam = null, sun = null, time0 = null, gpu = 0, query = null, slow = 0;
    const emit = (k, ...a) => hooks[k].forEach(f => { try { f(...a); } catch (e) { console.warn(e); } });

    // programs: compiled in the background, so the page never waits for them
    const prog = (v, f) => { const p = gl.createProgram(); for (const [t, s] of [[gl.VERTEX_SHADER, v], [gl.FRAGMENT_SHADER, f]]) { const h = gl.createShader(t); gl.shaderSource(h, s); gl.compileShader(h); gl.attachShader(p, h); } gl.linkProgram(p); return { p, u: {} }; };
    const globe = prog(VS, FS), dots = prog(PVS, PFS), segs = prog(SVS, SFS); let built = false;
    const ready = new Promise((ok, bad) => { (function look() {
      if (dead) return bad(new Error("the graphics card dropped the picture"));
      if (par && ![globe, dots, segs].every(x => gl.getProgramParameter(x.p, par.COMPLETION_STATUS_KHR))) return setTimeout(look, 20);
      for (const x of [globe, dots, segs]) if (!gl.getProgramParameter(x.p, gl.LINK_STATUS)) {
        const why = gl.getProgramInfoLog(x.p) + " " + (gl.getAttachedShaders(x.p) || []).map(s => gl.getShaderInfoLog(s) || "").join(" "); return bad(new Error("planet shader: " + why.slice(0, 300)));
      }
      built = true; dirty = true; ok();
    })(); });
    const at = (x, n) => (n in x.u ? x.u[n] : (x.u[n] = gl.getUniformLocation(x.p, n)));

    // textures
    const TEX = {}, UNITS = ["tBase", "tDay", "tNight", "tCloud", "tLine", "tAur", "tNoise"];
    function texture(name, w, h, one, mips) {
      const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
      gl.texStorage2D(gl.TEXTURE_2D, mips ? Math.floor(Math.log2(Math.max(w, h))) + 1 : 1, one ? gl.R8 : gl.RGBA8, w, h);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mips ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
      if (mips && aniso) gl.texParameterf(gl.TEXTURE_2D, aniso.TEXTURE_MAX_ANISOTROPY_EXT, 6);
      gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
      return { t, w, h, one };
    }
    function put(x, src, ox, oy) { gl.bindTexture(gl.TEXTURE_2D, x.t); gl.texSubImage2D(gl.TEXTURE_2D, 0, ox || 0, oy || 0, x.one ? gl.RED : gl.RGBA, gl.UNSIGNED_BYTE, src); }
    function swap(name, x) { const old = TEX[name]; TEX[name] = x; if (old) gl.deleteTexture(old.t); dirty = true; }
    for (const n of UNITS) { const x = texture(n, 1, 1, true, false); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 1, 1, gl.RED, gl.UNSIGNED_BYTE, new Uint8Array([0])); TEX[n] = x; }
    { const a = new Uint8Array(65536); let r = 0x2f6e2b1; for (let i = 0; i < a.length; i++) { r ^= r << 13; r ^= r >>> 17; r ^= r << 5; a[i] = r & 255; }      // fixed grain for the Milky Way and the aurora's curtains
      const x = texture("tNoise", 256, 256, true, false); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.REPEAT); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 256, 256, gl.RED, gl.UNSIGNED_BYTE, a); swap("tNoise", x); }
    function image(name, src, one) { if (dead) return; const x = texture(name, src.width, src.height, one, true); put(x, src); gl.generateMipmap(gl.TEXTURE_2D); swap(name, x); }

    // the world in tiles of 512 px: level 1 = 1280 x 640 (first picture), 2 = 2560 x 1280, 3 = 5120 x 2560 (close up)
    async function world(name, url, z, one) {
      const w = 640 << z, h = 320 << z, x = texture(name, w, h, one, true), jobs = [];
      for (let r = 0; r * 512 < h; r++) for (let c = 0; c * 512 < w; c++) jobs.push([r, c]);
      await Promise.all(Array.from({ length: 6 }, async () => {
        for (let j; (j = jobs.shift());) {
          const [r, c] = j, blob = await picture(url(z, r, c)), bmp = await createImageBitmap(blob, 0, 0, Math.min(512, w - c * 512), Math.min(512, h - r * 512), { colorSpaceConversion: "none" });
          if (dead) return; put(x, bmp, c * 512, r * 512); bmp.close();
        }
      })).catch(e => { gl.deleteTexture(x.t); throw e; });
      if (dead) return;
      gl.bindTexture(gl.TEXTURE_2D, x.t); gl.generateMipmap(gl.TEXTURE_2D); swap(name, x);
    }
    const state = { day: 0, night: 0, clouds: null, error: "" };
    async function load() {
      const tell = () => emit("load", Object.assign({}, state));
      const step = async (k, name, url, one) => { for (const z of [1, 2]) { if (dead || state[k] >= z) continue; await world(name, url, z, one); state[k] = z; tell(); } };
      const r = await Promise.allSettled([step("day", "tDay", DAY, false), step("night", "tNight", NIGHT, true), sky()]);
      state.error = r.filter(x => x.status === "rejected").map(x => String(x.reason && x.reason.message || x.reason)).join(", "); tell();
      if ((state.day < 2 || state.night < 2) && !dead) setTimeout(load, 60000);                    // no network yet: try again
    }
    async function sky(newest) {
      const c = await clouds(newest); if (!newest) setTimeout(() => { if (!dead) sky(true).then(() => emit("load", Object.assign({}, state))).catch(() => 0); }, 300);
      if (dead || (state.clouds && state.clouds.time === c.time)) return;
      const b = await createImageBitmap(c.blob); image("tCloud", b, true); b.close(); state.clouds = { time: c.time, source: c.source };
    }
    let sharp = null;
    function closer() {                                          // the finest world picture only when somebody comes close
      if (sharp || state.day < 2 || cur.dist > 2.3) return;
      sharp = world("tDay", DAY, 3, false).then(() => { state.day = 3; }).catch(() => { setTimeout(() => { sharp = null; }, 30000); });
    }

    // points (9 numbers each: x y z, r g b shape, size phase) and glowing line pieces (15: from, to, two colours, width)
    const G = { p: new Map(), s: new Map() };
    function group(map, stride, attrs, div) {
      return (name, data) => {
        if (dead) return; let g = map.get(name);
        if (!data || !data.length) { if (g) g.n = 0; dirty = true; return; }
        if (!g) {
          g = { b: gl.createBuffer(), v: gl.createVertexArray(), n: 0, size: 0 }; map.set(name, g); gl.bindVertexArray(g.v); gl.bindBuffer(gl.ARRAY_BUFFER, g.b);
          let o = 0; attrs.forEach((k, i) => { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, k, gl.FLOAT, false, stride * 4, o * 4); if (div) gl.vertexAttribDivisor(i, 1); o += k; }); gl.bindVertexArray(null);
        }
        gl.bindBuffer(gl.ARRAY_BUFFER, g.b);
        if (data.byteLength > g.size) { gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW); g.size = data.byteLength; } else gl.bufferSubData(gl.ARRAY_BUFFER, 0, data);
        g.n = data.length / stride; dirty = true;
      };
    }
    const points = group(G.p, 9, [3, 4, 2], false), lines = group(G.s, 15, [3, 3, 4, 4, 1], true);

    // camera: over (lat, lon), `dist` Earth radii from the centre, leaning back by `tilt`, up = `bearing`
    function camera(v) {
      const la = v.lat * RAD, lo = v.lon * RAD, sl = Math.sin(la), cl = Math.cos(la), so = Math.sin(lo), co = Math.cos(lo), b = v.bearing * RAD, cb = Math.cos(b), sb = Math.sin(b), ct = Math.cos(v.tilt * RAD), st = Math.sin(v.tilt * RAD), h = v.dist - 1;
      const c = [cl * so, sl, cl * co], e = [co, 0, -so], n = [-sl * so, cl, -sl * co], R = [0, 1, 2].map(i => e[i] * cb - n[i] * sb), u = [0, 1, 2].map(i => n[i] * cb + e[i] * sb), k = [0, 1, 2].map(i => c[i] * ct - u[i] * st);
      return { P: c.map((x, i) => x + k[i] * h), R, U: u.map((x, i) => x * ct + c[i] * st), F: k.map(x => -x), ax: T * (W / Math.max(1, H)), px: 2 * T / Math.max(1, H) };
    }
    function screen(q) {                                       // q = [x, y, z] in Earth radii -> [x, y, visible]
      const C = cam || (cam = camera(cur)), d = [q[0] - C.P[0], q[1] - C.P[1], q[2] - C.P[2]], z = dot(d, C.F);
      if (z <= .01) return [0, 0, false];
      const L = Math.sqrt(dot(d, d)), b = dot(C.P, d) / L, h = b * b - dot(C.P, C.P) + 1;
      return [W / 2 * (1 + dot(d, C.R) / z / C.ax), H / 2 * (1 - dot(d, C.U) / z / T), !(h > 0 && -b - Math.sqrt(h) < L - .003)];
    }
    function ground(x, y) {                                    // screen -> { lat, lon } or null
      const C = cam || (cam = camera(cur)), a = (2 * x / W - 1) * C.ax, e = (1 - 2 * y / H) * T; let d = [0, 1, 2].map(i => C.F[i] + a * C.R[i] + e * C.U[i]);
      const L = Math.sqrt(dot(d, d)); d = d.map(v => v / L); const b = dot(C.P, d), h = b * b - dot(C.P, C.P) + 1; if (h <= 0 || b >= 0) return null;
      const t = -b - Math.sqrt(h), q = d.map((v, i) => C.P[i] + v * t); return { lat: Math.asin(clamp(q[1], -1, 1)) / RAD, lon: Math.atan2(q[0], q[2]) / RAD };
    }
    const fit = f => { const s = Math.min(1, W / Math.max(1, H)); return Math.sqrt(1 + 1 / (2 * f * s * T) ** 2); };        // distance at which the globe's radius is f x the height
    const radius = alt => { const r = 1 + (alt || 0); return H / 2 / T * r / Math.sqrt(Math.max(1e-3, cur.dist * cur.dist - r * r)); };

    // ───────── moving
    let drag = null, vel = [0, 0], touches = new Map(), pinch = 0;
    const perPx = () => clamp((cur.dist - 1) * 2 * T / Math.max(1, H) / RAD, .002, .55);
    function land() { const f = flight; flight = null; if (f) f.ok(false); }
    function stop(why) { const was = flight || spin; land(); spin = 0; if (was && why) emit("stop", why); }
    function turn(dx, dy) {
      const k = perPx(), b = cur.bearing * RAD, ex = dx * Math.cos(b) - dy * Math.sin(b), ny = dy * Math.cos(b) + dx * Math.sin(b);
      goal.lon = cur.lon = wrap(cur.lon - ex * k / Math.max(.3, Math.cos(cur.lat * RAD))); goal.lat = cur.lat = clamp(cur.lat + ny * k, -86, 86); dirty = true;
    }
    function zoom(f, x, y) {
      stop("zoom"); const before = goal.dist, to = clamp(1 + (goal.dist - 1) * f, O.min, O.max), g = f < 1 && x != null ? ground(x, y) : null;
      if (g) { const s = 1 - (to - 1) / (before - 1); goal.lat = clamp(goal.lat + (g.lat - goal.lat) * s, -86, 86); goal.lon = wrap(goal.lon + wrap(g.lon - goal.lon) * s); }
      goal.dist = to; dirty = true; if (f < 1 && before <= O.min + .002) emit("view", "dive", api.view); if (f > 1 && before >= O.max - .01) emit("view", "far", api.view);
    }
    hud.addEventListener("pointerdown", e => {
      if (e.button > 2) return; touches.set(e.pointerId, [e.clientX, e.clientY]); try { hud.setPointerCapture(e.pointerId); } catch (x) { /* gone */ }
      stop("touch"); vel = [0, 0]; drag = { x: e.clientX, y: e.clientY, t: e.timeStamp, moved: 0, lean: e.button === 2 || e.shiftKey || e.ctrlKey }; pinch = 0; kick();
    });
    hud.addEventListener("pointermove", e => {
      if (!touches.has(e.pointerId) || !drag) return;
      const was = touches.get(e.pointerId); touches.set(e.pointerId, [e.clientX, e.clientY]);
      if (touches.size > 1) { const [a, b] = [...touches.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]); if (pinch) zoom(pinch / Math.max(1, d)); pinch = d; drag.moved = 99; return; }
      const dx = e.clientX - was[0], dy = e.clientY - was[1], dt = Math.max(4, e.timeStamp - drag.t); drag.t = e.timeStamp; drag.moved += Math.abs(dx) + Math.abs(dy);
      if (drag.lean) { goal.tilt = cur.tilt = clamp(cur.tilt - dy * .25, 0, 72); goal.bearing = cur.bearing = wrap(cur.bearing + dx * .3); dirty = true; return; }
      turn(dx, dy); vel = [vel[0] * .5 + dx / dt * .5, vel[1] * .5 + dy / dt * .5];
    });
    const up = e => { touches.delete(e.pointerId); if (touches.size) { pinch = 0; return; } const d = drag; drag = null; if (d && (d.lean || e.timeStamp - d.t > 90)) vel = [0, 0]; if (d && d.moved < 5) { vel = [0, 0]; const r = hud.getBoundingClientRect(); if (e.type === "pointerup" && e.button !== 2) emit("view", "tap", { x: e.clientX - r.left, y: e.clientY - r.top }); } };
    hud.addEventListener("pointerup", up); hud.addEventListener("pointercancel", up); hud.addEventListener("contextmenu", e => e.preventDefault());
    hud.addEventListener("wheel", e => { if (O.wheel && !O.wheel(e)) return; e.preventDefault(); const r = hud.getBoundingClientRect(), k = e.deltaMode === 1 ? 30 : e.deltaMode === 2 ? 300 : 1; zoom(Math.exp(clamp(e.deltaY * k, -240, 240) * .0021), e.clientX - r.left, e.clientY - r.top); }, { passive: false });
    hud.addEventListener("dblclick", e => { const r = hud.getBoundingClientRect(), g = ground(e.clientX - r.left, e.clientY - r.top); if (g) fly({ lat: g.lat, lon: g.lon, dist: Math.max(O.min, 1 + (cur.dist - 1) * .45) }, 900); });

    host.addEventListener("keydown", e => {
      const k = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] }[e.key];
      if (k) { stop("touch"); const w = perPx(); goal.lon = wrap(goal.lon - k[0] * w / Math.max(.3, Math.cos(goal.lat * RAD))); goal.lat = clamp(goal.lat + k[1] * w, -86, 86); }
      else if (e.key === "+" || e.key === "=") zoom(.75); else if (e.key === "-") zoom(1.33); else if (e.key === "PageUp" || e.key === "PageDown") goal.tilt = clamp(goal.tilt + (e.key === "PageUp" ? 8 : -8), 0, 72); else return;
      e.preventDefault(); kick();
    });

    // a flight follows the great circle and climbs on long trips, like a real camera move
    function fly(to, ms) {
      const a = Object.assign({}, cur), b = Object.assign({}, cur, to); b.lat = clamp(b.lat, -86, 86); b.lon = wrap(b.lon); b.dist = clamp(b.dist, 1.02, 40); spin = 0; vel = [0, 0];
      land(); if (O.still || ms === 0) { Object.assign(cur, b); Object.assign(goal, b); cam = null; dirty = true; kick(); return Promise.resolve(true); }
      const p = vec(a.lat, a.lon), q = vec(b.lat, b.lon), w = Math.acos(clamp(dot(p, q), -1, 1));
      if (ms == null) ms = clamp(900 + w * 900 + Math.abs(Math.log((b.dist - 1) / (a.dist - 1))) * 420, 900, 3600);
      return new Promise(ok => { flight = { a, b, p, q, w, t: 0, ms, hop: Math.max(0, w * .9 - .1) * Math.max(0, 1 - Math.min(a.dist, b.dist) / 5), turn: wrap(b.bearing - a.bearing), ok }; const f = flight; f.ok = v => { f.ok = () => 0; ok(v); }; kick(); });
    }
    const ease = t => t * t * t * (t * (t * 6 - 15) + 10);
    function move(dt) {
      if (flight) {
        const f = flight; f.t = Math.min(1, f.t + dt * 1000 / f.ms); const e = ease(f.t), s = Math.sin(f.w);
        if (s > 1e-4) { const x = Math.sin((1 - e) * f.w) / s, y = Math.sin(e * f.w) / s, v = f.p.map((c, i) => c * x + f.q[i] * y); cur.lat = Math.asin(clamp(v[1] / Math.hypot(...v), -1, 1)) / RAD; cur.lon = Math.atan2(v[0], v[2]) / RAD; }
        else { cur.lat = f.a.lat + (f.b.lat - f.a.lat) * e; cur.lon = wrap(f.a.lon + wrap(f.b.lon - f.a.lon) * e); }
        cur.dist = 1 + Math.exp(Math.log(f.a.dist - 1) * (1 - e) + Math.log(f.b.dist - 1) * e) + f.hop * Math.sin(Math.PI * e);
        cur.tilt = f.a.tilt + (f.b.tilt - f.a.tilt) * e; cur.bearing = wrap(f.a.bearing + f.turn * e); Object.assign(goal, cur);
        if (f.t >= 1) { flight = null; Object.assign(goal, f.b); f.ok(true); }
        return true;
      }
      let busy = !!drag;
      if (!drag && (Math.abs(vel[0]) > .004 || Math.abs(vel[1]) > .004)) { turn(vel[0] * dt * 1000, vel[1] * dt * 1000); const k = Math.exp(-dt * 3.4); vel = [vel[0] * k, vel[1] * k]; busy = true; }
      const k = 1 - Math.exp(-dt * 11);
      for (const n of ["lat", "lon", "dist", "tilt", "bearing"]) { const d = n === "lon" || n === "bearing" ? wrap(goal[n] - cur[n]) : goal[n] - cur[n]; if (Math.abs(d) > (n === "dist" ? 2e-4 : 2e-3)) { cur[n] = n === "lon" || n === "bearing" ? wrap(cur[n] + d * k) : cur[n] + d * k; busy = true; } else cur[n] = goal[n]; }
      if (spin && !drag && !busy) { cur.lon = goal.lon = wrap(cur.lon - spin * dt); dirty = true; }
      return busy;
    }

    // ───────── drawing
    function light() {
      const t = time0 == null ? Date.now() / 1000 : time0, s = sunAt(t), g = gmst(t), sky_ = (ra, dec) => vec(dec, ra - g);
      sun = { lat: s.lat, lon: s.lon, v: vec(s.lat, s.lon), pole: sky_(192.859, 27.128), centre: sky_(266.405, -28.936), at: performance.now() };
    }
    const rgb = h => { const n = parseInt(String(h).replace("#", ""), 16); return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255]; };
    let accent = rgb(O.accent);
    function send(x, C) { gl.useProgram(x.p); gl.uniform3fv(at(x, "P"), C.P); gl.uniform3fv(at(x, "R"), C.R); gl.uniform3fv(at(x, "U"), C.U); gl.uniform3fv(at(x, "F"), C.F); gl.uniform2f(at(x, "V"), C.ax, T); }
    function draw(ts, dt) {
      if (!built || !W) return;
      if (!sun || performance.now() - sun.at > 20000) light();
      const ramp = (k, to) => { mix[k] += clamp(to - mix[k], -dt / .9, dt / .9); }; ramp("mDay", state.day ? 1 : 0); ramp("mNight", state.night ? 1 : 0); ramp("mCloud", state.clouds ? want.clouds : 0);
      cam = camera(cur); const C = cam, w = cv.width, h = cv.height, t = O.still ? 0 : ts / 1000 % 3600, out = Math.acos(clamp(dot(C.F, sun.v), -1, 1));
      const away = dot(C.P, sun.v), miss = Math.sqrt(Math.max(0, dot(C.P, C.P) - away * away)), clear = away > 0 ? 1 : clamp((miss - 1) / .02 + .5, 0, 1);      // is the sun beside the Earth?
      gl.viewport(0, 0, w, h); gl.disable(gl.BLEND); send(globe, C);
      gl.uniform1f(at(globe, "px"), C.px * H / h); gl.uniform1f(at(globe, "time"), t); gl.uniform3fv(at(globe, "S"), sun.v); gl.uniform3fv(at(globe, "Gp"), sun.pole); gl.uniform3fv(at(globe, "Gc"), sun.centre); gl.uniform3fv(at(globe, "A"), accent);
      gl.uniform1f(at(globe, "mDay"), mix.mDay); gl.uniform1f(at(globe, "mNight"), mix.mNight); gl.uniform1f(at(globe, "mCloud"), mix.mCloud); gl.uniform1f(at(globe, "mLine"), want.lines); gl.uniform1f(at(globe, "mAur"), want.aurora); gl.uniform1f(at(globe, "mGrid"), want.grid); gl.uniform1f(at(globe, "real"), want.real); { const z = dot(C.F, sun.v); gl.uniform3f(at(globe, "Q"), z > .05 ? dot(C.R, sun.v) / z / C.ax : 9, z > .05 ? dot(C.U, sun.v) / z / T : 9, out < 1.2 ? clear * want.real : 0); }
      UNITS.forEach((n, i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, TEX[n].t); gl.uniform1i(at(globe, n), i); }); gl.activeTexture(gl.TEXTURE0);
      let q = null; if (clock && !query && drawn % 20 === 0) { q = gl.createQuery(); gl.beginQuery(clock.TIME_ELAPSED_EXT, q); }
      gl.bindVertexArray(null); gl.drawArrays(gl.TRIANGLES, 0, 3);
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      send(segs, C); gl.uniform2f(at(segs, "half_"), w / 2, h / 2); gl.uniform1f(at(segs, "dpr"), w / W);
      for (const g of G.s.values()) if (g.n) { gl.bindVertexArray(g.v); gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, g.n); }
      send(dots, C); gl.uniform1f(at(dots, "dpr"), w / W); gl.uniform1f(at(dots, "time"), t); gl.uniform1f(at(dots, "still"), O.still ? 1 : 0); gl.uniform1f(at(dots, "grow"), clamp(1.25 / Math.pow(Math.max(.05, cur.dist - 1), .3), .8, 1.7));
      for (const g of G.p.values()) if (g.n) { gl.bindVertexArray(g.v); gl.drawArrays(gl.POINTS, 0, g.n); }
      gl.bindVertexArray(null);
      if (q) { gl.endQuery(clock.TIME_ELAPSED_EXT); query = q; }
      if (query && query !== q && gl.getQueryParameter(query, gl.QUERY_RESULT_AVAILABLE)) {       // too slow for this graphics chip: draw fewer pixels
        if (!gl.getParameter(clock.GPU_DISJOINT_EXT)) { gpu = gl.getQueryParameter(query, gl.QUERY_RESULT) / 1e6; slow = gpu > 11 ? slow + 1 : gpu < 4 ? slow - .25 : slow; if (slow >= 3 && scale > .5) { scale = Math.max(.5, scale * .8); slow = 0; size(true); } else if (slow < -40 && scale < 1) { scale = Math.min(1, scale * 1.2); slow = 0; size(true); } slow = Math.max(slow, -41); }
        gl.deleteQuery(query); query = null;
      }
      drawn++; hc.setTransform(hud.width / W, 0, 0, hud.height / H, 0, 0); hc.clearRect(0, 0, W, H); emit("draw", hc, ts); closer();
    }
    function frame(ts) {
      raf = 0; if (!on || dead) return; raf = requestAnimationFrame(frame);
      const active = flight || drag || dirty || Math.abs(vel[0]) + Math.abs(vel[1]) > .008; if (!active && ts - last < 30) return;             // 60 pictures a second while it moves, 30 at rest
      const dt = clamp((ts - last) / 1000, 0, .1); last = ts; dirty = false; const busy = move(dt); if (busy) { dirty = true; emit("view", "move", cur); }
      if (O.still && !busy && drawn && !changed()) return; draw(ts, O.still ? 5 : dt);
    }
    let sig = ""; function changed() { const s = [cur.lat, cur.lon, cur.dist, cur.tilt, state.day, state.night, state.clouds && state.clouds.time, W, H, Math.round(performance.now() / 1000)].join(); if (s === sig) return false; sig = s; return true; }
    function kick() { dirty = true; if (on && !raf && !dead) { last = performance.now(); raf = requestAnimationFrame(frame); } }
    function size(force) {
      const w = host.clientWidth, h = host.clientHeight; if (!w || !h || dead) return; const r = Math.min(1.5, window.devicePixelRatio || 1); if (!force && w === W && h === H && r === dpr) return;
      W = w; H = h; dpr = r; cv.width = Math.round(w * r * scale); cv.height = Math.round(h * r * scale); const k = Math.min(2, window.devicePixelRatio || 1); hud.width = Math.round(w * k); hud.height = Math.round(h * k); cam = null; dirty = true; if (built && on) draw(performance.now(), 0);
    }
    cv.addEventListener("webglcontextlost", e => { e.preventDefault(); dead = true; cancelAnimationFrame(raf); raf = 0; emit("lost"); });
    size(true); light();

    const api = {
      ready, canvas: cv, hud, points, lines, see: screen, project: (lat, lon, alt) => screen(vec(lat, lon, 1 + (alt || 0))), ground, fly, zoom, fit, size,
      base(land, extra) {                                       // shown until (or without) the NASA pictures: the bundled coastlines
        const c = document.createElement("canvas"); c.width = 2048; c.height = 1024; const x = c.getContext("2d"); x.fillStyle = "#0b2438"; x.fillRect(0, 0, 2048, 1024); x.fillStyle = "#2c7090"; x.strokeStyle = "#5fd0ee"; x.lineWidth = 1.4;
        for (const g of [land, extra]) if (g) { geoPath(x, g, 2048, 1024); x.fill("evenodd"); x.stroke(); } image("tBase", c, false);
      },
      async borders(list, home) {                               // country lines; `home` replaces its neighbours' version of its own border
        const c = document.createElement("canvas"); c.width = 4096; c.height = 2048; const x = c.getContext("2d"); x.fillStyle = "#000"; x.fillRect(0, 0, 4096, 2048); x.strokeStyle = "#b4b4b4"; x.lineWidth = 1.5; x.lineJoin = "round";
        let t = performance.now(); for (const g of list) { geoPath(x, g, 4096, 2048); x.stroke(); if (performance.now() - t > 7) { await new Promise(r => setTimeout(r, 8)); t = performance.now(); } }
        if (home) { geoPath(x, home, 4096, 2048); x.fill(); x.strokeStyle = "#fff"; x.lineWidth = 2.6; x.stroke(); } if (!dead) image("tLine", c, true);
      },
      aurora(cells) {                                           // [lon, lat, probability %]
        const a = new Uint8Array(360 * 181); for (const [lo, la, pr] of cells || []) a[(90 - Math.round(la)) * 360 + (Math.round(lo) + 180) % 360] = clamp(pr * 3.1, 0, 255);
        const x = texture("tAur", 360, 181, true, false); gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1); gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 360, 181, gl.RED, gl.UNSIGNED_BYTE, a); swap("tAur", x);
      },
      load, refreshClouds: () => sky(true).catch(() => 0),
      set(o) { Object.assign(want, o); dirty = true; }, accent(h) { accent = rgb(h); dirty = true; }, at(t) { time0 = t; light(); dirty = true; },
      spin(v) { spin = O.still ? 0 : v; kick(); }, stop: () => stop(), go(o) { land(); spin = 0; Object.assign(goal, o); if (O.still) Object.assign(cur, goal); kick(); },
      play() { if (dead) return; on = true; size(); kick(); }, pause() { on = false; cancelAnimationFrame(raf); raf = 0; },
      on(k, f) { hooks[k].push(f); return api; }, radius, limits(a, b) { O.min = a; O.max = b; },
      get view() { return Object.assign({}, cur); }, get sun() { return { lat: sun.lat, lon: sun.lon }; }, get loaded() { return Object.assign({}, state); }, get flying() { return !!flight; }, get spinning() { return spin; },
      get size_() { return [W, H]; }, get stats() { return { gpu_ms: +gpu.toFixed(2), scale, frames: drawn, px: [cv.width, cv.height] }; },
      destroy() { dead = true; cancelAnimationFrame(raf); const x = gl.getExtension("WEBGL_lose_context"); if (x) x.loseContext(); cv.remove(); hud.remove(); },
    };
    return api;
  }
  window.Planet = { create, sunAt, clouds, vec, picture, day: DAY, night: NIGHT };
})();
