# 日语短剧本地中文字幕工具

当前只保留一条识别路线：

```text
faster-whisper 原模型 + 分段识别 + CUDA 优先 + 闪退/失败自动回退 CPU
```

## 使用顺序

第一次使用：

```text
安装CUDA字幕环境.lnk
检查字幕工具GPU.lnk
下载原模型-large-v3.lnk
```

正式处理视频：

```text
日语字幕工具-原模型CUDA优先.lnk
```

如果已经有 `.ja.srt`，只需要翻译中文字幕：

```text
只翻译已有日语SRT.lnk
```

## 默认设置

```text
识别模型: large-v3
识别精度: float16
原模型分段秒数: 1700
翻译设备: cuda
```

说明：

- `large-v3` 比 `medium` 更准，适合你说的识别不准问题。
- 工具会把音频按 1700 秒切块，每块单独启动 faster-whisper 子进程。
- 如果某一块 CUDA 原生库闪退，只会影响那个子进程，主程序会继续尝试其他 CUDA 精度，最后自动回退 CPU。
- 每块识别结果会按时间偏移拼回完整字幕。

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
