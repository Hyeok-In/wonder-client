import wave
import logging
import os
import torch
import numpy as np
from collections import deque

logger = logging.getLogger()

class Audio_data_processing:
    """
    WebRTC 버전과 동일한 호출 시그니처와 흐름 유지
      - __init__(..., count_limits=30, mode=3, on_save_callback=None)
      - vad_counter(data: bytes)
      - save_frames()

    내부 VAD만 Silero로 치환하고, 상태머신과 프리롤, 최소 길이 가드,
    히스테리시스를 적용해 불안정한 토글과 과도한 길이 저장을 방지합니다.
    """

    def __init__(self, save_path, channels=1, sampwidth=2, sample_rate=16000,
                 count_limits=100, mode=0, on_save_callback=None):
        # webrtc와 동일 멤버
        self.channels = channels
        self.sampwidth = sampwidth
        self.sample_rate = sample_rate
        self.count_limits = int(count_limits)  # 무음 프레임 허용 수
        self.mode = int(mode) if mode is not None else 0
        self.silent_count = 0
        self.on_save_callback = on_save_callback

        # 파일 저장 관련
        self.save_path = save_path
        # os.makedirs(self.save_path, exist_ok=True)
        # self.out_name = "output.wav"

        # ===== 세그먼트 상태 =====
        self.state = "IDLE"               # IDLE | RECORDING
        self.frames = []                  # RECORDING 동안 누적 버퍼(바이트 프레임 단위)
        self.segment_samples = 0          # 현재 세그먼트 길이(샘플 수)
        self.segment_had_speech = False   # 세그먼트 동안 음성 감지 여부

        # 프리롤 관리: 프레임 개수 기준으로 유지해야 하는데, 프레임 길이는 런타임에만 알 수 있으므로
        # 동적으로 cap을 계산해 적용합니다.
        self.pre_roll_ms = 1000 #300            # 시작 부분이 잘리지 않도록 300ms로 확대
        self._pre_roll_cap_frames = None  # 첫 프레임 길이를 보고 계산
        self.pre_roll = []                # 리스트로 두고 CAP 초과분을 수동 제거

        # 최소 저장 길이 및 최대 길이 하드캡
        self.min_segment_ms = 400
        self.max_segment_ms = 20*1000        # 비정상 길이 방지용 하드 캡

        # ===== Silero VAD 설정 =====
        # 시작/종료 이원 임계값으로 히스테리시스 적용
        mode = max(0, min(3, self.mode))
        start_map = [0.30, 0.40, 0.50, 0.70]
        self.start_thr = start_map[mode]
        self.stop_thr = max(0.30, self.start_thr - 0.20)  # 종료는 더 느슨하게

        # 무음으로 판단된 뒤 추가로 기다릴 패딩(ms)
        self.speech_pad_ms = 500 #120           # 한 음절이 끊기지 않도록 120ms로 증가

        # 확률 스무딩 윈도우 길이(ms)
        self.smooth_ms = 80

        torch.set_grad_enabled(False)
        self.device = torch.device("cpu")

        # Silero 모델 로드
        self.model, self.utils = torch.hub.load(
            repo_or_dir='snakers4/silero-vad',
            model='silero_vad',
            trust_repo=True
        )
        self.model.to(self.device).eval()
        if hasattr(self.model, "reset_states"):
            self.model.reset_states()

        # 스트리밍 판정용 내부 버퍼
        self._vad_buf = np.zeros(0, dtype=np.int16)
        self._silero_window = 512            # 16kHz 기준 약 32ms
        self._vad_buf_cap = self.sample_rate # 1초 유지

        # 런타임 프레임 길이 추정값(ms)
        self._last_frame_ms = 20

        # 확률 스무딩 버퍼(프레임 수로 설정)
        self._prob_q = deque(maxlen=4)  # 첫 프레임 전까지 임시

        # 연속 구간 카운터
        self._speech_run = 0
        self._silence_run = 0

        logger.debug(
            "Silero VAD initialized start_thr=%.2f stop_thr=%.2f pad=%dms window=%d",
            self.start_thr, self.stop_thr, self.speech_pad_ms, self._silero_window
        )

    # ===== webrtc 호환 메서드 =====
    def vad_counter(self, data: bytes):
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("vad_counter expects bytes")
        if self.sampwidth != 2:

            raise AssertionError("Only 16-bit PCM (sampwidth=2) is supported")

        # 프레임 길이(ms) 추정 및 프리롤 CAP 결정
        num_samples = len(data) // 2
        if num_samples > 0:
            self._last_frame_ms = max(1, int(round(num_samples * 1000.0 / self.sample_rate)))
            self._ensure_runtime_caps()

        # Silero 확률 산출 및 스무딩
        prob = self._silero_prob(data)
        self._prob_q.append(prob)
        p_smooth = float(np.mean(self._prob_q))

        # 히스테리시스 적용한 음성 여부
        is_speech = p_smooth >= (self.start_thr if self.state == "IDLE" else self.stop_thr)
        logger.debug(f"silero vad prob={prob:.3f} smooth={p_smooth:.3f} speech={is_speech}")

        # 연속 카운터 갱신
        if is_speech:
            self._speech_run += 1
            self._silence_run = 0
        else:
            self._silence_run += 1
            self._speech_run = 0

        if self.state == "IDLE":
            # 프리롤 유지
            self._append_with_cap(self.pre_roll, data)

            # 짧은 잡음을 걸러내기 위해 최소 연속 스피치 2프레임 요구
            start_burst = max(2, int(round(30 / max(self._last_frame_ms, 1))))
            if self._speech_run >= start_burst:
                # RECORDING 진입: 프리롤 붙이고 현재 프레임 추가
                self.state = "RECORDING"
                self.frames = list(self.pre_roll)
                self.frames.append(bytes(data))
                self.segment_samples = sum(len(b)//2 for b in self.frames)
                self.segment_had_speech = True
                self.silent_count = 0
                print("Speech detected REC start", end='\r', flush=True)
            else:
                print("Idle", end='\r', flush=True)
                return

        else:  # RECORDING
            self.frames.append(bytes(data))
            self.segment_samples += num_samples

            # 하드캡 초과 시 강제 저장
            seg_ms = int(round(self.segment_samples * 1000.0 / self.sample_rate))
            if seg_ms >= self.max_segment_ms:
                logger.debug("Segment hit hard cap. Forcing save.")
                self.save_frames()
                self._reset_segment()
                return

            if is_speech:
                self.segment_had_speech = True
                self.silent_count = 0
                print("Speech detected", end='\r', flush=True)
            else:
                # 무음 지속 길이에 패딩 적용
                pad_frames = max(0, int(round(self.speech_pad_ms / max(self._last_frame_ms, 1))))
                eff_limit = self.count_limits + pad_frames

                self.silent_count += 1
                print(f"Silent {self.silent_count}/{eff_limit}", end='\r', flush=True)

                if self.silent_count >= eff_limit:
                    # 세그먼트 종료 및 저장
                    self.save_frames()
                    self._reset_segment()

    def save_frames(self):
        if not self.frames:
            return

        # 길이 체크
        seg_ms = int(round(self.segment_samples * 1000.0 / self.sample_rate)) if self.segment_samples else 0
        if (not self.segment_had_speech) or (seg_ms < self.min_segment_ms):
            logger.debug("Segment dropped had_speech=%s len=%dms", self.segment_had_speech, seg_ms)
            self.frames.clear()
            return

        # out_path = os.path.join(self.save_path, self.out_name)
        out_path = self.save_path
        pcm = b"".join(self.frames)

        with wave.open(out_path, 'wb') as wf:
            wf.setnchannels(self.channels)
            wf.setsampwidth(self.sampwidth)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm)

        if callable(self.on_save_callback):
            try:
                self.on_save_callback(out_path)
            except Exception as e:
                logger.exception("on_save_callback failed: %s", e)

        self.frames.clear()

    # ===== 내부 유틸 =====
    def _reset_segment(self):
        self.state = "IDLE"
        self.segment_samples = 0
        self.segment_had_speech = False
        self.silent_count = 0
        self.pre_roll.clear()
        self._speech_run = 0
        self._silence_run = 0
        if hasattr(self.model, "reset_states"):
            self.model.reset_states()

    def _ensure_runtime_caps(self):
        # 프리롤 CAP 프레임 수와 스무딩 버퍼 길이를 프레임 길이에 맞춰 갱신
        if self._pre_roll_cap_frames is None:
            cap = max(1, int(round(self.pre_roll_ms / max(self._last_frame_ms, 1))))
            self._pre_roll_cap_frames = cap
        # 스무딩 버퍼 길이 갱신
        smooth_len = max(3, int(round(self.smooth_ms / max(self._last_frame_ms, 1))))
        if self._prob_q.maxlen != smooth_len:
            self._prob_q = deque(self._prob_q, maxlen=smooth_len)

    def _append_with_cap(self, lst, item):
        lst.append(bytes(item))
        if self._pre_roll_cap_frames is not None and len(lst) > self._pre_roll_cap_frames:
            overflow = len(lst) - self._pre_roll_cap_frames
            del lst[0:overflow]

    def _silero_prob(self, frame_bytes: bytes) -> float:
        # 내부 버퍼 누적
        frame_i16 = np.frombuffer(frame_bytes, dtype='<i2')
        if self._vad_buf.size == 0:
            self._vad_buf = frame_i16.copy()
        else:
            self._vad_buf = np.concatenate([self._vad_buf, frame_i16], axis=0)
        if self._vad_buf.size > self._vad_buf_cap:
            self._vad_buf = self._vad_buf[-self._vad_buf_cap:]

        if self._vad_buf.size < self._silero_window:
            return 0.0

        tail = self._vad_buf[-self._silero_window:]
        tail_f32 = (tail.astype(np.float32) / 32768.0)
        with torch.no_grad():
            t = torch.from_numpy(tail_f32).to(self.device)
            prob = float(self.model(t, self.sample_rate).item())
        return prob
