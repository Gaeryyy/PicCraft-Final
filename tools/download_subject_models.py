"""仅开发/安装时运行：下载固定版本、校验SHA-256；应用运行不联网。"""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT=Path(__file__).resolve().parents[1]/'assets/models'
MODELS=(
    ('Acly/MobileSAM','0d3b403339b4674a82493d5e97964dd78089ddc8','mobile_sam_image_encoder.onnx',
     '580f5fb648ea1062c0aabc26217aed56921985f03f0cbbd852bba81d760cc749'),
    ('Acly/MobileSAM','0d3b403339b4674a82493d5e97964dd78089ddc8','sam_mask_decoder_single.onnx',
     '93915fc7c993ab9d59ab8c9ccd3bce37f7509c81ab4150a74abd4d2abbd8570d'),
    ('opencv/opencv_zoo','d4938dfc9d4ec5d098bfa33e98b3f3345a236586','models/face_detection_yunet/face_detection_yunet_2023mar.onnx',
     '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'),
)


def main():
    ROOT.mkdir(exist_ok=True)
    records=[]
    for repo,revision,name,expected in MODELS:
        url=f'https://huggingface.co/{repo}/resolve/{revision}/{name}'
        destination=ROOT/Path(name).name
        if not destination.exists() or hashlib.sha256(destination.read_bytes()).hexdigest()!=expected:
            with urllib.request.urlopen(url,timeout=90) as response:data=response.read()
            assert hashlib.sha256(data).hexdigest()==expected,f'校验失败：{name}'
            destination.write_bytes(data)
        records.append(dict(file=destination.name,url=url,revision=revision,sha256=expected))
        print('Verified',destination.name,flush=True)
    (ROOT/'SUBJECT_MODELS.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
    resources={
        'YuNet-LICENSE.txt':'https://huggingface.co/opencv/opencv_zoo/resolve/d4938dfc9d4ec5d098bfa33e98b3f3345a236586/models/face_detection_yunet/LICENSE',
        'MobileSAM-README.md':'https://huggingface.co/Acly/MobileSAM/resolve/0d3b403339b4674a82493d5e97964dd78089ddc8/README.md',
        'MobileSAM-export.py.txt':'https://huggingface.co/Acly/MobileSAM/resolve/0d3b403339b4674a82493d5e97964dd78089ddc8/mobile_sam_encoder_onnx/onnx_image_encoder.py',
        'MobileSAM-LICENSE.txt':'https://raw.githubusercontent.com/ChaoningZhang/MobileSAM/master/LICENSE',
    }
    for name,url in resources.items():
        with urllib.request.urlopen(url,timeout=30) as response:(ROOT/name).write_bytes(response.read())


if __name__=='__main__':main()
