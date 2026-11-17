"""保留点阵结构，以边缘背景色去底；原始图片先备份再生成透明 PNG。"""
import hashlib
import json
from pathlib import Path
import shutil

import numpy as np
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
LIVE=ROOT/'assets/background_patterns'
ORIGINAL=ROOT/'assets/background_patterns_original'


def extract_alpha(image):
    rgb=np.asarray(image.convert('RGB'),dtype=np.float32)
    border=np.concatenate((rgb[0],rgb[-1],rgb[:,0],rgb[:,-1]))
    background=np.median(border,axis=0)
    # RGB 各通道相对背景的最大差值，同时适用于粉/黄等浅色图案和黑底亮线。
    distance=np.max(np.abs(rgb-background),axis=2)
    foreground=distance[distance>8]
    if not foreground.size:raise ValueError('未找到有效图案')
    strength=max(24.,float(np.percentile(foreground,98)))
    alpha=np.clip((distance-5.)/(strength-5.)*255.,0,255).astype(np.uint8)
    # 清除 JPEG 背景噪点，保留抗锯齿和浅色细线，不做膨胀或重绘。
    alpha[alpha<12]=0
    return alpha,background.tolist()


def main():
    ORIGINAL.mkdir(exist_ok=True)
    backed_up={path.stem for path in ORIGINAL.iterdir() if path.suffix.lower() in ('.jpg','.jpeg','.png','.webp','.bmp')}
    for source in sorted(LIVE.glob('*')):
        if source.suffix.lower() in ('.jpg','.jpeg','.png','.webp','.bmp'):
            backup=ORIGINAL/source.name
            if source.stem not in backed_up:
                shutil.copy2(source,backup)
                backed_up.add(source.stem)
    records=[]
    for source in sorted(ORIGINAL.iterdir()):
        if source.suffix.lower() not in ('.jpg','.jpeg','.png','.webp','.bmp'):continue
        image=Image.open(source)
        alpha,background=extract_alpha(image)
        rgba=np.zeros((*alpha.shape,4),dtype=np.uint8)
        rgba[:,:,3]=alpha
        destination=LIVE/(source.stem+'.png')
        Image.fromarray(rgba).save(destination)
        records.append({'name':source.stem,'source':source.name,'background_rgb':background,
                        'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
                        'png_sha256':hashlib.sha256(destination.read_bytes()).hexdigest()})
    # 同名旧图移出活动素材目录，避免同一个 icon 出现两遍。
    for record in records:
        old=LIVE/record['source']
        if old.suffix.lower()!='.png' and old.is_file():
            assert (ORIGINAL/old.name).read_bytes()==old.read_bytes()
            old.unlink()
    (ORIGINAL/'PROCESSING.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Prepared {len(records)} transparent PNGs; originals retained in {ORIGINAL}')


if __name__=='__main__':main()
