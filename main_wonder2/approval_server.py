# approval_server_refactored.py
# conda activate jetson_server
# python -m uvicorn approval_server_score_test:app --host 0.0.0.0 --port 8080

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import asyncio
import logging
import time
from typing import Optional, List, Dict, Any
from datetime import datetime
from dataclasses import dataclass, asdict
from pathlib import Path
from enum import Enum


# ===================== Config 클래스 =====================
@dataclass
class ServerConfig:
    """서버 설정"""
    COLLECTION_WINDOW: float = 0.3  # 웨이크워드 수집 윈도우 (초)
    COOLDOWN_DURATION: float = 5.0  # 쿨다운 시간 (초)
    SESSION_TIMEOUT: float = 300.0  # 세션 타임아웃 (초)
    HOST: str = "0.0.0.0"
    PORT: int = 8080
    LOG_DIR: Path = Path.home() / "logs"
    
    def __post_init__(self):
        """로그 디렉토리 생성"""
        self.LOG_DIR.mkdir(parents=True, exist_ok=True)
        self.LOG_FILE = self.LOG_DIR / "approval_server.log"


# ===================== Enums =====================
class SessionType(str, Enum):
    """세션 타입"""
    NORMAL = "normal"
    PROACTIVE = "proactive"


class RejectionReason(str, Enum):
    """거부 사유"""
    COOLDOWN = "cooldown"
    SESSION_ACTIVE = "session_active"
    PROACTIVE_SESSION_ACTIVE = "proactive_session_active"
    LATE_ARRIVAL = "late"
    WRONG_OWNER = "wrong_owner"


# ===================== 데이터 모델 =====================
@dataclass
class Candidate:
    """웨이크워드 후보"""
    reqid: str
    confidence_score: float
    source_ip: str
    timestamp: float
    
    def __repr__(self):
        return (f"Candidate(reqid={self.reqid}, "
                f"score={self.confidence_score:.4f}, "
                f"ip={self.source_ip})")


@dataclass
class Session:
    """세션 정보"""
    reqid: str
    source_ip: str
    start_time: float
    session_type: SessionType
    
    def get_duration(self) -> float:
        """세션 지속 시간 계산"""
        return time.time() - self.start_time
    
    def is_timeout(self, timeout: float) -> bool:
        """타임아웃 여부 확인"""
        return self.get_duration() > timeout
    
    def __repr__(self):
        return (f"Session(type={self.session_type}, "
                f"reqid={self.reqid}, ip={self.source_ip}, "
                f"duration={self.get_duration():.1f}s)")


# ===================== SessionManager 클래스 =====================
class SessionManager:
    """세션 상태 관리"""
    
    def __init__(self, config: ServerConfig):
        self.config = config
        self._lock = asyncio.Lock()
        self._normal_session: Optional[Session] = None
        self._proactive_session: Optional[Session] = None
        self._logger = logging.getLogger(self.__class__.__name__)
    
    async def start_session(
        self,
        reqid: str,
        source_ip: str,
        session_type: SessionType
    ) -> Dict[str, Any]:
        """세션 시작"""
        async with self._lock:
            # 타임아웃 체크 및 정리
            await self._cleanup_timeout_sessions()
            
            # 세션 타입별 처리
            if session_type == SessionType.PROACTIVE:
                return await self._start_proactive_session(reqid, source_ip)
            else:
                return await self._start_normal_session(reqid, source_ip)
    
    async def _start_proactive_session(
        self,
        reqid: str,
        source_ip: str
    ) -> Dict[str, Any]:
        """Proactive 세션 시작"""
        # 기존 세션 확인
        if self._proactive_session and self._proactive_session.source_ip != source_ip:
            self._logger.warning(
                f"[PROACTIVE START] ❌ 거부: 다른 Proactive 세션 진행 중 "
                f"(요청 IP={source_ip}, 활성 IP={self._proactive_session.source_ip})"
            )
            return {
                "status": "rejected",
                "reason": RejectionReason.PROACTIVE_SESSION_ACTIVE,
                "active_ip": self._proactive_session.source_ip
            }
        
        if self._normal_session and self._normal_session.source_ip != source_ip:
            self._logger.warning(
                f"[PROACTIVE START] ❌ 거부: 다른 대화 세션 진행 중 "
                f"(요청 IP={source_ip}, 활성 IP={self._normal_session.source_ip})"
            )
            return {
                "status": "rejected",
                "reason": RejectionReason.SESSION_ACTIVE,
                "active_ip": self._normal_session.source_ip
            }
        
        # 세션 생성
        self._proactive_session = Session(
            reqid=reqid,
            source_ip=source_ip,
            start_time=time.time(),
            session_type=SessionType.PROACTIVE
        )
        
        self._logger.info(f"[PROACTIVE SESSION] 🔒 시작: {self._proactive_session}")
        
        return {
            "status": "success",
            "message": "Proactive 세션 시작됨"
        }
    
    async def _start_normal_session(
        self,
        reqid: str,
        source_ip: str
    ) -> Dict[str, Any]:
        """일반 대화 세션 시작"""
        self._normal_session = Session(
            reqid=reqid,
            source_ip=source_ip,
            start_time=time.time(),
            session_type=SessionType.NORMAL
        )
        
        self._logger.info(f"[NORMAL SESSION] 🔒 시작: {self._normal_session}")
        
        return {
            "status": "success",
            "message": "대화 세션 시작됨"
        }
    
    async def end_session(
        self,
        reqid: str,
        source_ip: str,
        session_type: SessionType
    ) -> Dict[str, Any]:
        """세션 종료"""
        async with self._lock:
            session = (
                self._proactive_session if session_type == SessionType.PROACTIVE
                else self._normal_session
            )
            
            if session is None:
                self._logger.warning(
                    f"[{session_type.upper()} END] ⚠️ 활성 세션 없음 (ip={source_ip})"
                )
                return {
                    "status": "warning",
                    "message": f"활성 {session_type} 세션이 없습니다"
                }
            
            if source_ip != session.source_ip:
                self._logger.warning(
                    f"[{session_type.upper()} END] ❌ 권한 없음: "
                    f"reqid={reqid}, ip={source_ip}, 활성 IP={session.source_ip}"
                )
                return {
                    "status": "rejected",
                    "reason": RejectionReason.WRONG_OWNER,
                    "message": f"세션 소유자가 아닙니다 (활성 IP: {session.source_ip})"
                }
            
            duration = session.get_duration()
            self._logger.info(
                f"[{session_type.upper()} SESSION] 🔓 종료: "
                f"IP={source_ip}, reqid={reqid}, 지속시간={duration:.1f}초"
            )
            
            # 세션 삭제
            if session_type == SessionType.PROACTIVE:
                self._proactive_session = None
            else:
                self._normal_session = None
            
            return {
                "status": "success",
                "message": f"{session_type} 세션 종료됨",
                "session_duration": round(duration, 2)
            }
    
    async def is_blocked(self, source_ip: str) -> tuple[bool, Optional[str]]:
        """
        웨이크워드 차단 여부 확인
        Returns: (is_blocked, reason)
        """
        async with self._lock:
            await self._cleanup_timeout_sessions()
            
            # Proactive 세션 체크
            if self._proactive_session:
                if source_ip != self._proactive_session.source_ip:
                    remaining = (
                        self.config.SESSION_TIMEOUT 
                        - self._proactive_session.get_duration()
                    )
                    self._logger.warning(
                        f"[BLOCKED] Proactive 세션 진행 중 "
                        f"(활성 IP={self._proactive_session.source_ip}, "
                        f"남은시간={remaining:.1f}초)"
                    )
                    return True, RejectionReason.PROACTIVE_SESSION_ACTIVE
            
            # 일반 대화 세션 체크
            if self._normal_session:
                remaining = (
                    self.config.SESSION_TIMEOUT 
                    - self._normal_session.get_duration()
                )
                self._logger.warning(
                    f"[BLOCKED] 대화 세션 진행 중 "
                    f"(활성 IP={self._normal_session.source_ip}, "
                    f"남은시간={remaining:.1f}초)"
                )
                return True, RejectionReason.SESSION_ACTIVE
            
            return False, None
    
    async def _cleanup_timeout_sessions(self):
        """타임아웃된 세션 정리"""
        if self._proactive_session and self._proactive_session.is_timeout(
            self.config.SESSION_TIMEOUT
        ):
            self._logger.warning(
                f"[TIMEOUT] Proactive 세션 타임아웃 → 자동 해제: "
                f"{self._proactive_session}"
            )
            self._proactive_session = None
        
        if self._normal_session and self._normal_session.is_timeout(
            self.config.SESSION_TIMEOUT
        ):
            self._logger.warning(
                f"[TIMEOUT] 대화 세션 타임아웃 → 자동 해제: "
                f"{self._normal_session}"
            )
            self._normal_session = None
    
    async def get_status(self) -> Dict[str, Any]:
        """세션 상태 조회"""
        async with self._lock:
            return {
                "normal_session": (
                    asdict(self._normal_session) if self._normal_session else None
                ),
                "proactive_session": (
                    asdict(self._proactive_session) if self._proactive_session else None
                ),
                "normal_session_active": self._normal_session is not None,
                "proactive_session_active": self._proactive_session is not None,
                "normal_session_ip": (
                    self._normal_session.source_ip if self._normal_session else None
                ),
                "proactive_session_ip": (
                    self._proactive_session.source_ip if self._proactive_session else None
                )
            }


# ===================== CandidateCollector 클래스 =====================
class CandidateCollector:
    """웨이크워드 후보 수집 및 선택"""
    
    def __init__(self, config: ServerConfig, session_manager: SessionManager):
        self.config = config
        self.session_manager = session_manager
        self._lock = asyncio.Lock()
        
        self._candidates: List[Candidate] = []
        self._collection_start: Optional[float] = None
        self._is_collecting: bool = False
        
        self._current_winner: Optional[str] = None
        self._winner_timestamp: Optional[float] = None
        
        self._logger = logging.getLogger(self.__class__.__name__)
    
    async def register_candidate(
        self,
        reqid: str,
        confidence_score: float,
        source_ip: str
    ) -> Dict[str, Any]:
        """후보 등록"""
        async with self._lock:
            now = time.time()
            
            # 세션 차단 체크
            is_blocked, reason = await self.session_manager.is_blocked(source_ip)
            if is_blocked:
                return {
                    "status": "rejected",
                    "reason": reason,
                    "message": f"세션 진행 중입니다"
                }
            
            # 쿨다운 체크
            if await self._is_in_cooldown(now):
                remaining = self._get_cooldown_remaining(now)
                self._logger.warning(
                    f"[COOLDOWN] ❌ 거부: reqid={reqid}, "
                    f"score={confidence_score:.4f}, ip={source_ip}, "
                    f"남은시간={remaining:.1f}초"
                )
                return {
                    "status": "rejected",
                    "reason": RejectionReason.COOLDOWN,
                    "message": f"쿨다운 중 ({remaining:.1f}초 남음)"
                }
            
            # 첫 요청: 수집 시작
            if not self._is_collecting:
                await self._start_collection()
            
            # 수집 윈도우 내 체크
            elapsed = now - self._collection_start
            if elapsed <= self.config.COLLECTION_WINDOW:
                candidate = Candidate(reqid, confidence_score, source_ip, now)
                self._candidates.append(candidate)
                
                self._logger.info(
                    f"[CANDIDATE] 추가됨: reqid={reqid}, "
                    f"score={confidence_score:.4f}, ip={source_ip}, "
                    f"elapsed={elapsed*1000:.0f}ms, "
                    f"총 후보={len(self._candidates)}개"
                )
                
                return {
                    "status": "pending",
                    "reason": "collecting",
                    "message": f"수집 중 ({len(self._candidates)}개 후보)"
                }
            else:
                self._logger.warning(
                    f"[LATE] ❌ 늦은 도착: reqid={reqid}, "
                    f"score={confidence_score:.4f}, ip={source_ip}, "
                    f"elapsed={elapsed*1000:.0f}ms"
                )
                return {
                    "status": "rejected",
                    "reason": RejectionReason.LATE_ARRIVAL,
                    "message": "수집 윈도우 종료 후 도착"
                }
    
    async def _start_collection(self):
        """수집 시작"""
        self._is_collecting = True
        self._collection_start = time.time()
        self._candidates = []
        
        self._logger.info(
            f"[COLLECTION START] 수집 시작 "
            f"(윈도우={self.config.COLLECTION_WINDOW}초)"
        )
        
        asyncio.create_task(self._select_winner_after_window())
    
    async def _select_winner_after_window(self):
        """수집 윈도우 종료 후 최고 점수 후보 선택"""
        await asyncio.sleep(self.config.COLLECTION_WINDOW)
        
        async with self._lock:
            if not self._candidates:
                self._logger.warning("[SELECTION] 후보가 없어 선택 실패")
                self._is_collecting = False
                return
            
            # 최고 점수 선택
            winner = max(self._candidates, key=lambda c: c.confidence_score)
            
            # 세션 차단 재확인
            is_blocked, reason = await self.session_manager.is_blocked(winner.source_ip)
            if is_blocked:
                self._logger.warning(
                    f"[SELECTION] ❌ 승인 거부: {reason} "
                    f"(winner={winner.reqid})"
                )
                self._is_collecting = False
                self._candidates = []
                return
            
            # 승인 및 세션 시작
            self._current_winner = winner.reqid
            self._winner_timestamp = time.time()
            self._is_collecting = False
            
            await self.session_manager.start_session(
                winner.reqid,
                winner.source_ip,
                SessionType.NORMAL
            )
            
            self._logger.info(
                f"[WINNER SELECTED] ✅ 승인 & 세션 시작: "
                f"reqid={winner.reqid}, score={winner.confidence_score:.4f}, "
                f"ip={winner.source_ip}"
            )
            
            asyncio.create_task(self._reset_after_cooldown())
    
    async def _reset_after_cooldown(self):
        """쿨다운 기간 후 상태 초기화"""
        await asyncio.sleep(self.config.COOLDOWN_DURATION)
        
        async with self._lock:
            self._logger.info("[COOLDOWN RESET] 쿨다운 종료")
            self._current_winner = None
            self._winner_timestamp = None
            self._candidates = []
    
    async def _is_in_cooldown(self, now: float) -> bool:
        """쿨다운 중인지 확인"""
        if not self._current_winner or not self._winner_timestamp:
            return False
        return (now - self._winner_timestamp) < self.config.COOLDOWN_DURATION
    
    def _get_cooldown_remaining(self, now: float) -> float:
        """쿨다운 남은 시간"""
        if not self._winner_timestamp:
            return 0.0
        return self.config.COOLDOWN_DURATION - (now - self._winner_timestamp)
    
    async def check_approval(self, reqid: str) -> bool:
        """해당 reqid가 승인받았는지 확인"""
        async with self._lock:
            return self._current_winner == reqid
    
    async def get_status(self) -> Dict[str, Any]:
        """수집 상태 조회"""
        async with self._lock:
            return {
                "is_collecting": self._is_collecting,
                "candidates_count": len(self._candidates),
                "current_winner": self._current_winner,
                "collection_window": self.config.COLLECTION_WINDOW,
                "cooldown_duration": self.config.COOLDOWN_DURATION,
            }


# ===================== ApprovalServer 클래스 =====================
class ApprovalServer:
    """메인 승인 서버"""
    
    def __init__(self, config: ServerConfig = None):
        if config is None:
            config = ServerConfig()
        
        self.config = config
        self.session_manager = SessionManager(config)
        self.candidate_collector = CandidateCollector(config, self.session_manager)
        self._logger = logging.getLogger(self.__class__.__name__)
        
        self._setup_logging()
    
    def _setup_logging(self):
        """로깅 설정"""
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(message)s",
            handlers=[
                logging.FileHandler(self.config.LOG_FILE, mode="a"),
                logging.StreamHandler()
            ]
        )
        self._logger.info(f"[INIT] 로그 파일: {self.config.LOG_FILE}")
    
    async def handle_wake_trigger(
        self,
        reqid: str,
        confidence_score: float,
        source_ip: str
    ) -> Dict[str, Any]:
        """웨이크워드 트리거 처리"""
        self._logger.info(
            f"[WAKE-TRIGGER] reqid={reqid}, "
            f"score={confidence_score:.4f}, ip={source_ip}"
        )
        
        return await self.candidate_collector.register_candidate(
            reqid, confidence_score, source_ip
        )
    
    async def check_approval(self, reqid: str) -> bool:
        """승인 상태 확인"""
        return await self.candidate_collector.check_approval(reqid)
    
    async def start_proactive_session(
        self,
        reqid: str,
        source_ip: str
    ) -> Dict[str, Any]:
        """Proactive 세션 시작"""
        self._logger.info(
            f"[PROACTIVE-SESSION-START] reqid={reqid}, ip={source_ip}"
        )
        
        return await self.session_manager.start_session(
            reqid, source_ip, SessionType.PROACTIVE
        )
    
    async def end_proactive_session(
        self,
        reqid: str,
        source_ip: str
    ) -> Dict[str, Any]:
        """Proactive 세션 종료"""
        self._logger.info(
            f"[PROACTIVE-SESSION-END] reqid={reqid}, ip={source_ip}"
        )
        
        return await self.session_manager.end_session(
            reqid, source_ip, SessionType.PROACTIVE
        )
    
    async def end_normal_session(
        self,
        reqid: str,
        source_ip: str
    ) -> Dict[str, Any]:
        """일반 세션 종료"""
        self._logger.info(
            f"[SESSION-END REQUEST] reqid={reqid}, ip={source_ip}"
        )
        
        return await self.session_manager.end_session(
            reqid, source_ip, SessionType.NORMAL
        )
    
    async def get_status(self) -> Dict[str, Any]:
        """서버 상태 조회"""
        collector_status = await self.candidate_collector.get_status()
        session_status = await self.session_manager.get_status()
        
        return {
            **collector_status,
            **session_status,
            "session_timeout": self.config.SESSION_TIMEOUT
        }


# ===================== Pydantic Models =====================
class WakeTrigger(BaseModel):
    reqid: str
    timestamp: str
    event: str
    confidence_score: float = Field(..., ge=0.0, le=1.0)


class SessionEnd(BaseModel):
    reqid: str
    reason: Optional[str] = "conversation_complete"


class ProactiveSession(BaseModel):
    reqid: str
    timestamp: Optional[str] = None


# ===================== FastAPI 앱 생성 =====================
def create_app(config: ServerConfig = None) -> FastAPI:
    """FastAPI 앱 생성"""
    app = FastAPI(title="Wake Word Approval Server")
    
    # ApprovalServer 인스턴스 생성
    approval_server = ApprovalServer(config)
    
    # ==================== API 엔드포인트 ====================
    
    @app.post("/wake-trigger")
    async def receive_wake_trigger(payload: WakeTrigger, request: Request):
        """웨이크워드 트리거 수신"""
        source_ip = request.client.host
        
        result = await approval_server.handle_wake_trigger(
            payload.reqid,
            payload.confidence_score,
            source_ip
        )
        
        return JSONResponse({
            "ok": True,
            "reqid": payload.reqid,
            "message": "트리거 등록됨",
            **result
        })
    
    @app.get("/approval-status")
    async def check_approval_status(reqid: str, request: Request):
        """허가 상태 확인"""
        source_ip = request.client.host
        approved = await approval_server.check_approval(reqid)
        
        logging.debug(
            f"[APPROVAL-CHECK] reqid={reqid}, "
            f"approved={approved}, ip={source_ip}"
        )
        
        return JSONResponse({
            "reqid": reqid,
            "approved": approved,
            "timestamp": datetime.utcnow().isoformat()
        })
    
    @app.post("/proactive-session-start")
    async def start_proactive_session(payload: ProactiveSession, request: Request):
        """Proactive 세션 시작"""
        source_ip = request.client.host
        result = await approval_server.start_proactive_session(
            payload.reqid, source_ip
        )
        
        return JSONResponse({
            "ok": result["status"] == "success",
            "reqid": payload.reqid,
            **result
        })
    
    @app.post("/proactive-session-end")
    async def end_proactive_session(payload: ProactiveSession, request: Request):
        """Proactive 세션 종료"""
        source_ip = request.client.host
        result = await approval_server.end_proactive_session(
            payload.reqid, source_ip
        )
        
        return JSONResponse({
            "ok": result["status"] == "success",
            "reqid": payload.reqid,
            **result
        })
    
    @app.post("/session-end")
    async def end_session(payload: SessionEnd, request: Request):
        """세션 종료 요청"""
        source_ip = request.client.host
        result = await approval_server.end_normal_session(
            payload.reqid, source_ip
        )
        
        return JSONResponse({
            "ok": result["status"] == "success",
            "reqid": payload.reqid,
            **result
        })
    
    @app.get("/status")
    async def get_status():
        """서버 상태 확인"""
        status = await approval_server.get_status()
        return JSONResponse(status)
    
    @app.get("/health")
    async def health_check():
        """헬스 체크"""
        return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}
    
    return app


# ===================== 메인 실행 =====================
app = create_app()

if __name__ == "__main__":
    import uvicorn
    
    config = ServerConfig()
    logging.info("[START] 서버 시작")
    
    uvicorn.run(
        app,
        host=config.HOST,
        port=config.PORT
    )