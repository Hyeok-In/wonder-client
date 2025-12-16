# Wonder Client

[한국어](README.ko.md) | English

A Python-based voice-activated AI agent client with speaker recognition, wake word detection, and real-time audio processing capabilities.

## Features

- **Wake Word Detection**: Detects wake words to activate the voice assistant
- **Speaker Recognition**: Identifies and verifies speakers using various detection methods (CAMPlus, xVector, etc.)
- **Speech-to-Text (STT)**: Converts voice input to text using Whisper and Wave2Vec2 models
- **Text-to-Speech (TTS)**: Generates natural-sounding speech responses
- **Audio Processing**: Real-time audio recording, processing, and playback
- **FastAPI Callback Server**: Handles server callbacks and audio responses
- **Session Management**: Manages conversation sessions with approval workflows
- **Proactive Mode**: Supports proactive AI agent interactions

## Project Structure

```
wonder-client/
├── main_wonder/
│   ├── Service.py              # Main service orchestration
│   ├── callback_main.py        # FastAPI callback server
│   ├── speaker_player.py       # Audio playback functionality
│   └── untitled/
│       └── audio_process/      # Audio processing modules
│           ├── audio_data_processing.py
│           ├── wake_word.py
│           ├── bc_detector.py
│           ├── speaker_detector*.py
│           ├── stt.py
│           ├── tts.py
│           └── speakerlab/     # Speaker recognition models
│               ├── models/
│               │   ├── campplus/
│               │   └── eres2net/
│               ├── process/
│               └── utils/
└── main_wonder2/
    └── approval_server.py      # Approval workflow server
```

## Requirements

- Python 3.8+
- PyTorch
- FastAPI
- Audio processing libraries (pyaudio, librosa, etc.)
- Speech recognition models (Whisper, Wave2Vec2)
- Speaker recognition models (CAMPlus, ERes2Net)

## Installation

1. Clone the repository:
```bash
git clone https://github.com/yourusername/wonder-client.git
cd wonder-client
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Set up Hugging Face token for model downloads:
```bash
export HUGGINGFACE_TOKEN=your_token_here
```

## Configuration

Edit the configuration in [Service.py](main_wonder/Service.py) to set:

- Server endpoints (AI agent, STT, approval, etc.)
- Audio device settings
- Timeout values
- Speaker profiles
- Model paths

Example configuration:
```python
@dataclass
class Config:
    SERVER_AUDIO_ENDPOINT: str = "http://your-server:20000/v1/ai-agent/text/"
    STT_SERVER_ENDPOINT: str = "http://your-server:8000/api/v1/stt-w2v2/"
    WAKE_TRIGGER_ENDPOINT: str = "http://your-server:8080/wake-trigger"
    # ... more settings
```

## Usage

### Running the Main Service

```bash
cd main_wonder
python Service.py
```

### Running the Callback Server

```bash
cd main_wonder
python -m uvicorn callback_main:app --host 0.0.0.0 --port 10008
```

### Running the Approval Server

```bash
cd main_wonder2
python approval_server.py
```

## How It Works

1. **Wake Word Detection**: The system listens for a wake word to activate
2. **Speaker Recognition**: Verifies the speaker's identity
3. **Command Recording**: Records the user's voice command
4. **Speech-to-Text**: Converts audio to text
5. **AI Processing**: Sends text to AI agent for processing
6. **Response Generation**: Receives and plays audio response
7. **Session Management**: Handles conversation flow and timeouts

## Models

The project uses several deep learning models:

- **CAMPlus**: Context-Aware Model for speaker recognition
- **ERes2Net**: Enhanced Res2Net for speaker verification
- **Whisper**: OpenAI's speech recognition model
- **Wave2Vec2**: Facebook's self-supervised speech model
- **Silero VAD**: Voice Activity Detection

## API Endpoints

### Callback Server (Port 10008)

- `POST /callback/audio`: Receive audio responses from AI agent
- `POST /callback/text`: Receive text responses
- `POST /callback/function`: Handle function call responses
- `POST /callback/session-end`: End session notifications
- `POST /callback/approval-request`: Approval workflow requests

### Approval Server (Port 8080)

- `POST /wake-trigger`: Trigger wake word event
- `GET /approval-status`: Check approval status
- `POST /session-end`: End current session
- `POST /proactive-session-start`: Start proactive session
- `POST /proactive-session-end`: End proactive session

## Development

### Adding New Speaker Profiles

Add speaker profiles in the `Config` class:

```python
SPEAKER_PROFILES: dict = {
    "speaker1": {"threshold": 0.5, "enabled": True},
    "speaker2": {"threshold": 0.6, "enabled": True}
}
```

### Customizing Audio Processing

Modify the audio processing pipeline in [audio_data_processing.py](main_wonder/untitled/audio_process/audio_data_processing.py).

## Logging

Logs are stored in:
- Main service: `/home/hdc/wonder_service.log`
- Callback server: `/home/hdc/callback_server.log`

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## Acknowledgments

- OpenAI Whisper for speech recognition
- Silero Team for VAD models
- SpeakerLab for speaker recognition models
- FastAPI for the web framework

## Support

For issues and questions, please open an issue on GitHub.
