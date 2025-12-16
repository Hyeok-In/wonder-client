# python -m uvicorn callback_main_refactored:app --host 0.0.0.0 --port 10008

from fastapi import FastAPI, Request, HTTPException, File, UploadFile, Form
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, validator
from typing import Optional, Literal, Dict, Any, List
from dataclasses import dataclass, asdict
from pathlib import Path
import base64
import os
import time
import uuid
import logging
import json
import threading
from urllib.parse import unquote
from starlette.middleware.base import BaseHTTPMiddleware


# ===================== Config 클래스 =====================
@dataclass
class ServerConfig:
    """서버 설정"""
    AUDIO_SAVE_DIR: Path = Path("/home/hdc/callback_audio")
    PROACTIVE_AUDIO_DIR: Path = Path("/home/hdc/proactive_audio")
    LOG_FILE: Path = Path("/home/hdc/callback_server.log")
    HOST: str = "0.0.0.0"
    PORT: int = 10008
    
    def __post_init__(self):
        """디렉토리 생성"""
        self.AUDIO_SAVE_DIR.mkdir(parents=True, exist_ok=True)
        self.PROACTIVE_AUDIO_DIR.mkdir(parents=True, exist_ok=True)


# ===================== ConversationManager 클래스 =====================
class ConversationManager:
    """대화 상태를 중앙 관리"""
    
    def __init__(self):
        self._lock = threading.Lock()
        self._active_conversation_id: Optional[str] = None
        self._logger = logging.getLogger(__name__)
    
    def set_active(self, reqid: str) -> bool:
        """활성 대화 설정"""
        with self._lock:
            if self._active_conversation_id is not None:
                self._logger.warning(
                    f"[ConversationManager] 이미 활성 대화 있음: {self._active_conversation_id}"
                )
                return False
            
            self._active_conversation_id = reqid
            self._logger.info(f"[ConversationManager] 활성 대화 설정: {reqid}")
            return True
    
    def clear_active(self, reqid: str) -> bool:
        """활성 대화 해제"""
        with self._lock:
            if self._active_conversation_id == reqid:
                self._active_conversation_id = None
                self._logger.info(f"[ConversationManager] 활성 대화 해제: {reqid}")
                return True
            else:
                self._logger.warning(
                    f"[ConversationManager] 대화 ID 불일치 - "
                    f"현재: {self._active_conversation_id}, 요청: {reqid}"
                )
                return False
    
    def is_active(self) -> bool:
        """대화 진행 중인지 확인"""
        with self._lock:
            return self._active_conversation_id is not None
    
    def get_active_id(self) -> Optional[str]:
        """현재 활성 대화 ID 반환"""
        with self._lock:
            return self._active_conversation_id


# ===================== DataPrinter 클래스 =====================
class DataPrinter:
    """데이터를 포맷팅하여 출력"""
    
    @staticmethod
    def print_callback_data(data: Dict[str, Any], source: str = "CALLBACK"):
        """콜백 데이터 출력"""
        print("\n" + "="*40)
        print(f"[{source} 데이터 수신] {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*40)
        
        # 기본 정보
        print(f"📍 위치: {data.get('dong', 'N/A')}동 {data.get('ho', 'N/A')}호")
        print(f"🆔 REQID: {data.get('reqid', 'N/A')}")
        print(f"📝 타입: {data.get('type', 'N/A')}")
        print(f"💬 결과: {data.get('result', 'N/A')}")
        
        # last_turn 정보
        last_turn = data.get('last_turn', 'N/A')
        last_turn_emoji = (
            "✅ 대화 종료" if last_turn is True
            else "♻️ 대화 계속" if last_turn is False
            else "❓ 미지정"
        )
        print(f"🔄 Last Turn: {last_turn} {last_turn_emoji}")
        
        # 버전 정보
        version = data.get('version', {})
        if version:
            print(f"📦 버전: STT={version.get('stt', 'N/A')}, "
                  f"TTS={version.get('tts', 'N/A')}, "
                  f"Agent={version.get('agent', 'N/A')}")
        
        print("="*40 + "\n")
    
    @staticmethod
    def print_wake_approval(reqid: str, device_id: str, confidence: float, approved: bool):
        """웨이크워드 승인 요청 출력"""
        print("\n" + "="*40)
        print(f"[웨이크워드 승인 요청] {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*40)
        print(f"🆔 REQID: {reqid}")
        print(f"📱 Device: {device_id}")
        print(f"📊 Score: {confidence}")
        print(f"{'✅ 승인' if approved else '❌ 거부'}")
        print("="*40 + "\n")
    
    @staticmethod
    def print_conversation_end(reqid: str, device_id: str):
        """대화 종료 신호 출력"""
        print("\n" + "="*40)
        print(f"[대화 종료 신호] {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*40)
        print(f"🆔 REQID: {reqid}")
        print(f"📱 Device: {device_id}")
        print("="*40 + "\n")
    
    @staticmethod
    def print_proactive(dong: str, ho: str, house_type: str, 
                       room_num: str, last_turn: bool, filename: str):
        """Proactive 요청 출력"""
        print("\n" + "="*40)
        print(f"[PROACTIVE 요청 수신] {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*40)
        print(f"📍 위치: {dong}동 {ho}호")
        print(f"🏠 Type: {house_type}")
        print(f"🚪 Room: {room_num}")
        print(f"🔄 Last Turn: {last_turn} {'✅ 종료' if last_turn else '♻️ 계속'}")
        print(f"📁 File: {filename}")
        print("="*40 + "\n")
    
    @staticmethod
    def print_raw_request(path: str, content_type: str, body_size: int, preview: bytes):
        """원본 요청 출력"""
        print("\n" + "🔍 " + "="*40)
        print(f"[원본 요청 수신] {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"Path: {path}")
        print(f"Content-Type: {content_type}")
        print(f"Body 크기: {body_size} bytes")
        print(f"Body 미리보기: {preview[:300]}...")
        print("="*40 + "\n")


# ===================== FileManager 클래스 =====================
class FileManager:
    """파일 저장 및 메타데이터 관리"""
    
    def __init__(self, config: ServerConfig):
        self.config = config
        self._logger = logging.getLogger(__name__)
    
    def save_audio(self, audio_bytes: bytes, reqid: str, 
                   base_dir: Path = None, prefix: str = "") -> tuple[Path, Path]:
        """
        오디오 파일 저장
        Returns: (audio_path, meta_path)
        """
        if base_dir is None:
            base_dir = self.config.AUDIO_SAVE_DIR
        
        ts = time.strftime("%Y%m%d-%H%M%S")
        fname = f"{prefix}{ts}_{reqid}_{uuid.uuid4().hex[:8]}.mp3"
        audio_path = base_dir / fname
        
        with open(audio_path, "wb") as f:
            f.write(audio_bytes)
        
        self._logger.info(
            f"[FileManager] 오디오 저장: {audio_path} ({len(audio_bytes)} bytes)"
        )
        
        return audio_path, audio_path.with_suffix('.meta')
    
    def save_metadata(self, meta_path: Path, data: Dict[str, Any]):
        """메타데이터 파일 저장"""
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        
        self._logger.info(
            f"[FileManager] 메타데이터 저장: {meta_path} "
            f"(last_turn={data.get('last_turn')})"
        )
    
    def decode_base64_audio(self, b64_string: str) -> bytes:
        """Base64 오디오 디코딩"""
        # data:audio/... 형식 처리
        if b64_string.startswith("data:"):
            comma_idx = b64_string.find(",")
            if comma_idx != -1:
                b64_string = b64_string[comma_idx + 1:]
        
        return base64.b64decode(b64_string, validate=True)


# ===================== Pydantic Models =====================
class Version(BaseModel):
    stt: float
    tts: float
    agent: float


class BaseCallback(BaseModel):
    sitecode: str
    dong: str
    ho: str
    house_type: str
    twinid: str
    type: Literal["stt", "tts"]
    reqid: str
    result: str
    version: Version
    last_turn: Optional[bool] = True


class TTSCallback(BaseCallback):
    audio: Optional[str] = None


# ===================== Request Parsers =====================
class RequestParser:
    """요청 데이터 파싱"""
    
    @staticmethod
    def parse_version(version_val: Any) -> Dict[str, float]:
        """버전 정보 파싱"""
        try:
            if isinstance(version_val, str):
                version_val = json.loads(version_val)
            return {
                "stt": float(version_val.get("stt", 0)),
                "tts": float(version_val.get("tts", 0)),
                "agent": float(version_val.get("agent", 0)),
            }
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid version format: {e}"
            )
    
    @staticmethod
    def parse_last_turn(value: Any) -> bool:
        """last_turn 값 파싱"""
        if value is None:
            return True
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ('true', '1', 'yes')
        return bool(value)


# ===================== CallbackProcessor 클래스 =====================
class CallbackProcessor:
    """콜백 요청 처리"""
    
    def __init__(self, config: ServerConfig, file_manager: FileManager):
        self.config = config
        self.file_manager = file_manager
        self._logger = logging.getLogger(__name__)
    
    async def process_callback(
        self,
        payload: TTSCallback,
        saved_files: Optional[List[Path]] = None
    ) -> JSONResponse:
        """콜백 데이터 처리"""
        self._logger.info(
            f"[CallbackProcessor] reqid={payload.reqid} "
            f"type={payload.type} result={payload.result}"
        )
        
        saved_audio_path: Optional[Path] = None
        meta_path: Optional[Path] = None
        
        # TTS 오디오 처리
        if payload.type == "tts" and payload.audio:
            try:
                audio_bytes = self.file_manager.decode_base64_audio(payload.audio)
                saved_audio_path, meta_path = self.file_manager.save_audio(
                    audio_bytes,
                    payload.reqid
                )
                
                # 메타데이터 저장
                meta_data = {
                    'sitecode': payload.sitecode,
                    'dong': payload.dong,
                    'ho': payload.ho,
                    'house_type': payload.house_type,
                    'twinid': payload.twinid,
                    'reqid': payload.reqid,
                    'result': payload.result,
                    'last_turn': payload.last_turn,
                    'timestamp': time.strftime("%Y%m%d-%H%M%S"),
                    'filename': saved_audio_path.name
                }
                
                self.file_manager.save_metadata(meta_path, meta_data)
                
            except Exception as e:
                self._logger.exception("[CallbackProcessor] 오디오 처리 실패")
                raise HTTPException(
                    status_code=400,
                    detail=f"Audio processing error: {e}"
                )
        
        return JSONResponse({
            "ok": True,
            "type": payload.type,
            "reqid": payload.reqid,
            "saved_audio": bool(saved_audio_path or saved_files),
            "saved_audio_path": str(saved_audio_path) if saved_audio_path else None,
            "saved_files": [str(p) for p in (saved_files or [])],
            "meta_path": str(meta_path) if meta_path else None
        })
    
    async def process_multipart(
        self,
        form_data: Any,
        parser: RequestParser
    ) -> tuple[Dict[str, Any], List[Path], List[Path]]:
        """Multipart form 데이터 처리"""
        version_val = form_data.get("version") or "{}"
        last_turn = parser.parse_last_turn(form_data.get("last_turn"))
        
        data_dict = {
            "sitecode": form_data.get("sitecode"),
            "dong": form_data.get("dong"),
            "ho": form_data.get("ho"),
            "house_type": form_data.get("house_type") or "main",
            "twinid": form_data.get("twinid") or form_data.get("userid"),
            "type": form_data.get("type"),
            "reqid": form_data.get("reqid"),
            "result": form_data.get("result") or form_data.get("msg"),
            "version": parser.parse_version(version_val),
            "last_turn": last_turn,
        }
        
        saved_paths = []
        meta_paths = []
        
        # 오디오 파일 처리
        for key, value in form_data.multi_items():
            if hasattr(value, "filename") and value.filename:
                content = await value.read()
                if content:
                    audio_path, meta_path = self.file_manager.save_audio(
                        content,
                        data_dict['reqid'],
                        prefix=f"{key}_"
                    )
                    saved_paths.append(audio_path)
                    
                    # 메타데이터 저장
                    meta_data = {
                        'sitecode': data_dict['sitecode'],
                        'dong': data_dict['dong'],
                        'ho': data_dict['ho'],
                        'house_type': data_dict['house_type'],
                        'twinid': data_dict['twinid'],
                        'reqid': data_dict['reqid'],
                        'result': data_dict['result'],
                        'last_turn': data_dict['last_turn'],
                        'timestamp': time.strftime("%Y%m%d-%H%M%S"),
                        'filename': audio_path.name,
                        'field_name': key
                    }
                    
                    self.file_manager.save_metadata(meta_path, meta_data)
                    meta_paths.append(meta_path)
        
        return data_dict, saved_paths, meta_paths


# ===================== ProactiveHandler 클래스 =====================
class ProactiveHandler:
    """Proactive 요청 처리"""
    
    def __init__(self, config: ServerConfig, file_manager: FileManager):
        self.config = config
        self.file_manager = file_manager
        self._logger = logging.getLogger(__name__)
    
    async def handle_proactive(
        self,
        sitecode: str,
        dong: str,
        ho: str,
        house_type: str,
        room_num: str,
        last_turn: bool,
        audio_file: UploadFile
    ) -> JSONResponse:
        """Proactive 요청 처리"""
        
        DataPrinter.print_proactive(
            dong, ho, house_type, room_num, last_turn, audio_file.filename
        )
        
        self._logger.info(
            f"[ProactiveHandler] 요청 수신: dong={dong}, ho={ho}, "
            f"house_type={house_type}, room_num={room_num}, last_turn={last_turn}"
        )
        
        try:
            # 오디오 파일 저장
            content = await audio_file.read()
            audio_path, meta_path = self.file_manager.save_audio(
                content,
                f"{dong}_{ho}",
                base_dir=self.config.PROACTIVE_AUDIO_DIR,
                prefix="proactive_"
            )
            
            # 메타데이터 저장
            meta_data = {
                'sitecode': sitecode,
                'dong': dong,
                'ho': ho,
                'house_type': house_type,
                'room_num': room_num,
                'last_turn': last_turn,
                'timestamp': time.strftime("%Y%m%d-%H%M%S"),
                'filename': audio_path.name
            }
            
            self.file_manager.save_metadata(meta_path, meta_data)
            
            return JSONResponse({
                "status": "success",
                "message": "Proactive request received",
                "saved_path": str(audio_path),
                "meta_path": str(meta_path),
                "last_turn": last_turn
            })
            
        except Exception as e:
            self._logger.exception("[ProactiveHandler] 처리 중 오류")
            raise HTTPException(
                status_code=500,
                detail=f"Proactive processing error: {e}"
            )


# ===================== Middleware =====================
class NormalizePathMiddleware(BaseHTTPMiddleware):
    """경로 정규화 미들웨어"""
    
    async def dispatch(self, request: Request, call_next):
        path = request.scope.get("path", "")
        cleaned = unquote(path).replace("\r", "").replace("\n", "")
        while "//" in cleaned:
            cleaned = cleaned.replace("//", "/")
        request.scope["path"] = cleaned
        return await call_next(request)


# ===================== FastAPI 앱 초기화 =====================
def create_app(config: ServerConfig = None) -> FastAPI:
    """FastAPI 앱 생성"""
    if config is None:
        config = ServerConfig()
    
    # 로깅 설정
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(config.LOG_FILE, mode="a"),
            logging.StreamHandler()
        ]
    )
    
    app = FastAPI(title="Wonder Callback Receiver")
    
    # 미들웨어
    app.add_middleware(NormalizePathMiddleware)
    
    # 핵심 컴포넌트
    conversation_manager = ConversationManager()
    file_manager = FileManager(config)
    callback_processor = CallbackProcessor(config, file_manager)
    proactive_handler = ProactiveHandler(config, file_manager)
    request_parser = RequestParser()
    
    # ===================== 라우트 정의 =====================
    
    @app.post("/v1/conversation/end")
    async def receive_conversation_end(request: Request):
        """대화 종료 신호 수신"""
        try:
            data = await request.json()
            reqid = data.get("reqid")
            device_id = data.get("device_id", "unknown")
            
            DataPrinter.print_conversation_end(reqid, device_id)
            
            if not reqid:
                logging.warning("[CONVERSATION END] reqid 누락")
                return JSONResponse(
                    {"ok": False, "error": "reqid required"},
                    status_code=400
                )
            
            logging.info(
                f"[CONVERSATION END] 수신 - reqid={reqid}, device_id={device_id}"
            )
            conversation_manager.clear_active(reqid)
            
            return JSONResponse({
                "ok": True,
                "message": "Conversation ended",
                "reqid": reqid
            })
            
        except Exception as e:
            logging.exception("[CONVERSATION END] 처리 중 오류")
            return JSONResponse(
                {"ok": False, "error": str(e)},
                status_code=500
            )
    
    @app.post("/v1/wake/approval")
    async def request_wake_approval(request: Request):
        """웨이크워드 승인 요청"""
        try:
            data = await request.json()
            reqid = data.get("reqid")
            device_id = data.get("device_id", "unknown")
            confidence_score = data.get("confidence_score", 0.0)
            
            if not reqid:
                return JSONResponse(
                    {"approved": False, "reason": "reqid required"},
                    status_code=400
                )
            
            # 활성 대화가 있으면 거부
            if conversation_manager.is_active():
                active_id = conversation_manager.get_active_id()
                
                DataPrinter.print_wake_approval(
                    reqid, device_id, confidence_score, False
                )
                
                logging.info(
                    f"[WAKE APPROVAL] 거부 - 활성 대화 있음 "
                    f"(active={active_id}, request={reqid})"
                )
                
                return JSONResponse({
                    "approved": False,
                    "reason": "conversation_in_progress",
                    "active_conversation_id": active_id,
                    "reqid": reqid
                })
            
            # 승인
            DataPrinter.print_wake_approval(
                reqid, device_id, confidence_score, True
            )
            
            logging.info(
                f"[WAKE APPROVAL] 승인 - reqid={reqid}, "
                f"device={device_id}, score={confidence_score}"
            )
            
            conversation_manager.set_active(reqid)
            
            return JSONResponse({
                "approved": True,
                "reqid": reqid,
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
            })
            
        except Exception as e:
            logging.exception("[WAKE APPROVAL] 처리 중 오류")
            return JSONResponse(
                {"approved": False, "error": str(e)},
                status_code=500
            )
    
    @app.post("/v1/proactive")
    async def receive_proactive(
        sitecode: str = Form(...),
        dong: str = Form(...),
        ho: str = Form(...),
        house_type: str = Form(...),
        room_num: str = Form(...),
        last_turn: bool = Form(default=True),
        audio_file: UploadFile = File(...)
    ):
        """Proactive 요청 수신"""
        return await proactive_handler.handle_proactive(
            sitecode, dong, ho, house_type, room_num, last_turn, audio_file
        )
    
    @app.post("/v1/callback")
    async def receive_callback(request: Request):
        """콜백 데이터 수신"""
        ct = request.headers.get("content-type", "").lower()
        raw_body = await request.body()
        
        DataPrinter.print_raw_request(
            request.url.path, ct, len(raw_body), raw_body
        )
        
        logging.info(f"[CALLBACK RAW BODY] preview={raw_body[:200]}")
        
        data_dict = None
        saved_paths = []
        meta_paths = []
        
        # Multipart form 데이터 처리
        if "multipart/form-data" in ct:
            form = await request.form()
            data_dict, saved_paths, meta_paths = await callback_processor.process_multipart(
                form, request_parser
            )
            DataPrinter.print_callback_data(data_dict, "CALLBACK-MULTIPART")
        
        # JSON 데이터 처리
        else:
            try:
                data = await request.json()
            except Exception as e:
                logging.exception("[CALLBACK] invalid JSON body")
                return JSONResponse(
                    {"ok": False, "error": f"invalid JSON: {e}"},
                    status_code=400
                )
            
            version_val = data.get("version")
            last_turn = request_parser.parse_last_turn(data.get("last_turn"))
            
            data_dict = {
                "sitecode": data.get("sitecode"),
                "dong": data.get("dong"),
                "ho": data.get("ho"),
                "house_type": data.get("house_type") or "main",
                "twinid": data.get("twinid") or data.get("userid"),
                "type": data.get("type"),
                "reqid": data.get("reqid"),
                "result": data.get("result") or data.get("msg"),
                "version": request_parser.parse_version(version_val),
                "audio": data.get("audio"),
                "last_turn": last_turn,
            }
            
            DataPrinter.print_callback_data(data_dict, "CALLBACK-JSON")
        
        # Payload 검증
        try:
            payload = TTSCallback(**data_dict)
        except Exception as e:
            logging.exception("[CALLBACK] payload validation failed")
            print(f"\n❌ Validation 실패:")
            print(f"   에러: {e}")
            print(f"   데이터: {json.dumps(data_dict, indent=2, ensure_ascii=False)}")
            return JSONResponse(
                {"ok": False, "error": f"payload validation error: {e}"},
                status_code=400
            )
        
        # 콜백 처리
        response = await callback_processor.process_callback(
            payload,
            saved_files=saved_paths if saved_paths else None
        )
        
        # 메타 경로 추가
        if meta_paths:
            response_data = json.loads(response.body)
            response_data['meta_paths'] = [str(p) for p in meta_paths]
            return JSONResponse(response_data)
        
        return response
    
    @app.post("/v2/ai/tts/result")
    async def receive_tts_result(request: Request):
        """TTS 결과 수신 (v1/callback 별칭)"""
        return await receive_callback(request)
    
    @app.api_route("/{full_path:path}", methods=["POST"])
    async def catch_all(full_path: str, request: Request):
        """알 수 없는 경로 처리"""
        raw_body = await request.body()
        
        print("\n" + "⚠️ " + "="*68)
        print(f"[알 수 없는 경로] {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"Path: /{full_path}")
        print(f"Body: {raw_body[:300]}...")
        print("="*40 + "\n")
        
        logging.info(f"[RAW BODY] {raw_body[:200]}")
        logging.info(f"[HEADERS] {dict(request.headers)}")
        
        return JSONResponse(
            {"ok": False, "reason": f"unknown path: {full_path}"},
            status_code=404
        )
    
    return app


# ===================== 메인 실행 =====================
app = create_app()

if __name__ == "__main__":
    import uvicorn
    
    config = ServerConfig()
    uvicorn.run(
        app,
        host=config.HOST,
        port=config.PORT
    )