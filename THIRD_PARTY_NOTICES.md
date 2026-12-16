# 第三方来源与许可

## In My Closet

- 主页字标 `assets/piccraft.svg` 使用 Little Starseed 的 [In My Closet](https://www.dafont.com/in-my-closet.font) 字体转为矢量轮廓。
- 字体包内的 `closet.txt` 标明字体为 freeware。应用仅加载字标，无需安装字体。

## Paper Shaders

- 项目：https://github.com/paper-design/shaders
- 官方 npm 包：`@paper-design/shaders@0.0.82`。
- 上游提交：`14c06ef5c8c7863e8efec89f85243e118c747ca9`。
- 许可：Apache-2.0，全文保留在 `assets/paper_shaders/LICENSE`。
- 原始 NOTICE 保留在 `assets/paper_shaders/NOTICE`：Paper Shaders，Copyright 2026 Paper，https://shaders.paper.design。
- 发布包地址及 SHA-512 integrity 见 `assets/paper_shaders/UPSTREAM.json`。
- 包含 Halftone Dots、Fluted Glass、Halftone CMYK 及必要模块，包括 `get-shader-noise-texture.js` 内嵌的官方噪声图片；均来自同一校验通过的发布包。`tools/build_paper_dots.py` 移除 ESM 导入导出并拼成浏览器普通脚本，新增本地封装，不改写着色器算法。玻璃高清导出在适配层调整像素比例，以保持相对模糊尺度。
- `assets/halftone/renderer.js`、Python 窗口和渲染桥为本项目适配代码。

## 配色方法参考

本项目的离线配色实现参考了 OneWave-AI/claude-skills 的
[Color Palette Extractor skill](https://github.com/OneWave-AI/claude-skills/tree/main/color-palette-extractor)
及其 `references/color-theory.md` 的主色聚类、同色系和邻近色思路。
`piccraft/common/palette.py` 为本项目实现，不调用远程服务，也不需要在用户电脑上运行 agent skill。

上游许可：MIT，Copyright (c) 2025 OneWave AI。

MIT License

Copyright (c) 2025 OneWave AI

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.


## 主体分割与人脸检测模型

- MobileSAM：原始模型与项目为 Apache-2.0，来源 https://github.com/ChaoningZhang/MobileSAM 。完整许可保存在 `assets/models/MobileSAM-LICENSE.txt`。
- ONNX转换模型来自导出作者 Acly 的 https://huggingface.co/Acly/MobileSAM ，固定提交 `0d3b403339b4674a82493d5e97964dd78089ddc8`。模型卡标注MIT，模型卡及编码器转换说明保存在 `MobileSAM-README.md` 和 `MobileSAM-export.py.txt`，后者仅作为来源说明，不执行或导入。
- YuNet：OpenCV官方模型仓库 https://huggingface.co/opencv/opencv_zoo ，固定提交 `d4938dfc9d4ec5d098bfa33e98b3f3345a236586`，使用 `face_detection_yunet_2023mar.onnx`。该模型目录使用MIT许可，完整许可保存在 `assets/models/YuNet-LICENSE.txt`。
- 模型实际下载地址、文件名及SHA-256保存在 `assets/models/SUBJECT_MODELS.json`。运行时仅从本地读模型，无推理服务请求。
- OpenCV本身采用Apache-2.0；Python wheel其他组件许可见安装包的LICENSE-3RD-PARTY.txt。ONNX Runtime许可见其安装包。

旧GrabCut分割函数保留作对照与算法测试，监控界面的主体提取已使用MobileSAM。


## 背景拼贴交付资源

`assets/models/u2netp.onnx` 与 `assets/background_patterns/` 的 58 张图案来自队友2交付，迁移时逐文件校验一致，SHA-256 记录在 `assets/models/DELIVERY.json`。交付中未附模型及各图案的原始来源/许可文件，本记录不替代原作者授权说明。主体分割运行库为 ONNX Runtime，图片处理使用 Pillow 与 NumPy；随分发保留安装包内各自的许可文件。

背景图案已去底转换为透明 PNG；队友原始图案文件与授权来源记录保留在 `assets/background_patterns_original/`。`assets/models/DELIVERY.json` 指向备份原图；转换后文件哈希见 `assets/background_patterns_original/PROCESSING.json`。
