// Local adapter. Upstream shader sources remain unchanged in paper-dots.bundle.js.
let bridge, gl, program, texture, currentSource, noiseTexture;
const programs = new Map();
const images = new Map();
const canvas = document.getElementById('canvas');
function compile(type, source) {
  const shader = gl.createShader(type);
  gl.shaderSource(shader, source); gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
  return shader;
}
function selectShader(key) {
  const sources={dots:PaperDots.halftoneDotsFragmentShader,glass:PaperDots.flutedGlassFragmentShader,cmyk:PaperDots.halftoneCmykFragmentShader};
  if(!sources[key])throw Error('不支持的滤镜类型。');
  if(!programs.has(key)) {
    const candidate=gl.createProgram();
    const vertex=compile(gl.VERTEX_SHADER,PaperDots.vertexShaderSource);
    const fragment=compile(gl.FRAGMENT_SHADER,sources[key]);
    gl.attachShader(candidate,vertex);gl.attachShader(candidate,fragment);gl.linkProgram(candidate);
    gl.deleteShader(vertex);gl.deleteShader(fragment);
    if(!gl.getProgramParameter(candidate,gl.LINK_STATUS)) {
      const message=gl.getProgramInfoLog(candidate);gl.deleteProgram(candidate);throw Error(message);
    }
    programs.set(key,candidate);
  }
  program=programs.get(key);gl.useProgram(program);
}
async function initialize() {
  gl = canvas.getContext('webgl2', {preserveDrawingBuffer:true, antialias:false, depth:false, stencil:false});
  if (!gl) throw Error('WebGL2 不可用，请检查显卡驱动或运行环境。');
  selectShader('dots');
  const buffer = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,-1,1,1,-1,1,1]),gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program,'a_position');
  gl.enableVertexAttribArray(position); gl.vertexAttribPointer(position,2,gl.FLOAT,false,0,0);
  texture = gl.createTexture(); gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D,texture);
  for (const name of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D,name,gl.CLAMP_TO_EDGE);
  for (const name of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D,name,gl.LINEAR);
  gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,true);
  const noise=PaperDots.getShaderNoiseTexture();
  await new Promise((resolve,reject)=>{
    noise.onload=resolve;noise.onerror=()=>reject(Error('CMYK 噪声纹理加载失败。'));
    if(noise.complete && noise.naturalWidth)resolve();
  });
  noiseTexture=gl.createTexture();gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,noiseTexture);
  for(const name of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(gl.TEXTURE_2D,name,gl.CLAMP_TO_EDGE);
  for(const name of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(gl.TEXTURE_2D,name,gl.LINEAR);
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,noise);
  gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,texture);
  canvas.addEventListener('webglcontextlost',event=>{event.preventDefault(); bridge.failed('显卡渲染上下文已丢失，请重新进入半调模式。');});
}
function uniform(name,value) {
  const location=gl.getUniformLocation(program,name); if(location===null)return;
  if(Array.isArray(value)) {
    if(value.length===2)gl.uniform2fv(location,value); else gl.uniform4fv(location,value);
  } else if(typeof value==='boolean') gl.uniform1i(location,value?1:0);
  else gl.uniform1f(location,value);
}
async function render(job) {
  try {
    window.renderStage='loading-image';
    if(job.image) {
      const image=new Image();
      await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(Error('照片解码失败。'));image.src=job.image;});
      images.set(job.source,image);
    }
    window.renderStage='drawing';
    selectShader(job.shader||'dots');
    const image=images.get(job.source);
    if(!image)throw Error('照片尚未加载。');
    const maximum=Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE),gl.getParameter(gl.MAX_RENDERBUFFER_SIZE));
    if(Math.max(job.width,job.height,image.naturalWidth,image.naturalHeight)>maximum)
      throw Error(`图片超出当前显卡 ${maximum} 像素边长限制，请缩小图片后重试。`);
    canvas.width=job.width;canvas.height=job.height;
    gl.viewport(0,0,job.width,job.height);
    gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,texture);
    if(currentSource!==job.source) {
      gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,image);currentSource=job.source;
    }
    gl.uniform1i(gl.getUniformLocation(program,'u_image'),0);
    if(job.shader==='cmyk')gl.uniform1i(gl.getUniformLocation(program,'u_noiseTexture'),1);
    uniform('u_resolution',[job.width,job.height]);
    // 玻璃模糊以预览为参考，高清导出保持相同的相对模糊半径。
    uniform('u_pixelRatio',job.shader==='glass'?(job.referenceWidth||job.width)/job.width:1);
    uniform('u_imageAspectRatio',image.naturalWidth/image.naturalHeight);
    for(const [key,value] of Object.entries({u_originX:.5,u_originY:.5,u_worldWidth:0,u_worldHeight:0,
      u_fit:1,u_scale:1,u_rotation:0,u_offsetX:0,u_offsetY:0,...job.uniforms}))uniform(key,value);
    gl.clear(gl.COLOR_BUFFER_BIT);gl.drawArrays(gl.TRIANGLES,0,6);gl.finish();
    const error=gl.getError();if(error!==gl.NO_ERROR)throw Error(`WebGL 渲染失败 (${error})`);
    const result=canvas.toDataURL('image/png');
    if(result==='data:,')throw Error('无法生成指定尺寸图片。');
    window.renderStage='sending-result';bridge.rendered(job.id,result,'');
  } catch(error) {bridge.rendered(job.id,'',String(error.message||error));}
}
new QWebChannel(qt.webChannelTransport,async channel=>{
  bridge=channel.objects.renderer;
  try {
    await initialize();let chain=Promise.resolve();
    window.renderPaper=job=>{chain=chain.then(()=>render(job));};
    bridge.ready('WebGL2');
  } catch(error) {bridge.failed(String(error.message||error));}
});
