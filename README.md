# 日语动漫本地中文字幕工具

```text
faster-whisper模型 + 分段识别 + CUDA优先 + 失败回退CPU
```

## 使用顺序

第一次使用：

```text
安装CUDA字幕环境.lnk
检查字幕工具GPU.lnk
下载模型-large-v3.lnk
```

正式处理视频：

```text
日语字幕工具-CUDA优先.lnk
```

如果已经有 `.ja.srt`，只需要翻译中文字幕：

```text
只翻译已有日语SRT.lnk
```

## 默认设置

```text
识别模型: large-v3
识别精度: float16
模型分段秒数: 1700
翻译设备: cuda
```

## 输出文件

假设输入为 `episode.mp4`：

```text
episode.ja.srt
episode.zh.srt
episode.zh.mkv
episode.zh.burned.mp4
```

## 国内镜像

- Python 包：阿里云 PyPI 镜像
- PyTorch CUDA 12.8：阿里云 PyTorch wheel 镜像
- HuggingFace 模型：`https://hf-mirror.com`
