# Wonder Client

한국어 | [English](README.md)

화자 인식, 웨이크 워드 감지, 실시간 오디오 처리 기능을 갖춘 Python 기반 음성 활성화 AI 에이전트 클라이언트입니다.

## 주요 기능

- **웨이크 워드 감지**: 음성 비서를 활성화하기 위한 웨이크 워드 감지
- **화자 인식**: 다양한 감지 방법(CAMPlus, xVector 등)을 사용한 화자 식별 및 검증
- **음성-텍스트 변환(STT)**: Whisper 및 Wave2Vec2 모델을 사용한 음성 입력의 텍스트 변환
- **텍스트-음성 변환(TTS)**: 자연스러운 음성 응답 생성
- **오디오 처리**: 실시간 오디오 녹음, 처리 및 재생
- **FastAPI 콜백 서버**: 서버 콜백 및 오디오 응답 처리
- **세션 관리**: 승인 워크플로우를 통한 대화 세션 관리
- **프로액티브 모드**: 능동적인 AI 에이전트 상호작용 지원

## 프로젝트 구조

```
wonder-client/
├── main_wonder/
│   ├── Service.py              # 메인 서비스 오케스트레이션
│   ├── callback_main.py        # FastAPI 콜백 서버
│   ├── speaker_player.py       # 오디오 재생 기능
│   └── untitled/
│       └── audio_process/      # 오디오 처리 모듈
│           ├── audio_data_processing.py
│           ├── wake_word.py
│           ├── bc_detector.py
│           ├── speaker_detector*.py
│           ├── stt.py
│           ├── tts.py
│           └── speakerlab/     # 화자 인식 모델
│               ├── models/
│               │   ├── campplus/
│               │   └── eres2net/
│               ├── process/
│               └── utils/
└── main_wonder2/
    └── approval_server.py      # 승인 워크플로우 서버
```

## 요구사항

- Python 3.8+
- PyTorch
- FastAPI
- 오디오 처리 라이브러리 (pyaudio, librosa 등)
- 음성 인식 모델 (Whisper, Wave2Vec2)
- 화자 인식 모델 (CAMPlus, ERes2Net)

## 설치

1. 저장소 클론:
```bash
git clone https://github.com/yourusername/wonder-client.git
cd wonder-client
```

2. 의존성 설치:
```bash
pip install -r requirements.txt
```

3. 모델 다운로드를 위한 Hugging Face 토큰 설정:
```bash
export HUGGINGFACE_TOKEN=your_token_here
```

## 설정

[Service.py](main_wonder/Service.py)에서 다음 항목을 설정하세요:

- 서버 엔드포인트 (AI 에이전트, STT, 승인 등)
- 오디오 장치 설정
- 타임아웃 값
- 화자 프로필
- 모델 경로

설정 예시:
```python
@dataclass
class Config:
    SERVER_AUDIO_ENDPOINT: str = "http://your-server:20000/v1/ai-agent/text/"
    STT_SERVER_ENDPOINT: str = "http://your-server:8000/api/v1/stt-w2v2/"
    WAKE_TRIGGER_ENDPOINT: str = "http://your-server:8080/wake-trigger"
    # ... 추가 설정
```

## 사용법

### 메인 서비스 실행

```bash
cd main_wonder
python Service.py
```

### 콜백 서버 실행

```bash
cd main_wonder
python -m uvicorn callback_main:app --host 0.0.0.0 --port 10008
```

### 승인 서버 실행

```bash
cd main_wonder2
python approval_server.py
```

## 동작 원리

1. **웨이크 워드 감지**: 시스템이 활성화를 위한 웨이크 워드를 감지합니다
2. **화자 인식**: 화자의 신원을 확인합니다
3. **명령 녹음**: 사용자의 음성 명령을 녹음합니다
4. **음성-텍스트 변환**: 오디오를 텍스트로 변환합니다
5. **AI 처리**: 텍스트를 AI 에이전트로 전송하여 처리합니다
6. **응답 생성**: 오디오 응답을 수신하고 재생합니다
7. **세션 관리**: 대화 흐름 및 타임아웃을 처리합니다

## 모델

이 프로젝트는 여러 딥러닝 모델을 사용합니다:

- **CAMPlus**: 화자 인식을 위한 컨텍스트 인식 모델
- **ERes2Net**: 화자 검증을 위한 향상된 Res2Net
- **Whisper**: OpenAI의 음성 인식 모델
- **Wave2Vec2**: Facebook의 자기 지도 학습 음성 모델
- **Silero VAD**: 음성 활동 감지

## API 엔드포인트

### 콜백 서버 (Port 10008)

- `POST /callback/audio`: AI 에이전트로부터 오디오 응답 수신
- `POST /callback/text`: 텍스트 응답 수신
- `POST /callback/function`: 함수 호출 응답 처리
- `POST /callback/session-end`: 세션 종료 알림
- `POST /callback/approval-request`: 승인 워크플로우 요청

### 승인 서버 (Port 8080)

- `POST /wake-trigger`: 웨이크 워드 이벤트 트리거
- `GET /approval-status`: 승인 상태 확인
- `POST /session-end`: 현재 세션 종료
- `POST /proactive-session-start`: 프로액티브 세션 시작
- `POST /proactive-session-end`: 프로액티브 세션 종료

## 개발

### 새로운 화자 프로필 추가

`Config` 클래스에 화자 프로필을 추가하세요:

```python
SPEAKER_PROFILES: dict = {
    "speaker1": {"threshold": 0.5, "enabled": True},
    "speaker2": {"threshold": 0.6, "enabled": True}
}
```

### 오디오 처리 커스터마이징

[audio_data_processing.py](main_wonder/untitled/audio_process/audio_data_processing.py)에서 오디오 처리 파이프라인을 수정하세요.

## 로깅

로그는 다음 위치에 저장됩니다:
- 메인 서비스: `/home/hdc/wonder_service.log`
- 콜백 서버: `/home/hdc/callback_server.log`

## 라이선스

이 프로젝트는 MIT 라이선스에 따라 라이선스가 부여됩니다. 자세한 내용은 [LICENSE](LICENSE) 파일을 참조하세요.

## 기여

기여를 환영합니다! Pull Request를 자유롭게 제출해 주세요.

## 감사의 말

- 음성 인식을 위한 OpenAI Whisper
- VAD 모델을 위한 Silero Team
- 화자 인식 모델을 위한 SpeakerLab
- 웹 프레임워크를 위한 FastAPI

## 지원

문제 및 질문이 있으시면 GitHub에서 이슈를 열어주세요.
