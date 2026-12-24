<img src="assets/piccraft.svg" alt="PicCraft" width="300">

# PicCraft 桌面版

PicCraft 是一款基于 Python 和 PySide6 的 Windows 照片编辑器。图像处理和 AI 识别均在本机完成，安装依赖后可离线使用。

## 快速开始

推荐使用 64 位 Python 3.14。在项目根目录打开 PowerShell，首次运行时联网安装依赖。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\启动.bat
```

之后双击 `启动.bat` 即可。请保留 `assets/` 目录，其中包含模型、滤镜和图案素材。半调滤镜需要 WebGL 2 支持。

## 五种编辑模式

| 模式 | 功能 |
| --- | --- |
| 镂空拼接 | 用图案或文字镂空照片，将碎片对称拼接或随机散落到色块上 |
| 半调风格 | 调整半调网点、条纹玻璃和 CMYK 印刷效果 |
| 数码监控 | 自动识别人脸或手动画框，添加标签、局部放大图和主体符号 |
| 背景拼贴 | 提取主体并涂抹修正，搭配背景图案、填色和轮廓线 |
| 数码故障 | 对天空或框选区域添加压缩故障，叠加终端文字和双色调效果 |

## 预览与导出

导入照片后，点击模式封面进入编辑器。滚轮缩放，拖动画布平移。

- 按住 **空格** 查看原图，松开恢复效果。
- 开启 **分屏对比**，拖动分割线比较左右画面，双击分割线居中。
- 点击 **导出图片** 保存 PNG 或 JPEG。缩放和分屏不会影响导出结果。

[第三方组件与许可](THIRD_PARTY_NOTICES.md)
