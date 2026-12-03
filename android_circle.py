"""Android camera/MediaRecorder bridge, no uploads. Permissions are requested by Flet UI.
Requires a physical Android device; desktop imports remain safe. Every error releases hardware.
"""
import os
import time
import threading


class CircleRecorder:
    def __init__(self):
        self.camera = self.recorder = self.surface = None
        self.path = None
        self.started = 0
        self.lock = threading.Lock()

    def start(self, path):
        from jnius import autoclass
        with self.lock:
            if self.recorder: raise RuntimeError('Запись уже идёт')
            self.path = path
            try:
                Camera=autoclass('android.hardware.Camera');Info=autoclass('android.hardware.Camera$CameraInfo')
                info=Info();index=0
                for i in range(Camera.getNumberOfCameras()):
                    Camera.getCameraInfo(i,info)
                    if info.facing==Info.CAMERA_FACING_FRONT:index=i;break
                self.camera=Camera.open(index)
                self.surface=autoclass('android.graphics.SurfaceTexture')(10)
                self.camera.setPreviewTexture(self.surface)
                params=self.camera.getParameters();sizes=params.getSupportedVideoSizes() or params.getSupportedPreviewSizes()
                candidates=[(s.width,s.height) for s in sizes.toArray() if s.width<=640 and s.height<=480]
                width,height=min(candidates,key=lambda s:abs(s[0]-320)+abs(s[1]-240)) if candidates else (320,240)
                self.camera.startPreview();self.camera.unlock()
                R=autoclass('android.media.MediaRecorder');r=R();self.recorder=r
                r.setCamera(self.camera);r.setAudioSource(1);r.setVideoSource(1)
                r.setOutputFormat(2)  # MPEG_4
                r.setAudioEncoder(3);r.setVideoEncoder(2)  # AAC / H264
                r.setVideoSize(width,height);r.setVideoFrameRate(15);r.setVideoEncodingBitRate(80000)
                r.setAudioSamplingRate(22050);r.setAudioEncodingBitRate(16000);r.setAudioChannels(1)
                Camera.getCameraInfo(index,info)
                r.setOrientationHint((info.orientation+180)%360 if info.facing==Info.CAMERA_FACING_FRONT else info.orientation)
                r.setOutputFile(path);r.setMaxDuration(40000);r.setMaxFileSize(590000)
                r.prepare();r.start();self.started=time.monotonic()
            except Exception:
                self._release();self._remove();raise

    def stop(self, cancel=False):
        with self.lock:
            if not self.recorder:return None
            try:
                self.recorder.stop()
            except Exception:
                cancel=True
            finally:
                self._release()
            if cancel or not self.path or not os.path.isfile(self.path) or not 0<os.path.getsize(self.path)<=600000:
                self._remove();return None
            return self.path

    def _release(self):
        for obj in (self.recorder,self.camera,self.surface):
            if obj is not None:
                try:obj.release()
                except Exception:pass
        self.recorder=self.camera=self.surface=None

    def _remove(self):
        if self.path:
            try:os.remove(self.path)
            except OSError:pass
