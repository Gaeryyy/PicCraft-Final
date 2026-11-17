"""从本地固定的上游 JS 生成经典 script bundle；不需要 Node.js 或联网。"""
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
FILES=('shader-sizing.js','shader-utils.js','vertex-shader.js','get-shader-noise-texture.js',
       'shaders/halftone-dots.js','shaders/fluted-glass.js','shaders/halftone-cmyk.js')


def build():
    chunks=[]
    for name in FILES:
        source=(ROOT/'assets/paper_shaders/dist'/name).read_text(encoding='utf-8')
        source=re.sub(r'^import .*?;\s*','',source,flags=re.M)
        source=re.sub(r'^export\s*\{.*?\};\s*','',source,flags=re.M|re.S)
        source=re.sub(r'^//# sourceMappingURL=.*$','',source,flags=re.M)
        chunks.append(source)
    return ('// Bundled from Paper Shaders 0.0.82; see assets/paper_shaders/LICENSE and NOTICE.\n(function(){\n'
            +'\n'.join(chunks)+'\nwindow.PaperDots={vertexShaderSource,halftoneDotsFragmentShader,flutedGlassFragmentShader,halftoneCmykFragmentShader,getShaderNoiseTexture};\n})();')


if __name__=='__main__':
    target=ROOT/'assets/halftone/paper-dots.bundle.js'
    target.write_text(build(),encoding='utf-8')
    print(target)
