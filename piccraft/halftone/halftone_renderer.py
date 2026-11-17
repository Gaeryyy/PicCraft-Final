"""离线 WebGL2 渲染桥，异步返回 PNG，不阻塞 Qt 事件循环。"""

from piccraft.paths import PROJECT_ROOT

import json
from pathlib import Path
from PySide6.QtCore import QObject, Slot, QTimer, QUrl, QBuffer, QIODevice, QByteArray
from PySide6.QtGui import QImage
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings, QWebEngineUrlRequestInterceptor


def image_data_url(image):
    buffer=QBuffer();buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer,"PNG"):
        raise ValueError("无法读取照片像素。")
    return "data:image/png;base64,"+bytes(buffer.data().toBase64()).decode("ascii")


class LocalOnly(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self,info):
        if info.requestUrl().scheme() not in ("file","qrc","data","about"):
            info.block(True)


class HalftoneRenderer(QObject):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.page=QWebEnginePage(self)
        self.page.setVisible(True)
        self.page.renderProcessTerminated.connect(
            lambda status,code:self.failed(f"网页渲染进程已退出（{code}），请重新进入半调模式。"))
        self.interceptor=LocalOnly(self)
        self.page.setUrlRequestInterceptor(self.interceptor)
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,False)
        self.channel=QWebChannel(self.page);self.channel.registerObject("renderer",self)
        self.page.setWebChannel(self.channel)
        self.initialized=False;self.error=None;self.closed=False
        self.queue=[];self.active=None;self.sequence=0;self.sent=set()
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.timeout.connect(self.timeout)
        self.timer.start(20000)
        self.page.loadFinished.connect(self.loaded)
        self.page.load(QUrl.fromLocalFile(str(PROJECT_ROOT/"assets/halftone/index.html")))

    def loaded(self,success):
        if not success:self.failed("半调渲染页面加载失败，请检查 assets/halftone 文件是否完整。")

    @Slot(str)
    def ready(self,message):
        if self.closed:return
        self.initialized=True;self.timer.stop();self.pump()

    @Slot(str)
    def failed(self,message):
        if self.closed:return
        self.error=message;self.timer.stop()
        jobs=([self.active] if self.active else [])+self.queue
        self.active=None;self.queue=[]
        for job in jobs:job[1](None,message)

    def timeout(self):
        self.failed("半调渲染超时。请检查 WebGL2 支持，并尝试较小图片或重新进入此模式。")

    def submit(self,source,data_url,width,height,uniforms,callback,preview=False,shader='dots',reference_width=None):
        if self.closed:return
        if self.error:
            callback(None,self.error);return
        self.sequence+=1
        payload=dict(id=self.sequence,source=source,width=width,height=height,uniforms=uniforms,
                     shader=shader,referenceWidth=reference_width or width)
        # 未提交的预览只保留最后一次，防止拖动滑块时堆积。
        if preview:self.queue=[job for job in self.queue if not job[3]]
        self.queue.append((payload,callback,data_url,preview));self.pump()

    def pump(self):
        if self.closed or not self.initialized or self.active or not self.queue:return
        self.active=self.queue.pop(0)
        payload,_,data_url,_=self.active
        if payload['source'] not in self.sent:payload['image']=data_url
        self.timer.start(30000)
        self.page.runJavaScript("window.renderPaper("+json.dumps(payload)+")")

    @Slot(int,str,str)
    def rendered(self,request_id,data_url,error):
        if self.closed or not self.active or self.active[0]['id']!=request_id:return
        job=self.active;self.active=None;self.timer.stop()
        image=None
        if not error:
            image=QImage.fromData(QByteArray.fromBase64(data_url.partition(',')[2].encode('ascii')))
            if image.isNull() or image.width()!=job[0]['width'] or image.height()!=job[0]['height']:
                image=None;error="渲染结果尺寸不正确。"
            else:self.sent.add(job[0]['source'])
        job[1](image,error)
        self.pump()

    def shutdown(self):
        self.closed=True;self.timer.stop();self.queue=[];self.active=None
        self.page.setWebChannel(None)
        self.page.deleteLater()
