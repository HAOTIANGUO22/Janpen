import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

import tkinter as tk
from tkinter import filedialog, messagebox, ttk


DEFAULT_TRANSLATION_MODEL = "facebook/nllb-200-distilled-600M"

# Main processing uses local cached models only. Run download_models_medium.bat
# first when a model has not been cached yet.
os.environ.pop("HF_DATASETS_OFFLINE", None)
for proxy_key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ.pop(proxy_key, None)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")


@dataclass
class Segment:
    start: float
    end: float
    text: str


def run_command(args: List[str], log: Callable[[str], None]) -> None:
    log("运行: " + " ".join(quote_arg(a) for a in args))
    process = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert process.stdout is not None
    for line in process.stdout:
        line = line.strip()
        if line:
            log(line)
    code = process.wait()
    if code != 0:
        raise RuntimeError("命令执行失败，退出码: {}".format(code))


def quote_arg(value: str) -> str:
    if " " in value:
        return '"{}"'.format(value)
    return value


def check_ffmpeg() -> None:
    try:
        subprocess.run(["ffmpeg", "-version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    except Exception as exc:
        raise RuntimeError("没有找到 ffmpeg。请先安装 ffmpeg，或把 ffmpeg 加入 PATH。") from exc


def extract_audio(video_path: Path, audio_path: Path, log: Callable[[str], None]) -> None:
    run_command(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(audio_path),
        ],
        log,
    )


def transcribe_japanese(
    audio_path: Path,
    model_size: str,
    device: str,
    compute_type: str,
    log: Callable[[str], None],
) -> List[Segment]:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("缺少 faster-whisper。请先运行 install_requirements.bat。") from exc

    attempts = [(device, compute_type)]
    if device == "cuda":
        for fallback_compute in ("float16", "float32", "bfloat16"):
            if fallback_compute != compute_type:
                attempts.append(("cuda", fallback_compute))
        attempts.append(("cpu", "int8"))

    last_error = None
    for attempt_device, attempt_compute in attempts:
        try:
            log("加载日语识别模型: {} / {} / {}".format(model_size, attempt_device, attempt_compute))
            model = WhisperModel(
                model_size,
                device=attempt_device,
                compute_type=attempt_compute,
                local_files_only=True,
            )
            log("开始识别日语音频...")
            segments_iter, info = model.transcribe(
                str(audio_path),
                language="ja",
                task="transcribe",
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 700},
                beam_size=8,
                best_of=8,
                temperature=0.0,
                condition_on_previous_text=False,
            )
            return collect_transcription_segments(segments_iter, info, log)
        except Exception as exc:
            last_error = exc
            log("识别尝试失败: {} / {} -> {}".format(attempt_device, attempt_compute, exc))
            if attempt_device != "cuda":
                break
            log("切换到下一个识别模式继续尝试...")

    raise RuntimeError("日语识别失败: {}".format(last_error))


def transcribe_japanese_isolated(
    audio_path: Path,
    model_size: str,
    device: str,
    compute_type: str,
    chunk_seconds: int,
    log: Callable[[str], None],
) -> List[Segment]:
    chunk_seconds = max(60, int(chunk_seconds or 1700))
    chunks = split_wav_chunks(audio_path, chunk_seconds, log)
    try:
        all_segments = []
        for chunk_index, (chunk_path, chunk_offset) in enumerate(chunks, start=1):
            log("原模型分段识别: {}/{}，起点 {:.2f}s，长度上限 {}s".format(
                chunk_index, len(chunks), chunk_offset, chunk_seconds
            ))
            chunk_segments = transcribe_chunk_isolated(
                chunk_path,
                model_size,
                device,
                compute_type,
                log,
            )
            for segment in chunk_segments:
                all_segments.append(
                    Segment(
                        start=segment.start + chunk_offset,
                        end=segment.end + chunk_offset,
                        text=segment.text,
                    )
                )
        all_segments.sort(key=lambda segment: (segment.start, segment.end))
        return all_segments
    finally:
        if chunks:
            shutil.rmtree(chunks[0][0].parent, ignore_errors=True)


def split_wav_chunks(audio_path: Path, chunk_seconds: int, log: Callable[[str], None]):
    import wave

    chunks = []
    chunk_dir = Path(tempfile.mkdtemp(prefix="jp_fw_chunks_"))
    with wave.open(str(audio_path), "rb") as source:
        params = source.getparams()
        frame_rate = source.getframerate()
        total_frames = source.getnframes()
        frames_per_chunk = int(frame_rate * chunk_seconds)
        if frames_per_chunk <= 0:
            raise RuntimeError("无效分段秒数: {}".format(chunk_seconds))
        chunk_index = 0
        while True:
            start_frame = chunk_index * frames_per_chunk
            if start_frame >= total_frames:
                break
            source.setpos(start_frame)
            frames = source.readframes(min(frames_per_chunk, total_frames - start_frame))
            if not frames:
                break
            chunk_path = chunk_dir / "chunk_{:04d}.wav".format(chunk_index + 1)
            with wave.open(str(chunk_path), "wb") as target:
                target.setparams(params)
                target.writeframes(frames)
            chunks.append((chunk_path, start_frame / float(frame_rate)))
            chunk_index += 1
    log("已切分音频为 {} 段，每段最多 {} 秒。".format(len(chunks), chunk_seconds))
    return chunks


def transcribe_chunk_isolated(
    audio_path: Path,
    model_size: str,
    device: str,
    compute_type: str,
    log: Callable[[str], None],
) -> List[Segment]:
    attempts = [(device, compute_type)]
    if device == "cuda":
        for fallback_compute in ("float16", "float32", "bfloat16", "int8_float16", "int8"):
            if fallback_compute != compute_type:
                attempts.append(("cuda", fallback_compute))
        attempts.append(("cpu", "int8"))

    last_error = None
    for attempt_device, attempt_compute in attempts:
        with tempfile.NamedTemporaryFile(prefix="fw_segments_", suffix=".json", delete=False) as temp_file:
            output_json = Path(temp_file.name)
        try:
            log("启动 faster-whisper 子进程: {} / {} / {}".format(model_size, attempt_device, attempt_compute))
            cmd = [
                sys.executable,
                str(Path(__file__).resolve()),
                "--transcribe-worker",
                "--audio",
                str(audio_path),
                "--model",
                model_size,
                "--device",
                attempt_device,
                "--compute-type",
                attempt_compute,
                "--segments-json",
                str(output_json),
            ]
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            assert process.stdout is not None
            for line in process.stdout:
                line = line.strip()
                if line:
                    log("[faster-whisper] " + line)
            code = process.wait()
            if code == 0 and output_json.exists():
                data = json.loads(output_json.read_text(encoding="utf-8"))
                segments = [Segment(float(item["start"]), float(item["end"]), item["text"]) for item in data]
                if segments:
                    log("faster-whisper 子进程识别完成，共 {} 条。".format(len(segments)))
                    return segments
            last_error = "子进程退出码 {}".format(code)
            log("faster-whisper 子进程失败: {} / {} -> {}".format(attempt_device, attempt_compute, last_error))
        finally:
            try:
                output_json.unlink(missing_ok=True)
            except TypeError:
                if output_json.exists():
                    output_json.unlink()

        if attempt_device == "cuda":
            log("CUDA 路线失败或闪退，继续尝试下一个模式...")

    raise RuntimeError("faster-whisper 隔离识别失败: {}".format(last_error))


def collect_transcription_segments(segments_iter, info, log: Callable[[str], None]) -> List[Segment]:
    log("识别语言: {}，置信度: {:.2f}".format(info.language, info.language_probability))
    segments = []
    for item in segments_iter:
        text = normalize_space(item.text)
        if text:
            segments.append(Segment(start=float(item.start), end=float(item.end), text=text))
            log("[{:.2f}-{:.2f}] {}".format(item.start, item.end, text))
    if not segments:
        raise RuntimeError("没有识别到字幕片段。")
    return segments


def translate_segments(
    segments: List[Segment],
    model_name: str,
    device: str,
    batch_size: int,
    log: Callable[[str], None],
) -> List[Segment]:
    try:
        import torch
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
    except ImportError as exc:
        raise RuntimeError("缺少 transformers/torch/sentencepiece。请先运行 install_requirements.bat。") from exc

    log("加载日中翻译模型: {}".format(model_name))
    tokenizer = AutoTokenizer.from_pretrained(model_name, local_files_only=True)
    model = AutoModelForSeq2SeqLM.from_pretrained(model_name, local_files_only=True)
    is_nllb = "nllb" in model_name.lower()
    if is_nllb:
        tokenizer.src_lang = "jpn_Jpan"
        forced_bos_token_id = tokenizer.convert_tokens_to_ids("zho_Hans")
    else:
        forced_bos_token_id = None

    torch_device = "cpu"
    if device == "cuda" and torch.cuda.is_available():
        torch_device = "cuda"
    model.to(torch_device)
    model.eval()

    translated = []
    texts = [seg.text for seg in segments]
    log("开始翻译，共 {} 条字幕...".format(len(texts)))
    with torch.no_grad():
        for offset in range(0, len(texts), batch_size):
            batch = texts[offset : offset + batch_size]
            encoded = tokenizer(batch, return_tensors="pt", padding=True, truncation=True, max_length=256)
            encoded = {key: value.to(torch_device) for key, value in encoded.items()}
            generate_kwargs = {"max_new_tokens": 256, "num_beams": 4}
            if forced_bos_token_id is not None:
                generate_kwargs["forced_bos_token_id"] = forced_bos_token_id
            output = model.generate(**encoded, **generate_kwargs)
            decoded = tokenizer.batch_decode(output, skip_special_tokens=True)
            for source_seg, text in zip(segments[offset : offset + batch_size], decoded):
                zh = cleanup_chinese(text)
                translated.append(Segment(start=source_seg.start, end=source_seg.end, text=zh))
                log("[{}] {}".format(len(translated), zh))
    return translated


def write_srt(segments: List[Segment], path: Path) -> None:
    lines = []
    for index, segment in enumerate(segments, start=1):
        lines.append(str(index))
        lines.append("{} --> {}".format(format_srt_time(segment.start), format_srt_time(segment.end)))
        lines.append(segment.text)
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8-sig")


def read_srt(path: Path) -> List[Segment]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n").strip())
    segments = []
    for block in blocks:
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if len(lines) < 3:
            continue
        time_index = 1 if len(lines) > 1 and "-->" in lines[1] else 0
        if "-->" not in lines[time_index]:
            continue
        start_text, end_text = [part.strip() for part in lines[time_index].split("-->", 1)]
        subtitle_text = " ".join(lines[time_index + 1 :]).strip()
        if subtitle_text:
            segments.append(Segment(parse_srt_time(start_text), parse_srt_time(end_text), subtitle_text))
    if not segments:
        raise RuntimeError("没有从 SRT 中读取到字幕片段。")
    return segments


def parse_srt_time(value: str) -> float:
    match = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", value)
    if not match:
        raise ValueError("无效的 SRT 时间: {}".format(value))
    hours, minutes, seconds, milliseconds = [int(part) for part in match.groups()]
    return hours * 3600 + minutes * 60 + seconds + milliseconds / 1000.0


def format_srt_time(seconds: float) -> str:
    total_ms = max(0, int(round(seconds * 1000)))
    ms = total_ms % 1000
    total_seconds = total_ms // 1000
    sec = total_seconds % 60
    total_minutes = total_seconds // 60
    minute = total_minutes % 60
    hour = total_minutes // 60
    return "{:02d}:{:02d}:{:02d},{:03d}".format(hour, minute, sec, ms)


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def cleanup_chinese(text: str) -> str:
    text = normalize_space(text)
    text = text.replace(" ,", "，").replace(" .", "。").replace(" ?", "？").replace(" !", "！")
    return text


def make_softsub_mkv(video_path: Path, subtitle_path: Path, output_path: Path, log: Callable[[str], None]) -> None:
    run_command(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-i",
            str(subtitle_path),
            "-c",
            "copy",
            "-c:s",
            "srt",
            "-metadata:s:s:0",
            "language=chi",
            str(output_path),
        ],
        log,
    )


def burn_subtitle_mp4(video_path: Path, subtitle_path: Path, output_path: Path, log: Callable[[str], None]) -> None:
    escaped = escape_subtitle_filter_path(subtitle_path)
    run_command(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vf",
            "subtitles='{}'".format(escaped),
            "-c:v",
            "libx264",
            "-crf",
            "18",
            "-preset",
            "medium",
            "-c:a",
            "copy",
            str(output_path),
        ],
        log,
    )


def escape_subtitle_filter_path(path: Path) -> str:
    value = str(path.resolve()).replace("\\", "/")
    value = value.replace(":", "\\:")
    value = value.replace("'", "\\'")
    return value


def process_video(
    input_path: Path,
    output_dir: Path,
    whisper_model: str,
    translation_model: str,
    device: str,
    compute_type: str,
    batch_size: int,
    chunk_seconds: int,
    make_mkv: bool,
    burn_mp4: bool,
    log: Callable[[str], None],
) -> None:
    check_ffmpeg()
    input_path = input_path.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    base = input_path.stem
    ja_srt = output_dir / "{}.ja.srt".format(base)
    zh_srt = output_dir / "{}.zh.srt".format(base)
    mkv_path = output_dir / "{}.zh.mkv".format(base)
    mp4_path = output_dir / "{}.zh.burned.mp4".format(base)

    with tempfile.TemporaryDirectory(prefix="jp_subtitle_") as temp_dir:
        audio_path = Path(temp_dir) / "audio.wav"
        log("提取音频...")
        extract_audio(input_path, audio_path, log)
        log("faster-whisper 原模型路线：CUDA 优先，失败或闪退后自动回退 CPU。")
        ja_segments = transcribe_japanese_isolated(
            audio_path,
            whisper_model,
            device,
            compute_type,
            chunk_seconds,
            log,
        )
        write_srt(ja_segments, ja_srt)
        log("已写出日语字幕: {}".format(ja_srt))

    zh_segments = translate_segments(ja_segments, translation_model, device, batch_size, log)
    write_srt(zh_segments, zh_srt)
    log("已写出中文字幕: {}".format(zh_srt))

    if make_mkv:
        log("生成外挂中文字幕 MKV...")
        make_softsub_mkv(input_path, zh_srt, mkv_path, log)
        log("已写出: {}".format(mkv_path))

    if burn_mp4:
        log("压制中文字幕 MP4...")
        burn_subtitle_mp4(input_path, zh_srt, mp4_path, log)
        log("已写出: {}".format(mp4_path))

    log("全部完成。")


def process_srt_translation(
    srt_path: Path,
    output_dir: Path,
    translation_model: str,
    device: str,
    batch_size: int,
    video_path: Optional[Path],
    make_mkv: bool,
    burn_mp4: bool,
    log: Callable[[str], None],
) -> None:
    srt_path = srt_path.resolve()
    if str(output_dir).strip() in ("", "."):
        output_dir = srt_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    base = srt_path.stem
    if base.endswith(".ja"):
        base = base[:-3]
    zh_srt = output_dir / "{}.zh.srt".format(base)

    log("读取日语字幕: {}".format(srt_path))
    ja_segments = read_srt(srt_path)
    log("读取到 {} 条字幕，开始翻译。".format(len(ja_segments)))
    zh_segments = translate_segments(ja_segments, translation_model, device, batch_size, log)
    write_srt(zh_segments, zh_srt)
    log("已写出中文字幕: {}".format(zh_srt))

    if video_path and (make_mkv or burn_mp4):
        check_ffmpeg()
        video_path = video_path.resolve()
        if make_mkv:
            mkv_path = output_dir / "{}.zh.mkv".format(base)
            log("生成外挂中文字幕 MKV...")
            make_softsub_mkv(video_path, zh_srt, mkv_path, log)
            log("已写出: {}".format(mkv_path))
        if burn_mp4:
            mp4_path = output_dir / "{}.zh.burned.mp4".format(base)
            log("压制中文字幕 MP4...")
            burn_subtitle_mp4(video_path, zh_srt, mp4_path, log)
            log("已写出: {}".format(mp4_path))

    log("只翻译字幕流程完成。")


class SubtitleToolApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("日语短剧本地中文字幕工具")
        self.geometry("820x620")
        self.minsize(760, 560)

        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar(value=str(Path.cwd() / "subtitle_output"))
        self.model_var = tk.StringVar(value="large-v3")
        self.translation_model_var = tk.StringVar(value=DEFAULT_TRANSLATION_MODEL)
        self.device_var = tk.StringVar(value="cuda")
        self.compute_var = tk.StringVar(value="float16")
        self.batch_var = tk.IntVar(value=8)
        self.chunk_seconds_var = tk.IntVar(value=1700)
        self.mkv_var = tk.BooleanVar(value=True)
        self.burn_var = tk.BooleanVar(value=False)
        self.running = False

        self.build_ui()

    def build_ui(self) -> None:
        root = ttk.Frame(self, padding=16)
        root.pack(fill="both", expand=True)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(12, weight=1)

        ttk.Label(root, text="视频文件").grid(row=0, column=0, sticky="w", pady=5)
        self.path_row(root, 0, self.input_var, self.pick_video)

        ttk.Label(root, text="输出目录").grid(row=1, column=0, sticky="w", pady=5)
        self.path_row(root, 1, self.output_var, self.pick_output)

        ttk.Label(root, text="识别模型").grid(row=2, column=0, sticky="w", pady=5)
        ttk.Combobox(
            root,
            textvariable=self.model_var,
            values=("tiny", "base", "small", "medium", "large-v3"),
            state="readonly",
        ).grid(row=2, column=1, sticky="ew", pady=5)

        ttk.Label(root, text="翻译模型").grid(row=3, column=0, sticky="w", pady=5)
        ttk.Entry(root, textvariable=self.translation_model_var).grid(row=3, column=1, sticky="ew", pady=5)

        ttk.Label(root, text="翻译设备").grid(row=4, column=0, sticky="w", pady=5)
        ttk.Combobox(root, textvariable=self.device_var, values=("cpu", "cuda"), state="readonly").grid(
            row=4, column=1, sticky="ew", pady=5
        )

        ttk.Label(root, text="识别精度").grid(row=5, column=0, sticky="w", pady=5)
        ttk.Combobox(
            root,
            textvariable=self.compute_var,
            values=("float16", "float32", "bfloat16", "int8_float16", "int8"),
            state="readonly",
        ).grid(
            row=5, column=1, sticky="ew", pady=5
        )

        ttk.Label(root, text="批量").grid(row=6, column=0, sticky="w", pady=5)
        ttk.Spinbox(root, from_=1, to=32, textvariable=self.batch_var).grid(row=6, column=1, sticky="ew", pady=5)

        ttk.Label(root, text="原模型分段秒数").grid(row=7, column=0, sticky="w", pady=5)
        ttk.Spinbox(root, from_=300, to=3600, increment=100, textvariable=self.chunk_seconds_var).grid(
            row=7, column=1, sticky="ew", pady=5
        )

        ttk.Checkbutton(root, text="生成外挂中文字幕 MKV", variable=self.mkv_var).grid(row=8, column=1, sticky="w")
        ttk.Checkbutton(root, text="生成压制中文字幕 MP4", variable=self.burn_var).grid(row=9, column=1, sticky="w")

        ttk.Button(root, text="开始处理", command=self.start).grid(row=10, column=0, columnspan=2, sticky="ew", pady=10)

        self.log_box = tk.Text(root, wrap="word", height=16)
        self.log_box.grid(row=11, column=0, columnspan=2, sticky="nsew")
        self.log("选择视频后点击开始。第一次会下载本地模型，请耐心等待。")

    def path_row(self, root: ttk.Frame, row: int, variable: tk.StringVar, command: Callable[[], None]) -> None:
        frame = ttk.Frame(root)
        frame.grid(row=row, column=1, sticky="ew", pady=5)
        frame.columnconfigure(0, weight=1)
        ttk.Entry(frame, textvariable=variable).grid(row=0, column=0, sticky="ew")
        ttk.Button(frame, text="选择", command=command).grid(row=0, column=1, padx=(8, 0))

    def pick_video(self) -> None:
        path = filedialog.askopenfilename(
            title="选择日语短剧视频",
            filetypes=(("Video files", "*.mp4 *.mkv *.mov *.avi *.webm"), ("All files", "*.*")),
        )
        if path:
            self.input_var.set(path)

    def pick_output(self) -> None:
        path = filedialog.askdirectory(title="选择输出目录")
        if path:
            self.output_var.set(path)

    def log(self, message: str) -> None:
        if threading.current_thread() is not threading.main_thread():
            self.after(0, self.log, message)
            return
        self.log_box.insert("end", message + "\n")
        self.log_box.see("end")
        self.update_idletasks()

    def show_info(self, title: str, message: str) -> None:
        self.after(0, lambda: messagebox.showinfo(title, message))

    def show_error(self, title: str, message: str) -> None:
        self.after(0, lambda: messagebox.showerror(title, message))

    def start(self) -> None:
        if self.running:
            return
        input_path = Path(self.input_var.get().strip())
        if not input_path.is_file():
            messagebox.showerror("错误", "请选择有效的视频文件。")
            return
        self.running = True
        thread = threading.Thread(target=self.worker, daemon=True)
        thread.start()

    def worker(self) -> None:
        try:
            process_video(
                input_path=Path(self.input_var.get().strip()),
                output_dir=Path(self.output_var.get().strip()),
                whisper_model=self.model_var.get(),
                translation_model=self.translation_model_var.get().strip() or DEFAULT_TRANSLATION_MODEL,
                device=self.device_var.get(),
                compute_type=self.compute_var.get(),
                batch_size=int(self.batch_var.get()),
                chunk_seconds=int(self.chunk_seconds_var.get()),
                make_mkv=self.mkv_var.get(),
                burn_mp4=self.burn_var.get(),
                log=self.log,
            )
            self.show_info("完成", "字幕处理完成。")
        except Exception as exc:
            self.log("失败: {}".format(exc))
            self.show_error("失败", str(exc))
        finally:
            self.running = False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="本地识别日语短剧并翻译为中文字幕。")
    parser.add_argument("--transcribe-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--audio", help=argparse.SUPPRESS)
    parser.add_argument("--segments-json", help=argparse.SUPPRESS)
    parser.add_argument("--input", help="输入视频文件")
    parser.add_argument("--srt", help="已有日语 SRT；提供后只翻译字幕，不重新识别视频")
    parser.add_argument("--video", help="可选：与 --srt 配套，用于生成外挂/压制字幕视频")
    parser.add_argument("--output", default="subtitle_output", help="输出目录")
    parser.add_argument("--model", default="large-v3", help="Whisper 模型: tiny/base/small/medium/large-v3")
    parser.add_argument("--translation-model", default=DEFAULT_TRANSLATION_MODEL)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--compute-type", default="int8")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--chunk-seconds", type=int, default=1700, help="faster-whisper 原模型分段秒数")
    parser.add_argument("--make-mkv", action="store_true", help="生成外挂字幕 MKV")
    parser.add_argument("--burn-mp4", action="store_true", help="生成压制字幕 MP4")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.transcribe_worker:
        if not args.audio or not args.segments_json:
            raise SystemExit("--transcribe-worker requires --audio and --segments-json")
        segments = transcribe_japanese(
            audio_path=Path(args.audio),
            model_size=args.model,
            device=args.device,
            compute_type=args.compute_type,
            log=print,
        )
        Path(args.segments_json).write_text(
            json.dumps([segment.__dict__ for segment in segments], ensure_ascii=False),
            encoding="utf-8",
        )
        return

    if args.srt:
        process_srt_translation(
            srt_path=Path(args.srt),
            output_dir=Path(args.output),
            translation_model=args.translation_model,
            device=args.device,
            batch_size=args.batch_size,
            video_path=Path(args.video) if args.video else None,
            make_mkv=args.make_mkv,
            burn_mp4=args.burn_mp4,
            log=print,
        )
        return

    if not args.input:
        app = SubtitleToolApp()
        app.mainloop()
        return

    process_video(
        input_path=Path(args.input),
        output_dir=Path(args.output),
        whisper_model=args.model,
        translation_model=args.translation_model,
        device=args.device,
        compute_type=args.compute_type,
        batch_size=args.batch_size,
        chunk_seconds=args.chunk_seconds,
        make_mkv=args.make_mkv,
        burn_mp4=args.burn_mp4,
        log=print,
    )


if __name__ == "__main__":
    if sys.version_info < (3, 8):
        raise SystemExit("请使用 Python 3.8 或更高版本。")
    main()
