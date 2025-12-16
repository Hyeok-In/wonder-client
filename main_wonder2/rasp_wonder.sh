#!/bin/bash

# 7개 서버에서 st_wonder.py 실행 스크립트 (tmux 별도 세션)
# 사용법: ./run_st_wonder.sh

set -e

SERVER_USER="hdc"
SERVER_PASSWORD="1234"
CONDA_ENV="h1_project"
PROJECT_DIR="new_wonder"
SCRIPT_NAME="st_wonder.py"

# sshpass 설치 확인
if ! command -v sshpass &> /dev/null; then
    echo "❌ sshpass가 설치되지 않았습니다."
    echo "설치 방법:"
    echo "  macOS: brew install sshpass"
    echo "  Linux: sudo apt-get install sshpass"
    exit 1
fi

# tmux 설치 확인
if ! command -v tmux &> /dev/null; then
    echo "❌ tmux가 설치되지 않았습니다."
    echo "설치 방법:"
    echo "  macOS: brew install tmux"
    echo "  Linux: sudo apt-get install tmux"
    exit 1
fi

# 서버 정보 배열: (IP)
declare -a SERVERS=(
    "11.0.0.2"
    "11.0.0.3"
    "11.0.0.4"
    "11.0.0.5"
    "11.0.0.6"
    "11.0.0.7"
    "11.0.0.8"
)

SESSION_NAME="st_wonder"

echo "================================"
echo "st_wonder.py 일괄 실행 시작 (tmux)"
echo "================================"
echo "대상 서버: ${#SERVERS[@]}개"
for server in "${SERVERS[@]}"; do
    echo "  - $server"
done
echo ""
echo "tmux 세션: $SESSION_NAME"
echo ""

# 기존 tmux 세션 있으면 종료
if tmux has-session -t "$SESSION_NAME" 2>/dev/null; then
    echo "기존 세션 종료 중..."
    tmux kill-session -t "$SESSION_NAME"
    sleep 1
fi

# 새 tmux 세션 생성
echo "tmux 세션 생성 중..."
tmux new-session -d -s "$SESSION_NAME" -x 180 -y 50

# 각 서버별 윈도우 생성 및 실행
for i in "${!SERVERS[@]}"; do
    HOST="${SERVERS[$i]}"
    
    # 첫 번째 윈도우는 이미 존재하므로 선택, 나머지는 새로 생성
    if [ $i -gt 0 ]; then
        tmux new-window -t "$SESSION_NAME" -n "$HOST"
    else
        tmux rename-window -t "$SESSION_NAME" "$HOST"
    fi
    
    echo "[$(date '+%H:%M:%S')] 윈도우 생성: $HOST"
    
    # 해당 윈도우에서 명령어 실행
    tmux send-keys -t "$SESSION_NAME:$i" \
        "sshpass -p '$SERVER_PASSWORD' ssh -o StrictHostKeyChecking=no '$SERVER_USER@$HOST' << 'EOFCMD'
set -e

echo '================================'
echo '[$HOST] st_wonder.py 실행 시작'
echo '================================'
echo '시작 시간: '$(date '+%Y-%m-%d %H:%M:%S')

# Conda 환경 활성화
eval \"\$(/home/hdc/miniforge3/bin/conda shell.bash hook)\"
conda activate $CONDA_ENV

echo '[$HOST] Conda 환경 활성화 완료'

# 프로젝트 디렉토리 이동
cd $PROJECT_DIR

echo '[$HOST] 프로젝트 디렉토리 이동 완료'

# st_wonder.py 실행
echo '[$HOST] st_wonder.py 실행 중...'
python $SCRIPT_NAME

EOFCMD" C-m
    
    sleep 1
done

# tmux 세션 attach
echo ""
echo "================================"
echo "모든 윈도우 생성 완료"
echo "================================"
echo ""
for server in "${SERVERS[@]}"; do
    echo "  ✓ $server"
done
echo ""
echo "================================"
echo "tmux 명령어:"
echo "================================"
echo ""
echo "세션 접속:"
echo "  tmux attach-session -t $SESSION_NAME"
echo ""
echo "윈도우 이동:"
echo "  Ctrl+B 누른 후 0-6 입력"
echo "  Ctrl+B → n (다음 윈도우)"
echo "  Ctrl+B → p (이전 윈도우)"
echo ""
echo "특정 윈도우 보기:"
echo "  tmux select-window -t $SESSION_NAME:0  # 11.0.0.2"
echo "  tmux select-window -t $SESSION_NAME:1  # 11.0.0.3"
echo ""
echo "세션 나가기 (백그라운드 실행 유지):"
echo "  Ctrl+B → d"
echo ""
echo "세션 종료:"
echo "  tmux kill-session -t $SESSION_NAME"
echo ""

# tmux 세션에 attach
tmux attach-session -t "$SESSION_NAME"