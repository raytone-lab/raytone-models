// WebGL port of Raytone Box StudioCover / studio.frag.
// Blue Fluted Glass reference: https://x.com/sashabirukoff/status/2113002960892649916/video/1
const fragment = `
precision highp float;
uniform float phase, cardWidth;
uniform vec2 resolution;
float lobe(vec2 point, vec2 center, vec2 extent, float angle) {
    float cosine = cos(angle), sine = sin(angle);
    vec2 delta = mat2(cosine, -sine, sine, cosine) * (point - center) / extent;
    return exp(-dot(delta, delta));
}

vec3 fluid(vec2 point) {
    float wave = sin(phase), ripple = sin(phase * 2.0);
    point.x += .025 * sin(point.y * 7.0 + phase * 2.0);
    float fold = lobe(point, vec2(.52 + .15 * wave - .07 * ripple, .76), vec2(.235, .46), -.12 - .52 * wave);
    float crest = lobe(point, vec2(.77 - .55 * wave, .20 - .10 * ripple), vec2(.235, .23), -.50 + .45 * wave);
    float base = (point.y - 1.045 + .17 * point.x - .075 * sin(point.x * 5.0 + phase * 2.0)) / .092;
    float hollow = lobe(point, vec2(.85 - .55 * wave, .59 - .13 * wave), vec2(.19 + .025 * cos(phase), .32), .1 + .5 * wave);
    float density = (fold + .56 * crest + .90 * exp(-base * base)) * (1.0 - .78 * hollow);
    vec3 color = mix(vec3(.045,.09,.20), vec3(.09,.24,.49), smoothstep(.015,.20,density));
    color = mix(color, vec3(.22,.56,.93), smoothstep(.16,.49,density));
    color = mix(color, vec3(.045,.205,.52), smoothstep(.40,.73,density));
    return mix(color, vec3(.012,.034,.105), smoothstep(.62,.93,density));
}

void main() {
    vec2 uv = vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) / resolution;
    float rib = fract(uv.x * clamp(floor(cardWidth / 10.0), 32.0, 110.0)) - .5;
    vec2 lens = uv + vec2(rib * .024, (rib * rib - .0833) * .042);
    vec3 color = .40 * fluid(lens);
    color += .24 * (fluid(lens + vec2(0.,.025)) + fluid(lens - vec2(0.,.025)));
    color += .06 * (fluid(lens + vec2(0.,.055)) + fluid(lens - vec2(0.,.055)));
    float edge = pow(abs(rib) * 2.0, 10.0);
    color += vec3(.036,.065,.095) * (rib * .85 + edge * .43);
    color = mix(vec3(.022,.033,.064), color, .09 + .88 * smoothstep(.08,.61,uv.x));
    color *= 1.0 - .38 * smoothstep(.63,1.0,uv.y);
    gl_FragColor = vec4(color, 1.0);
}`;
const canvas = document.getElementById('studio-cover');
const gl = canvas.getContext('webgl', {alpha:false, antialias:false, depth:false});
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
let visible = false, phase = 0, last = 0, frame = 0, uniforms;
function initialize() {
  const program = gl.createProgram();
  for (const [type, source] of [
    [gl.VERTEX_SHADER, 'attribute vec2 pos;void main(){gl_Position=vec4(pos,0.,1.);}'],
    [gl.FRAGMENT_SHADER, fragment],
  ]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    gl.deleteProgram(program);
    return;
  }
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1,3,-1,-1,3]), gl.STATIC_DRAW);
  const pos = gl.getAttribLocation(program, 'pos');
  gl.enableVertexAttribArray(pos);
  gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);
  uniforms = Object.fromEntries(['phase','resolution','cardWidth'].map(k=>[k,gl.getUniformLocation(program,k)]));
  sync();
}
function draw(now) {
  if (!last || now-last >= 1000/24) {
    if (last) phase = (phase + (now-last)*2*Math.PI/28000) % (2*Math.PI);
    last = now;
    gl.uniform1f(uniforms.phase,phase);
    gl.drawArrays(gl.TRIANGLES,0,3);
    canvas.classList.add('painted');
  }
  if (!reduced.matches) frame = requestAnimationFrame(draw);
}
function sync() {
  cancelAnimationFrame(frame);
  last = 0;
  if (!visible || document.hidden || !uniforms || !canvas.clientWidth) return;
  const scale = Math.min(devicePixelRatio,1.5);
  canvas.width = Math.round(canvas.clientWidth*scale);
  canvas.height = Math.round(canvas.clientHeight*scale);
  gl.viewport(0,0,canvas.width,canvas.height);
  gl.uniform2f(uniforms.resolution,canvas.width,canvas.height);
  gl.uniform1f(uniforms.cardWidth,canvas.clientWidth);
  draw(performance.now());
}
if (gl) {
  canvas.addEventListener('webglcontextlost',e=>{
    e.preventDefault();cancelAnimationFrame(frame);uniforms=null;canvas.classList.remove('painted');
  });
  canvas.addEventListener('webglcontextrestored',initialize);
  new ResizeObserver(sync).observe(canvas);
  new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;sync()}).observe(canvas);
  document.addEventListener('visibilitychange',sync);
  reduced.addEventListener('change',sync);
  initialize();
}
