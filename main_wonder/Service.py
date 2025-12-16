# python st_wonder_refactored.py
import asyncio
import concurrent.futures
import os
import sys
import time
import logging
import requests
import subprocess
import threading
import json
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple, Callable
from dataclasses import dataclass

from untitled import AudioRecorder, Audio_data_processing
from untitled.audio_process.bc_detector import WakeWordDetector

sys.path.append('/home/ailab/jetson_server/untitled/audio_process')
from untitled.audio_process.speaker_detector import SpeakerDetector

# ===================== 플레이어 설정 =====================
try:
    import speaker_player
    from speaker_player import play_audio_file
except Exception:
    speaker_player = None
    def play_audio_file(path):
        subprocess.run(["aplay", "-q", path], check=False)


# ===================== Config 클래스 =====================
@dataclass
class Config:
    """시스템 설정을 담는 클래스"""
    # 서버 엔드포인트
    SERVER_AUDIO_ENDPOINT: str = "http://10.0.0.80:20000/v1/ai-agent/text/"
    STT_SERVER_ENDPOINT: str = "http://10.0.0.110:8000/api/v1/stt-w2v2/"
    WAKE_TRIGGER_ENDPOINT: str = "http://11.0.0.1:8080/wake-trigger"
    APPROVAL_CHECK_ENDPOINT: str = "http://11.0.0.1:8080/approval-status"
    SESSION_END_ENDPOINT: str = "http://11.0.0.1:8080/session-end"
    PROACTIVE_SESSION_START_ENDPOINT: str = "http://11.0.0.1:8080/proactive-session-start"
    PROACTIVE_SESSION_END_ENDPOINT: str = "http://11.0.0.1:8080/proactive-session-end"
    
    # 타임아웃
    APPROVAL_TIMEOUT: int = 5
    COMMAND_RECORD_TIMEOUT: int = 5
    CALLBACK_TIMEOUT: int = 20
    
    # 오디오 설정
    DEVICE_ID: int = 3
    SAMPLE_RATE: int = 16000
    CHANNELS: int = 1
    SAMPWIDTH_BYTES: int = 2
    FRAME_SIZE: int = 640
    MODE: int = 3
    VAD_COUNT_WAKE: int = 5
    VAD_COUNT_UTT: int = 30
    
    # 파일 경로
    REC_DIR: Path = Path("./recordings")
    CALLBACK_DIR: Path = Path("/home/hdc/callback_audio")
    PROACTIVE_DIR: Path = Path("/home/hdc/proactive_audio")
    YES_WAV: Path = Path("yes.wav")
    WAIT_MP3: Path = Path("wait.mp3")
    END_MP3: Path = Path("end.mp3")
    
    # 화자 인식
    SPK_DICT: dict = None
    SPK_THRESHOLD: dict = None
    SPEAKER_MODEL_NAME: str = "ERes2NetV2"
    SPEAKER_NPZ_PATH: str = '/home/hdc/new_wonder/untitled/audio_process/speakerlab/ckpt/ERes2NetV2_all.npz'
    SPEAKER_EXCLUDE_KEYS: list = None
    
    def __post_init__(self):
        """초기화 후 디렉토리 생성 및 기본값 설정"""
        self.REC_DIR.mkdir(parents=True, exist_ok=True)
        self.CALLBACK_DIR.mkdir(parents=True, exist_ok=True)
        self.PROACTIVE_DIR.mkdir(parents=True, exist_ok=True)
        
        if self.SPK_DICT is None:
            self.SPK_DICT = {
                'sw': 1, 'bk': 2, 'jg': 3,
                'sk': -1, 'hi': -1, 'jy': -1, 'UNK': -1
            }
        
        if self.SPK_THRESHOLD is None:
            self.SPK_THRESHOLD = {
                'bk': 0.50, 'jg': 0.44, 'sw': 0.50,
                'sk': 0.34, 'jy': 0.36, 'hi': 0.42
            }
        
        if self.SPEAKER_EXCLUDE_KEYS is None:
            self.SPEAKER_EXCLUDE_KEYS = ['jy', 'hi', 'sk']
        
        # 장치 자동 탐지
        self.DEVICE_ID = self._find_britz_device()
    
    @staticmethod
    def _find_britz_device() -> int:
        """Britz 오디오 장치 자동 탐지"""
        try:
            result = subprocess.run(
                ["arecord", "-l"],
                capture_output=True,
                text=True,
                check=True
            )
            
            for line in result.stdout.split('\n'):
                if 'Britz' in line or 'BESTM30U' in line:
                    if 'card' in line:
                        parts = line.split()
                        for i, part in enumerate(parts):
                            if part == 'card' and i + 1 < len(parts):
                                card_num = parts[i + 1].rstrip(':')
                                print(f"[audio] Britz 장치 발견: card {card_num}")
                                return int(card_num)
            
            print("[warn] Britz 장치를 찾지 못했습니다. 기본값 3 사용")
            return 3
            
        except Exception as e:
            print(f"[error] 장치 탐색 실패: {e}, 기본값 3 사용")
            return 3


# ===================== SessionManager 클래스 =====================
class SessionManager:
    """세션 상태를 중앙 관리하는 클래스"""
    
    def __init__(self):
        self.conversation_in_progress = threading.Event()
        self.proactive_interrupt = threading.Event()
        self.current_reqid: Optional[str] = None
        self.is_proactive_session: bool = False
    
    def start_conversation(self, reqid: str, is_proactive: bool = False):
        """대화 세션 시작"""
        self.conversation_in_progress.set()
        self.current_reqid = reqid
        self.is_proactive_session = is_proactive
        print(f"[SESSION] 시작: {reqid} (proactive={is_proactive})")
    
    def end_conversation(self):
        """대화 세션 종료"""
        print(f"[SESSION] 종료: {self.current_reqid}")
        self.conversation_in_progress.clear()
        self.current_reqid = None
        self.is_proactive_session = False
    
    def is_active(self) -> bool:
        """현재 대화가 진행 중인지 확인"""
        return self.conversation_in_progress.is_set()
    
    def interrupt_for_proactive(self):
        """Proactive 요청으로 중단 신호"""
        self.proactive_interrupt.set()
        print("[SESSION] Proactive 중단 신호 설정")
    
    def clear_interrupt(self):
        """중단 신호 해제"""
        self.proactive_interrupt.clear()
    
    def should_stop(self) -> bool:
        """중단해야 하는지 확인"""
        return self.proactive_interrupt.is_set()


# ===================== AudioPlayer 클래스 =====================
class AudioPlayer:
    """오디오 재생을 담당하는 클래스"""
    
    def __init__(self, config: Config):
        self.config = config
    
    def play_wav(self, path: Path):
        """WAV 파일 재생"""
        if speaker_player and hasattr(speaker_player, "play_wav"):
            try:
                speaker_player.play_wav(str(path))
                return
            except Exception as e:
                print(f"[AudioPlayer] speaker_player 실패: {e}")
        subprocess.run(["aplay", "-q", str(path)], check=False)
    
    def play_audio_file(self, path: Path):
        """일반 오디오 파일 재생 (MP3 등)"""
        try:
            play_audio_file(str(path))
        except Exception as e:
            print(f"[AudioPlayer] 재생 실패: {e}")
    
    def play_yes(self):
        """yes.wav 재생"""
        self.play_wav(self.config.YES_WAV)
    
    def play_end(self):
        """end.mp3 재생"""
        self.play_audio_file(self.config.END_MP3)
    
    def play_wait_loop(self, stop_event: threading.Event):
        """대기음 반복 재생"""
        print("[AudioPlayer] 대기음 반복 재생 시작")
        while not stop_event.is_set():
            self.play_audio_file(self.config.WAIT_MP3)
            if stop_event.wait(0.1):
                break
        print("[AudioPlayer] 대기음 재생 종료")


# ===================== AudioRecorderWrapper 클래스 =====================
class AudioRecorderWrapper:
    """AudioRecorder를 감싸서 VAD 기능 제공"""
    
    def __init__(self, config: Config, session_manager: SessionManager):
        self.config = config
        self.session_manager = session_manager
    
    def record_with_vad(
        self,
        save_path: Path,
        count_limit: int,
        on_save_callback: Optional[Callable] = None,
        stop_evt: Optional[threading.Event] = None,
        timeout: Optional[float] = None
    ):
        """VAD 기반 녹음"""
        audio_processor = Audio_data_processing(
            save_path=str(save_path),
            channels=self.config.CHANNELS,
            sampwidth=self.config.SAMPWIDTH_BYTES,
            sample_rate=self.config.SAMPLE_RATE,
            count_limits=count_limit,
            mode=self.config.MODE,
            on_save_callback=on_save_callback,
        )

        audio_recorder = AudioRecorder(
            device=self.config.DEVICE_ID,
            sample_rate=self.config.SAMPLE_RATE,
            channels=self.config.CHANNELS,
            format="S16_LE",
            frame_size=self.config.FRAME_SIZE,
        )

        start_time = time.time() if timeout else None

        def process_frame(data):
            # Proactive 중단 체크
            if self.session_manager.should_stop():
                print(f"[AudioRecorder] proactive 요청 감지 → 녹음 중단")
                try:
                    audio_recorder.stop_recording()
                except Exception:
                    pass
                return
            
            # 타임아웃 체크
            if timeout and (time.time() - start_time) >= timeout:
                print(f"[AudioRecorder] 타임아웃 {timeout}초 도달 → 녹음 종료")
                try:
                    audio_recorder.stop_recording()
                except Exception:
                    pass
                return
            
            # 외부 중단 이벤트 체크
            if stop_evt is not None and stop_evt.is_set():
                try:
                    audio_recorder.stop_recording()
                except Exception:
                    pass
                return
            
            audio_processor.vad_counter(data)

        audio_recorder.start_recording(process_frame)

        # 녹음 완료 대기
        while True:
            if self.session_manager.should_stop():
                break
            if stop_evt is not None and stop_evt.is_set():
                break
            if timeout and (time.time() - start_time) >= timeout:
                break
            time.sleep(0.05)
        
        try:
            audio_recorder.stop_recording()
        except Exception:
            pass


# ===================== AudioManager 클래스 =====================
class AudioManager:
    """오디오 관련 기능을 통합 관리"""
    
    def __init__(self, config: Config, session_manager: SessionManager):
        self.config = config
        self.session_manager = session_manager
        self.player = AudioPlayer(config)
        self.recorder = AudioRecorderWrapper(config, session_manager)
        self.wake_detector = WakeWordDetector()
        self.speaker_detector = SpeakerDetector(config.SPEAKER_MODEL_NAME)
        
        # 화자 인식 데이터 로드
        self.speaker_dict = self.speaker_detector.load_npz_as_dict(
            config.SPEAKER_NPZ_PATH,
            exclude_keys=config.SPEAKER_EXCLUDE_KEYS
        )
    
    def record_wake_segment(self) -> Tuple[Path, float]:
        """웨이크워드 감지 및 녹음"""
        save_path = self.config.REC_DIR / "output.wav"
        stop_evt = threading.Event()
        detected_score = [0.0]

        def on_wake_saved(path: str):
            score, detected = self.wake_detector.detect(path)
            print(f"[wake word] detected={detected}, score={score:.4f}")
            if detected:
                detected_score[0] = score
                stop_evt.set()

        print("[AudioManager] 웨이크워드 대기 중...")
        self.recorder.record_with_vad(
            save_path,
            count_limit=self.config.VAD_COUNT_WAKE,
            on_save_callback=on_wake_saved,
            stop_evt=stop_evt
        )
        
        return save_path, detected_score[0]
    
    def record_command_segment(self) -> Tuple[Path, bool]:
        """사용자 명령어 녹음"""
        save_path = self.config.REC_DIR / "output2.wav"
        saved_evt = threading.Event()
        recording_saved = [False]

        def on_saved(path: str):
            print(f"[AudioManager] saved wav: {path}")
            recording_saved[0] = True
            saved_evt.set()

        print(f"[AudioManager] 사용자 발화 녹음 중... (최대 {self.config.COMMAND_RECORD_TIMEOUT}초)")
        start_time = time.time()
        self.recorder.record_with_vad(
            save_path,
            count_limit=self.config.VAD_COUNT_UTT,
            on_save_callback=on_saved,
            stop_evt=saved_evt,
            timeout=self.config.COMMAND_RECORD_TIMEOUT
        )
        
        elapsed = time.time() - start_time
        if not recording_saved[0] and elapsed >= self.config.COMMAND_RECORD_TIMEOUT:
            print(f"[AudioManager] {self.config.COMMAND_RECORD_TIMEOUT}초 타임아웃: 유효한 녹음 없음")
            return save_path, False
        
        return save_path, recording_saved[0]
    
    def detect_speaker(self, wav_path: Path) -> str:
        """화자 인식"""
        return self.speaker_detector.detect_spk(
            wav_path,
            self.speaker_dict,
            self.config.SPK_THRESHOLD
        )


# ===================== ServerClient 클래스 =====================
class ServerClient:
    """서버 통신을 전담하는 클래스"""
    
    def __init__(self, config: Config, session_manager: SessionManager):
        self.config = config
        self.session_manager = session_manager
    
    def send_wake_trigger(self, reqid: str, confidence_score: float) -> bool:
        """웨이크워드 감지 트리거 전송"""
        payload = {
            "reqid": reqid,
            "timestamp": datetime.utcnow().isoformat(),
            "event": "wake_detected",
            "confidence_score": confidence_score
        }
        try:
            print(f"[ServerClient] 웨이크 트리거 전송 (score={confidence_score:.4f})")
            resp = requests.post(
                self.config.WAKE_TRIGGER_ENDPOINT,
                json=payload,
                timeout=5
            )
            resp.raise_for_status()
            data = resp.json()
            print(f"[ServerClient] 트리거 응답: {data}")
            return data.get("ok", False)
        except Exception as e:
            print(f"[ServerClient] 트리거 전송 실패: {e}")
            return False
    
    def wait_for_approval(self, reqid: str, timeout: int = None) -> bool:
        """웨이크워드 허가 대기"""
        if timeout is None:
            timeout = self.config.APPROVAL_TIMEOUT
        
        print(f"[ServerClient] 허가 대기 중 (timeout={timeout}초)...")
        
        # 수집 윈도우 대기
        time.sleep(0.4)
        
        start = time.time()
        
        while time.time() - start < timeout:
            if self.session_manager.should_stop():
                print("[ServerClient] proactive 요청으로 중단")
                return False
            
            try:
                resp = requests.get(
                    self.config.APPROVAL_CHECK_ENDPOINT,
                    params={"reqid": reqid},
                    timeout=2
                )
                
                if resp.status_code == 200:
                    data = resp.json()
                    
                    if data.get("approved") is True:
                        print(f"[ServerClient] ✅ 허가 받음: {data}")
                        return True
                    elif data.get("approved") is False:
                        print(f"[ServerClient] ❌ 거부됨: {data}")
                        return False
                        
            except requests.exceptions.Timeout:
                pass
            except Exception as e:
                print(f"[ServerClient] 체크 오류: {e}")
            
            time.sleep(0.5)
        
        print(f"[ServerClient] 타임아웃 ({timeout}초 초과)")
        return False
    
    def send_to_stt(self, wav_path: Path) -> str:
        """STT 서버로 음성 파일 전송"""
        files = {"file": (wav_path.name, open(wav_path, "rb"), "audio/wav")}
        try:
            resp = requests.post(
                self.config.STT_SERVER_ENDPOINT,
                files=files,
                timeout=15,
                verify=False
            )
            resp.raise_for_status()
            data = resp.json()
            print(f"[ServerClient] STT 응답: {data}")
            return (data.get("result") or {}).get("text", "") or ""
        except Exception as e:
            print(f"[ServerClient] STT 전송 실패: {e}")
            return ""
        finally:
            try:
                files["file"][1].close()
            except Exception:
                pass
    
    def send_to_main_server(self, text: str, wav_path: Path, speaker: str) -> bool:
        """메인 서버로 텍스트 전송"""
        data = {
            "dong": "101",
            "userid": "wallpad",
            "ho": "101",
            "sitecode": "12345678",
            "callback_url": "http://11.0.0.8:10008/v1/callback",
            "house_type": "84",
            "reqid": datetime.utcnow().strftime("REQ-%Y%m%d%H%M%S"),
            "text": text,
            "danji_url": "http://10.0.1.1",
            "speaker": self.config.SPK_DICT.get(speaker, -1)
        }
        try:
            resp = requests.post(
                self.config.SERVER_AUDIO_ENDPOINT,
                data=data,
                timeout=20
            )
            response_data = resp.json()
            last_turn = response_data.get('last_turn', True)
            print(f"[ServerClient] 메인 서버 응답: last_turn={last_turn}")
            return last_turn
        except Exception as e:
            print(f"[ServerClient] 메인 서버 전송 실패: {e}")
            return True
    
    def send_session_end(self, reqid: str, reason: str = "conversation_complete") -> bool:
        """세션 종료 신호 전송"""
        payload = {
            "reqid": reqid,
            "reason": reason
        }
        try:
            print(f"[ServerClient] 세션 종료 전송 (reason={reason})")
            resp = requests.post(
                self.config.SESSION_END_ENDPOINT,
                json=payload,
                timeout=5
            )
            resp.raise_for_status()
            result = resp.json()
            print(f"[ServerClient] 세션 종료 성공: {result}")
            return result.get("ok", False)
        except Exception as e:
            print(f"[ServerClient] 세션 종료 실패: {e}")
            return False
    
    def start_proactive_session(self, reqid: str) -> bool:
        """Proactive 세션 시작 알림"""
        payload = {
            "reqid": reqid,
            "timestamp": datetime.utcnow().isoformat()
        }
        try:
            print(f"[ServerClient] Proactive 세션 시작 알림")
            resp = requests.post(
                self.config.PROACTIVE_SESSION_START_ENDPOINT,
                json=payload,
                timeout=5
            )
            resp.raise_for_status()
            result = resp.json()
            print(f"[ServerClient] Proactive 세션 시작 응답: {result}")
            return result.get("ok", False)
        except Exception as e:
            print(f"[ServerClient] Proactive 세션 시작 실패: {e}")
            return False
    
    def end_proactive_session(self, reqid: str) -> bool:
        """Proactive 세션 종료 알림"""
        payload = {
            "reqid": reqid,
            "timestamp": datetime.utcnow().isoformat()
        }
        try:
            print(f"[ServerClient] Proactive 세션 종료 알림")
            resp = requests.post(
                self.config.PROACTIVE_SESSION_END_ENDPOINT,
                json=payload,
                timeout=5
            )
            resp.raise_for_status()
            result = resp.json()
            print(f"[ServerClient] Proactive 세션 종료 응답: {result}")
            return result.get("ok", False)
        except Exception as e:
            print(f"[ServerClient] Proactive 세션 종료 실패: {e}")
            return False


# ===================== CallbackHandler 클래스 =====================
class CallbackHandler:
    """콜백 오디오 파일 대기 및 재생"""
    
    def __init__(self, config: Config, audio_player: AudioPlayer):
        self.config = config
        self.audio_player = audio_player
    
    def wait_and_play(self, timeout: int = None) -> Tuple[bool, bool]:
        """
        콜백 오디오 파일 대기 및 재생
        Returns: (audio_played: bool, last_turn: bool)
        """
        if timeout is None:
            timeout = self.config.CALLBACK_TIMEOUT
        
        print("[CallbackHandler] 콜백 대기 중...")
        start = time.time()
        baseline = {f.name for f in self.config.CALLBACK_DIR.glob("*.mp3")}

        while time.time() - start < timeout:
            now = {f.name for f in self.config.CALLBACK_DIR.glob("*.mp3")}
            new_files = now - baseline
            if new_files:
                latest = max(new_files, key=lambda fn: os.path.getmtime(self.config.CALLBACK_DIR / fn))
                fpath = self.config.CALLBACK_DIR / latest
                print(f"[CallbackHandler] 새 mp3 감지됨 → {fpath}")
                
                # 메타데이터 파일 확인
                meta_path = fpath.with_suffix('.meta')
                is_last_turn = True  # 기본값: 대화 종료
                
                if meta_path.exists():
                    try:
                        with open(meta_path, 'r') as f:
                            meta = json.load(f)
                            is_last_turn = meta.get('last_turn', True)
                            print(f"[CallbackHandler] 메타데이터 확인 → last_turn={is_last_turn}")
                    except Exception as e:
                        print(f"[CallbackHandler] 메타데이터 읽기 실패: {e}")
                else:
                    print(f"[CallbackHandler] 메타데이터 파일 없음, 기본값 사용")
                
                self.audio_player.play_audio_file(fpath)
                return True, is_last_turn
            
            time.sleep(0.5)

        print(f"[CallbackHandler] 콜백 타임아웃 ({timeout}초)")
        return False, True


# ===================== WakeWordHandler 클래스 =====================
class WakeWordHandler:
    """웨이크워드 감지 및 승인 처리"""
    
    def __init__(
        self,
        audio_manager: AudioManager,
        server_client: ServerClient,
        session_manager: SessionManager
    ):
        self.audio_manager = audio_manager
        self.server_client = server_client
        self.session_manager = session_manager
    
    def handle_wake_word(self) -> Optional[str]:
        """
        웨이크워드 감지 → 트리거 전송 → 승인 대기
        Returns: reqid (성공 시) or None (실패 시)
        """
        # 대화 진행 중이면 스킵
        if self.session_manager.is_active():
            print("[WakeWordHandler] 대화 진행 중 - 웨이크워드 스킵")
            return None
        
        # 1. 웨이크워드 녹음 및 감지
        wake_path, confidence = self.audio_manager.record_wake_segment()
        
        if confidence == 0.0:
            print("[WakeWordHandler] 웨이크워드 미감지")
            return None
        
        # 2. 트리거 전송
        reqid = datetime.utcnow().strftime("WAKE-%Y%m%d%H%M%S-%f")
        if not self.server_client.send_wake_trigger(reqid, confidence):
            print("[WakeWordHandler] 트리거 전송 실패")
            return None
        
        # 3. 승인 대기
        if not self.server_client.wait_for_approval(reqid):
            print("[WakeWordHandler] 승인 거부")
            return None
        
        print("[WakeWordHandler] ✅ 웨이크워드 처리 완료")
        return reqid


# ===================== ProactiveHandler 클래스 =====================
class ProactiveHandler:
    """Proactive 요청 감시 및 처리"""
    
    def __init__(
        self,
        config: Config,
        session_manager: SessionManager,
        audio_player: AudioPlayer,
        server_client: ServerClient
    ):
        self.config = config
        self.session_manager = session_manager
        self.audio_player = audio_player
        self.server_client = server_client
        self.request_queue = []
        self.queue_lock = threading.Lock()
        self.watcher_thread = None
    
    def start_watching(self):
        """디렉토리 감시 스레드 시작"""
        print("[ProactiveHandler] 감시 시작...")
        self.watcher_thread = threading.Thread(
            target=self._watch_directory,
            daemon=True
        )
        self.watcher_thread.start()
    
    def _watch_directory(self):
        """proactive_audio 디렉토리 감시"""
        print("[ProactiveHandler] 디렉토리 감시 스레드 실행 중...")
        baseline_files = set(f.name for f in self.config.PROACTIVE_DIR.glob("proactive_*.mp3"))
        
        while True:
            try:
                current_files = set(f.name for f in self.config.PROACTIVE_DIR.glob("proactive_*.mp3"))
                new_files = current_files - baseline_files
                
                if new_files:
                    for fname in new_files:
                        fpath = self.config.PROACTIVE_DIR / fname
                        
                        # 대화 진행 중이면 무시
                        if self.session_manager.is_active():
                            print(f"[ProactiveHandler] 대화 진행 중 - 무시: {fname}")
                            baseline_files.add(fname)
                            continue
                        
                        print(f"[ProactiveHandler] 🔔 새 파일 감지: {fname}")
                        
                        # 메타데이터 추출
                        try:
                            parts = fname.replace('.mp3', '').split('_')
                            dong = parts[3] if len(parts) > 3 else "unknown"
                            ho = parts[4] if len(parts) > 4 else "unknown"
                        except:
                            dong = "unknown"
                            ho = "unknown"
                        
                        # 메타데이터 파일 읽기
                        meta_path = fpath.with_suffix('.meta')
                        meta_data = {}
                        last_turn = True
                        
                        if meta_path.exists():
                            try:
                                with open(meta_path, 'r') as f:
                                    meta_data = json.load(f)
                                    last_turn = meta_data.get('last_turn', True)
                                    print(f"[ProactiveHandler] 메타데이터: {meta_data}")
                            except Exception as e:
                                print(f"[ProactiveHandler] 메타 읽기 실패: {e}")
                        
                        # 큐에 추가
                        request_data = {
                            "audio_path": fpath,
                            "dong": dong,
                            "ho": ho,
                            "timestamp": datetime.now(),
                            "metadata": meta_data,
                            "last_turn": last_turn
                        }
                        
                        with self.queue_lock:
                            self.request_queue.append(request_data)
                            print(f"[ProactiveHandler] 큐에 추가 (크기: {len(self.request_queue)})")
                        
                        self.session_manager.interrupt_for_proactive()
                        baseline_files.add(fname)
                
                time.sleep(0.5)
                
            except Exception as e:
                print(f"[ProactiveHandler] 감시 오류: {e}")
                import traceback
                traceback.print_exc()
                time.sleep(1)
    
    def process_request(self) -> Optional[str]:
        """
        큐에 있는 proactive 요청 처리
        Returns: reqid (성공 시) or None (실패 시)
        """
        # 큐에서 데이터 추출
        with self.queue_lock:
            if not self.request_queue:
                print("[ProactiveHandler] 큐가 비어있음")
                return None
            req_data = self.request_queue.pop(0)
        
        print(f"\n{'='*60}")
        print(f"[ProactiveHandler] 처리 시작")
        print(f"{'='*60}")
        
        reqid = datetime.utcnow().strftime("PROACTIVE-%Y%m%d%H%M%S-%f")
        
        # Proactive 세션 시작 알림
        if not self.server_client.start_proactive_session(reqid):
            print("[ProactiveHandler] 세션 시작 실패")
            return None
        
        self.session_manager.start_conversation(reqid, is_proactive=True)
        
        try:
            print(f"[ProactiveHandler] 🔊 yes.wav 재생")
            self.audio_player.play_yes()
            time.sleep(0.5)
            
            print(f"[ProactiveHandler] 🎵 안내 오디오 재생: {req_data['audio_path']}")
            self.audio_player.play_audio_file(req_data["audio_path"])
            print(f"[ProactiveHandler] ✅ 오디오 재생 완료")
            
        except Exception as e:
            print(f"[ProactiveHandler] 오디오 재생 실패: {e}")
            import traceback
            traceback.print_exc()
        finally:
            # last_turn 확인
            if req_data.get("last_turn", True):
                self.server_client.end_proactive_session(reqid)
                self.session_manager.end_conversation()
                print("[ProactiveHandler] 대화 종료 (last_turn=True)")
            else:
                print("[ProactiveHandler] 사용자 명령 대기로 전환 (last_turn=False)")
        
        return reqid


# ===================== CommandHandler 클래스 =====================
class CommandHandler:
    """명령어 처리 루프"""
    
    def __init__(
        self,
        audio_manager: AudioManager,
        server_client: ServerClient,
        callback_handler: CallbackHandler,
        session_manager: SessionManager
    ):
        self.audio_manager = audio_manager
        self.server_client = server_client
        self.callback_handler = callback_handler
        self.session_manager = session_manager
    
    async def process_command(self, session_reqid: str = None, is_proactive: bool = False):
        """명령어 녹음 → STT → 메인 서버 전송 → 콜백 대기"""
        
        # 세션이 이미 시작되지 않았으면 시작
        if not self.session_manager.is_active():
            self.session_manager.start_conversation(session_reqid, is_proactive)
        
        try:
            while True:
                if self.session_manager.should_stop():
                    print("[CommandHandler] proactive 요청 감지 → 중단")
                    return False
                
                # ========== 명령어 녹음 ==========
                cmd_path, recording_success = self.audio_manager.record_command_segment()
                
                if self.session_manager.should_stop():
                    print("[CommandHandler] 녹음 중 proactive 요청 → 중단")
                    return False
                
                if not recording_success:
                    print("[CommandHandler] 유효한 녹음 없음 → 종료")
                    self.audio_manager.player.play_end()
                    
                    # 세션 종료 알림
                    if session_reqid:
                        if is_proactive:
                            self.server_client.end_proactive_session(session_reqid)
                        else:
                            self.server_client.send_session_end(session_reqid, "no_valid_recording")
                    
                    return True
                
                print(f"[CommandHandler] 명령어 파일 저장: {cmd_path}")

                # ========== 대기음 시작 & 병렬 처리 ==========
                stop_wait_event = threading.Event()
                wait_thread = threading.Thread(
                    target=self.audio_manager.player.play_wait_loop,
                    args=(stop_wait_event,),
                    daemon=True
                )
                wait_thread.start()
                
                try:
                    print("[CommandHandler] 화자 인식 & STT 병렬 처리 시작...")
                    
                    loop = asyncio.get_event_loop()
                    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                        speaker_future = loop.run_in_executor(
                            executor,
                            self.audio_manager.detect_speaker,
                            cmd_path
                        )
                        stt_future = loop.run_in_executor(
                            executor,
                            self.server_client.send_to_stt,
                            cmd_path
                        )
                        
                        speaker, text = await asyncio.gather(speaker_future, stt_future)
                    
                    if self.session_manager.should_stop():
                        print("[CommandHandler] STT 처리 중 proactive 요청 → 중단")
                        return False
                    
                    print(f"[CommandHandler] Speaker: {speaker}")
                    print(f"[CommandHandler] STT 텍스트: {text}")
                    
                    if not text:
                        print("[CommandHandler] STT 결과 비어있음 → 다음 라운드")
                        continue

                    # ========== 메인 서버 전송 ==========
                    print("[CommandHandler] 메인 서버 전송...")
                    last_turn = self.server_client.send_to_main_server(text, cmd_path, speaker)
                    
                    # ========== 콜백 오디오 대기 및 재생 ==========
                    audio_played, is_last_turn = self.callback_handler.wait_and_play()
                    
                    stop_wait_event.set()
                    wait_thread.join(timeout=2)
                    
                    if audio_played:
                        print(f"[CommandHandler] 콜백 재생 완료 (last_turn={is_last_turn})")
                        
                        if is_last_turn:
                            print("[CommandHandler] ✅ 대화 종료 (last_turn=True)")
                            
                            # 세션 종료 알림
                            if session_reqid:
                                if is_proactive:
                                    self.server_client.end_proactive_session(session_reqid)
                                else:
                                    self.server_client.send_session_end(session_reqid, "conversation_complete")
                            return True
                        else:
                            print("[CommandHandler] ♻️ 다음 명령 대기 (last_turn=False)")
                            continue
                    else:
                        print("[CommandHandler] 콜백 타임아웃 → 종료")
                        self.audio_manager.player.play_end()
                        
                        # 세션 종료 알림
                        if session_reqid:
                            if is_proactive:
                                self.server_client.end_proactive_session(session_reqid)
                            else:
                                self.server_client.send_session_end(session_reqid, "timeout")
                        return True
                        
                finally:
                    stop_wait_event.set()
                    wait_thread.join(timeout=1)

        finally:
            self.session_manager.end_conversation()


# ===================== VoiceAssistantSystem 클래스 (메인 컨트롤러) =====================
class VoiceAssistantSystem:
    """음성 비서 시스템 전체를 관리하는 메인 클래스"""
    
    def __init__(self, config: Config = None):
        if config is None:
            config = Config()
        
        self.config = config
        
        # 핵심 컴포넌트 초기화
        self.session_manager = SessionManager()
        self.audio_manager = AudioManager(config, self.session_manager)
        self.server_client = ServerClient(config, self.session_manager)
        self.callback_handler = CallbackHandler(config, self.audio_manager.player)
        
        # 핸들러 초기화
        self.wake_handler = WakeWordHandler(
            self.audio_manager,
            self.server_client,
            self.session_manager
        )
        
        self.proactive_handler = ProactiveHandler(
            config,
            self.session_manager,
            self.audio_manager.player,
            self.server_client
        )
        
        self.command_handler = CommandHandler(
            self.audio_manager,
            self.server_client,
            self.callback_handler,
            self.session_manager
        )
    
    def run(self):
        """시스템 시작"""
        try:
            # 필수 파일 확인
            self._check_required_files()
            
            # Proactive 감시 시작
            self.proactive_handler.start_watching()
            time.sleep(1)
            
            print("[SYSTEM] 모든 서비스 준비 완료\n")
            
            # 메인 루프 실행
            asyncio.run(self._main_loop())
            
        except KeyboardInterrupt:
            print("\n[SYSTEM] 프로그램 종료")
        except Exception as e:
            print(f"\n[SYSTEM] 예외 발생: {e}")
            import traceback
            traceback.print_exc()
    
    def _check_required_files(self):
        """필수 파일 존재 확인"""
        if not self.config.YES_WAV.exists():
            print(f"[경고] YES_WAV 없음: {self.config.YES_WAV.resolve()}")
        if not self.config.WAIT_MP3.exists():
            print(f"[경고] WAIT_MP3 없음: {self.config.WAIT_MP3.resolve()}")
        if not self.config.END_MP3.exists():
            print(f"[경고] END_MP3 없음: {self.config.END_MP3.resolve()}")
    
    async def _main_loop(self):
        """메인 처리 루프"""
        while True:
            print("\n" + "="*40)
            print("--- New Cycle ---")
            print("="*40)
            
            # ========== Proactive 요청 처리 ==========
            if self.session_manager.should_stop():
                print("[MAIN] ★★★ Proactive 요청 감지됨 ★★★")
                
                # Proactive 처리
                reqid = self.proactive_handler.process_request()
                self.session_manager.clear_interrupt()
                
                # 세션 시작 실패 시
                if reqid is None:
                    print("[MAIN] Proactive 세션 시작 실패")
                    continue
                
                # last_turn=False면 명령어 대기
                print("[MAIN] Proactive 이후 명령어 대기 시작")
                await self.command_handler.process_command(
                    session_reqid=reqid,
                    is_proactive=True
                )
                continue
            
            # ========== 대화 진행 중이면 웨이크워드 감지 스킵 ==========
            if self.session_manager.is_active():
                print("[MAIN] 대화 진행 중 - 웨이크워드 스킵")
                time.sleep(0.5)
                continue
            
            # ========== 1. 웨이크워드 감지 ==========
            reqid = self.wake_handler.handle_wake_word()
            
            if reqid is None:
                print("[MAIN] 웨이크워드 처리 실패 → 다음 사이클")
                continue
            
            print("[MAIN] 웨이크워드 허가 완료 → 명령어 수신")

            # ========== 2. ACK 재생 ==========
            self.audio_manager.player.play_yes()
            
            # ========== 3. 명령어 처리 ==========
            await self.command_handler.process_command(
                session_reqid=reqid,
                is_proactive=False
            )


# ===================== 메인 실행 =====================
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    
    # Config 생성 (필요시 커스터마이징 가능)
    config = Config()
    
    # 시스템 시작
    system = VoiceAssistantSystem(config)
    system.run()